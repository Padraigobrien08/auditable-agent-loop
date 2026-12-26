"""
One investigator: code runs the checks, and a model makes the judgements code cannot.

The model reads the question, must say of each column that moves with the change whether the change
causes it, and may then look for reasons the answer is wrong. It cannot skip a check or a judgement,
because in ``studies/`` a model left most optional steps undone.

It is a generator, so a caller can show each step as it happens, and it shares no state, so a
lead agent can run several and merge their events.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

from .checks import StandardChecks, assumptions
from .data import Dataset
from .events import Event, Finding, Verdict
from .numbers import is_stated, is_supported, numbers_in
from .prompt import PROMPT_VERSION, SCOPE_TOOLS, SYSTEM_PROMPT, TOOLS, judge_tools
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


#: Tries at a required answer before going on without it.
_TRIES = 3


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
        self._data = data
        self._checks: StandardChecks
        self._verdicts: dict[str, Verdict] = {}
        self._reasons: dict[str, str] = {}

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
            linked = yield from self._standard_checks()
        except ModelUnavailable:
            yield self._event("failed", ok=False, summary="The model could not be reached")
            return
        except ToolError as exc:
            # The table cannot support the main model, for example because a column never changes.
            yield self._event("finding", finding=self._declined(f"This data can’t answer that. {exc}"))
            return
        yield from self._judge(linked)
        doubts, settle = yield from self._challenges()
        yield from self._conclude(doubts, settle)

    # --- reading the question -----------------------------------------------

    def _scope(self) -> Generator[Event, None, bool]:
        """Returns whether the investigation is over."""
        for _ in range(_TRIES):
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
        self._checks = StandardChecks(
            self._bench, outcome, {column: percent / 100 for column, percent in raw.items()}
        )

    def _scope_summary(self) -> str:
        changes = " and ".join(
            f"{column.replace('_', ' ')} {signed(100 * change)}" for column, change in self._checks.changes.items()
        )
        return f"What happens to {self._checks.outcome.replace('_', ' ')} with {changes}"

    # --- the standard checks --------------------------------------------------

    def _standard_checks(self) -> Generator[Event, None, list[str]]:
        """The same steps every time, chosen by code. Returns the columns that need a judgement."""
        checks, results = self._checks, {}
        for name, tool, why, run in (
            ("simple_model", "fit", "Start with the obvious view, which ignores everything else.", checks.simple_model),
            (
                "main_model", "fit",
                "Allow for everything in the table, the time of year, a trend and delayed effects.", checks.main_model,
            ),
            (
                "does_the_outcome_drive_the_cause", "challenge",
                "Check that the effect doesn’t run the other way.", checks.check_backwards,
            ),
            (
                "how_the_answer_moves", "depends_on",
                "Leave out one thing at a time, to see what the answer rests on.", checks.depends_on,
            ),
            (
                "columns_that_move_with_the_change", "linked",
                "Find columns the change might cause, because allowing for those would hide its effect.",
                checks.linked,
            ),
        ):
            result = run()
            results[name] = result.data
            yield self._code_step(tool, why, result)
        self._seen |= numbers_in(results)
        self._messages.append({"role": "user", "content": f"The standard checks:\n{_json(results)}"})
        return list(result.data["columns"])

    # --- the judgement ----------------------------------------------------------

    def _judge(self, linked: list[str]) -> Iterator[Event]:
        """Ask about every linked column. Without a usable answer, they all count as ``cannot_tell``."""
        self._verdicts = {column: "cannot_tell" for column in linked}
        if not linked:
            return
        for _ in range(_TRIES):
            if self._spent >= self._budget.max_cost_usd:
                return
            try:
                turn = self._ask(judge_tools(linked))
            except ModelUnavailable:
                return
            self._round += 1
            done = False
            for call in turn.tool_calls:
                why, arguments, error = None, {}, None
                try:
                    if done or call.name != "judge":
                        raise ToolError("Call judge once, for every column.")
                    arguments = _parse(call.arguments)
                    why = _checked(arguments.pop("why", None), self._seen)
                    self._set_verdicts(linked, arguments)
                    done = True
                except ToolError as exc:
                    error = str(exc)
                self._reply(call, {"error": error} if error else {"ok": True})
                yield self._event(
                    "step", tool="judge", why=why, arguments={} if error else arguments, ok=error is None,
                    summary=error or f"Ruled on {', '.join(c.replace('_', ' ') for c in linked)}",
                    result={} if error else {"verdicts": self._verdicts, "reasons": self._reasons},
                )
            if done:
                break
        caused = [column for column, verdict in self._verdicts.items() if verdict == "caused_by_change"]
        if caused:
            result = self._checks.main_model(leave_out=caused)
            backwards = self._checks.check_backwards()
            reply = {"new_main_model": result.data, "does_the_outcome_drive_the_cause": backwards.data}
            self._seen |= numbers_in(reply)
            self._messages.append({"role": "user", "content": _json(reply)})
            names = " and ".join(c.replace("_", " ") for c in caused)
            yield self._code_step("leave_out", f"Leave out {names}, so the model doesn’t hide what the change does.", result)

    def _set_verdicts(self, linked: list[str], arguments: dict[str, Any]) -> None:
        if set(arguments) != set(linked):
            raise ToolError(f"Answer for exactly these columns: {', '.join(linked)}.")
        verdicts: dict[str, Verdict] = {}
        for column, answer in arguments.items():
            verdict = answer.get("verdict") if isinstance(answer, dict) else None
            if verdict is None or verdict not in get_args(Verdict):
                raise ToolError(f"The verdict for {column} must be one of {', '.join(get_args(Verdict))}.")
            verdicts[column] = verdict
        # Only now, so a refused answer leaves nothing behind.
        self._verdicts = verdicts
        reasons = {column: _checked(answer.get("reason"), self._seen) for column, answer in arguments.items()}
        self._reasons = {column: reason for column, reason in reasons.items() if reason}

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
                    result = self._experiment(call.name, arguments)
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

    def _experiment(self, name: str, arguments: dict[str, Any]) -> Result:
        tools: dict[str, Callable[..., Result]] = {
            "fit": self._bench.fit,
            "challenge": self._bench.challenge,
        }
        if name not in tools:
            raise ToolError(f"No tool named {name!r}.")
        try:
            return tools[name](**arguments)
        except (TypeError, AttributeError) as exc:
            raise ToolError("Those arguments do not match the tool's definition.") from exc

    def _doubts(self, arguments: dict[str, Any]) -> tuple[list[str], str | None]:
        raw = arguments.get("doubts")
        doubts = [d for d in (_checked(x, self._seen) for x in raw) if d] if isinstance(raw, list) else []
        return doubts[:3], _checked(arguments.get("would_settle_it"), self._seen)

    # --- the answer -------------------------------------------------------------

    def _conclude(self, doubts: list[str], settle: str | None) -> Iterator[Event]:
        checks = self._checks
        if not checks.backwards:
            yield self._code_step("test_unseen", "Try the final model on weeks nobody has looked at.", checks.unseen())
            if checks.bench.useful:
                yield self._code_step("simulate", "Run the change through the final model.", checks.answer())
        rests_on = assumptions(self._data, checks.outcome, checks.changes, self._verdicts, self._reasons)
        yield self._event(
            "finding", finding=checks.finding(doubts=doubts, would_settle_it=settle, assumptions=rests_on)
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
