"""
One investigator: code runs the standard checks, and a model challenges the result.

The model reads the question, then may run extra experiments. Only one of them can change the
answer: leaving out a column because the change itself causes it. This split comes from
``studies/agent_vs_script``, where a model choosing every experiment did far worse than code.

It is a generator, so a caller can show each step as it happens, and it shares no state, so a
lead agent can run several and merge their events.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Literal

from .data import Dataset
from .events import Event, Finding
from .numbers import is_stated, is_supported, numbers_in
from .prompt import PROMPT_VERSION, SCOPE_TOOLS, SYSTEM_PROMPT, TOOLS
from .workbench import Result, ToolError, Workbench, signed


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    #: As the model wrote it. It may not be valid JSON.
    arguments: str


@dataclass(frozen=True)
class ModelTurn:
    tool_calls: list[ToolCall] = field(default_factory=list)
    text: str | None = None
    cost_usd: float = 0.0


#: Takes the messages so far and the tool definitions, both in chat-completions form.
Model = Callable[[list[dict[str, Any]], list[dict[str, Any]]], ModelTurn]


@dataclass(frozen=True)
class Budget:
    #: Turns the model gets after the standard checks.
    max_rounds: int = 8
    max_experiments: int = 12
    max_cost_usd: float = 0.15


class ModelUnavailable(RuntimeError):
    """The model could not be reached. This says nothing about the question or the data."""


#: Weeks after which a change may act. The main model allows for all of them.
_DELAYS = [0, 1, 2]
#: Tries at reading the question before giving up.
_SCOPE_TRIES = 3


def investigate(
    question: str,
    data: Dataset,
    budget: Budget,
    model: Model,
    *,
    investigator: str = "a1",
) -> Iterator[Event]:
    """Yield each step as it finishes. The last event is a ``finding`` or ``failed``."""
    yield from _Investigation(question, data, budget, model, investigator).run()


class _Investigation:
    def __init__(self, question: str, data: Dataset, budget: Budget, model: Model, name: str) -> None:
        self._question = question
        self._budget = budget
        self._model = model
        self._name = name
        self._bench = Workbench(data)
        self._seen = numbers_in(question)
        self._messages: list[dict[str, Any]] = []
        self._seq = self._round = 0
        self._spent = 0.0
        self._outcome = ""
        self._changes: dict[str, float] = {}
        #: The model the answer will come from, and whether its cause may run backwards.
        self._main = ""
        self._backwards = False
        self._left_out: dict[str, str] = {}

    def run(self) -> Iterator[Event]:
        yield self._event(
            "started", arguments={"question": self._question, "prompt_version": PROMPT_VERSION}
        )
        look = self._bench.look()
        yield self._code_step("look", "See what the table holds before anything else.", look)
        self._messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Question: {self._question}\n\nThe table:\n{_json(look.data)}"},
        ]
        self._seen |= numbers_in(look.data)
        try:
            stopped = yield from self._scope()
            if stopped:
                return
            yield from self._standard_checks()
        except ModelUnavailable:
            yield self._event("failed", ok=False, summary="The model could not be reached")
            return
        except ToolError as exc:
            # The table cannot support the main model, for example because a column never changes.
            yield self._event("finding", finding=self._declined(f"This data can’t answer that. {exc}"))
            return
        doubts, settle = yield from self._challenges()
        yield from self._conclude(doubts, settle)

    # --- reading the question -----------------------------------------------

    def _scope(self) -> Generator[Event, None, bool]:
        """Returns whether the investigation is over."""
        for _ in range(_SCOPE_TRIES):
            turn = self._ask(SCOPE_TOOLS)
            self._round += 1
            for call in turn.tool_calls:
                why, arguments, error = None, {}, None
                try:
                    arguments = _parse(call.arguments)
                    why = _checked(arguments.pop("why", None), self._seen)
                    if call.name == "decline":
                        yield self._event(
                            "finding", tool="finish", why=why, finding=self._declined("This data can’t answer that.")
                        )
                        return True
                    if call.name != "scope":
                        raise ToolError("Call scope first.")
                    self._set_scope(arguments)
                except ToolError as exc:
                    error = str(exc)
                self._reply(call, {"error": error} if error else {"ok": True})
                yield self._event(
                    "step", tool=call.name, why=why, arguments=arguments, ok=error is None,
                    summary=error or self._scope_summary(),
                )
                if error is None:
                    # Any further calls in this turn were made before seeing the checks.
                    for extra in turn.tool_calls[turn.tool_calls.index(call) + 1 :]:
                        self._reply(extra, {"error": "Read the standard checks first."})
                    return False
            if self._spent >= self._budget.max_cost_usd:
                break
        yield self._event("finding", finding=self._declined("I couldn’t work out what the question changes."))
        return True

    def _set_scope(self, arguments: dict[str, Any]) -> None:
        outcome, raw = arguments.get("outcome"), arguments.get("changes_percent")
        if not isinstance(outcome, str) or not isinstance(raw, dict) or not raw:
            raise ToolError("Give an outcome and at least one change.")
        for column, percent in raw.items():
            if not isinstance(percent, int | float) or isinstance(percent, bool):
                raise ToolError("changes_percent must map a column to a number.")
            if percent <= -100 or percent == 0:
                raise ToolError("A change must be more than -100% and not zero.")
            if not is_stated(self._question, float(percent)):
                raise ToolError(f"The question does not ask for {column} to change by {percent}%.")
        self._bench.check_columns(outcome, list(raw))
        self._outcome = outcome
        self._changes = {column: percent / 100 for column, percent in raw.items()}

    def _scope_summary(self) -> str:
        changes = " and ".join(
            f"{column.replace('_', ' ')} {signed(100 * change)}" for column, change in self._changes.items()
        )
        return f"What happens to {self._outcome.replace('_', ' ')} with {changes}"

    # --- the standard checks --------------------------------------------------

    def _standard_checks(self) -> Iterator[Event]:
        """The same steps every time, chosen by code."""
        bench, changed = self._bench, list(self._changes)
        others = bench.columns_to_allow_for(self._outcome, changed)
        results = {}

        simple = bench.fit(self._outcome, changed)
        results["simple_model"] = simple.data
        yield self._code_step("fit", "Start with the obvious view, which ignores everything else.", simple)

        main = bench.fit(self._outcome, [*changed, *others], True, True, {c: _DELAYS for c in changed})
        self._main = main.data["model"]
        results["main_model"] = main.data
        yield self._code_step(
            "fit", "Allow for everything in the table, the time of year, a trend and delayed effects.", main
        )

        backwards = self._check_backwards()
        results["does_the_outcome_drive_the_cause"] = backwards.data
        yield self._code_step("challenge", "Check that the effect doesn’t run the other way.", backwards)

        depends = bench.depends_on(self._main, self._changes)
        results["how_the_answer_moves"] = depends.data
        yield self._code_step("depends_on", "Leave out one thing at a time, to see what the answer rests on.", depends)

        self._seen |= numbers_in(results)
        self._messages.append({"role": "user", "content": f"The standard checks:\n{_json(results)}"})

    def _check_backwards(self) -> Result:
        checks = [self._bench.challenge(self._main, column, "reverse") for column in self._changes]
        self._backwards = any(c.data["clear_sign_of_reverse"] for c in checks)
        return next((c for c in checks if c.data["clear_sign_of_reverse"]), checks[0])

    # --- the model's challenges -----------------------------------------------

    def _challenges(self) -> Generator[Event, None, tuple[list[str], str | None]]:
        """Returns the model's doubts. Running out of budget, or of model, still leaves an answer."""
        experiments = 0
        for turn_number in range(self._budget.max_rounds):
            if self._spent >= self._budget.max_cost_usd:
                break
            if turn_number == self._budget.max_rounds - 1:
                self._messages.append({"role": "user", "content": "This is the last round. Call finish."})
            try:
                turn = self._ask(TOOLS)
            except ModelUnavailable:
                break
            self._round += 1
            if not turn.tool_calls:
                self._messages.append({"role": "user", "content": "Use a tool. Call finish when you are done."})
            for call in turn.tool_calls:
                experiments += 1
                why, arguments, result, error = None, {}, None, None
                try:
                    arguments = _parse(call.arguments)
                    why = _checked(arguments.pop("why", None), self._seen)
                    if call.name == "finish":
                        return self._doubts(arguments)
                    if experiments > self._budget.max_experiments:
                        raise ToolError("No experiments left. Call finish.")
                    result = self._experiment(call.name, arguments, why)
                except ToolError as exc:
                    error = str(exc)
                reply = {"error": error} if result is None else result.data
                self._seen |= numbers_in(reply)
                self._reply(call, reply)
                yield self._event(
                    "step", tool=call.name, why=why, arguments=arguments, ok=error is None,
                    summary=error if result is None else result.summary,
                    result={} if result is None else result.data,
                )
        return [], None

    def _experiment(self, name: str, arguments: dict[str, Any], why: str | None) -> Result:
        tools: dict[str, Callable[..., Result]] = {
            "fit": self._bench.fit,
            "challenge": self._bench.challenge,
            "leave_out": partial(self._leave_out, why),
        }
        if name not in tools:
            raise ToolError(f"No tool named {name!r}.")
        try:
            return tools[name](**arguments)
        except (TypeError, AttributeError) as exc:
            raise ToolError("Those arguments do not match the tool's definition.") from exc

    def _leave_out(self, why: str | None, column: str) -> Result:
        if not why:
            raise ToolError("Say why the change causes this column, using only numbers you were given.")
        self._main, result = self._bench.leave_out(self._main, column, self._changes)
        self._left_out[column] = why
        backwards = self._check_backwards()
        return Result(result.summary, {**result.data, "does_the_outcome_drive_the_cause": backwards.data})

    def _doubts(self, arguments: dict[str, Any]) -> tuple[list[str], str | None]:
        raw = arguments.get("doubts")
        doubts = [d for d in (_checked(x, self._seen) for x in raw) if d] if isinstance(raw, list) else []
        return doubts[:3], _checked(arguments.get("would_settle_it"), self._seen)

    # --- the answer -------------------------------------------------------------

    def _conclude(self, doubts: list[str], settle: str | None) -> Iterator[Event]:
        bench = self._bench
        extra: dict[str, Any] = {"doubts": doubts, "would_settle_it": settle, "left_out": self._left_out}
        cause, outcome = " and ".join(self._changes).replace("_", " "), self._outcome.replace("_", " ")
        if self._backwards:
            headline = f"This data can’t answer that. It looks as if {outcome} drives {cause}, not the reverse."
            yield self._finding(self._declined(headline, **extra))
            return
        unseen = bench.test_unseen(self._main)
        yield self._code_step("test_unseen", "Try the final model on weeks nobody has looked at.", unseen)
        if not bench.useful:
            headline = "This data can’t answer that. The model did no better than guessing on unseen weeks."
            yield self._finding(self._declined(headline, **extra))
            return
        answer = bench.answer_from([self._main], self._changes)
        yield self._code_step("simulate", "Run the change through the final model.", answer)
        yield self._finding(
            Finding(
                status="answered", headline=bench.headline(), outcomes=bench.outcomes, changes=bench.changes,
                models_tried=bench.models_tried, models_kept=1, **extra,
            )
        )

    # --- plumbing ---------------------------------------------------------------

    def _ask(self, tools: list[dict[str, Any]]) -> ModelTurn:
        turn = self._model(self._messages, tools)
        self._spent += turn.cost_usd
        self._messages.append(_assistant_message(turn))
        return turn

    def _reply(self, call: ToolCall, content: dict[str, Any]) -> None:
        self._messages.append({"role": "tool", "tool_call_id": call.id, "content": _json(content)})

    def _event(self, kind: Literal["started", "step", "finding", "failed"], **fields: Any) -> Event:
        self._seq += 1
        return Event(
            investigator=self._name, seq=self._seq, round=self._round, kind=kind,
            cost_usd=round(self._spent, 6), **fields,
        )

    def _code_step(self, tool: str, why: str, result: Result) -> Event:
        self._round += 1
        return self._event("step", by="code", tool=tool, why=why, summary=result.summary, result=result.data)

    def _finding(self, finding: Finding) -> Event:
        return self._event("finding", finding=finding)

    def _declined(self, headline: str, **extra: Any) -> Finding:
        return Finding(status="declined", headline=headline, models_tried=self._bench.models_tried, **extra)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _assistant_message(turn: ModelTurn) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": turn.text or ""}
    if turn.tool_calls:
        message["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in turn.tool_calls
        ]
    return message


def _parse(raw: str) -> dict[str, Any]:
    try:
        arguments = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ToolError("The arguments were not valid JSON.") from exc
    if not isinstance(arguments, dict):
        raise ToolError("The arguments must be an object.")
    return arguments


def _checked(text: Any, seen: set[float]) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return None
    return text.strip() if is_supported(text, seen) else None
