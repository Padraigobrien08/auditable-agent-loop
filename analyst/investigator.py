"""
One investigator: the model picks an experiment, reads the result, and decides what to do next.

It is a generator, so a caller can show each step as it happens, and it shares no state, so a
lead agent can run several and merge their events.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal

from .data import Dataset
from .events import Event, Finding
from .numbers import is_stated, is_supported, numbers_in
from .prompt import PROMPT_VERSION, SYSTEM_PROMPT, TOOLS
from .workbench import Result, ToolError, Workbench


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
    max_rounds: int = 14
    max_experiments: int = 24
    max_cost_usd: float = 0.15


class ModelUnavailable(RuntimeError):
    """The model could not be reached. This says nothing about the question or the data."""


def investigate(
    question: str,
    data: Dataset,
    budget: Budget,
    model: Model,
    *,
    investigator: str = "a1",
) -> Iterator[Event]:
    """Yield each step as it finishes. The last event is a ``finding`` or ``failed``."""
    bench = Workbench(data)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Question: {question}"},
    ]
    seen = numbers_in(question)
    seq = experiments = 0
    spent = 0.0

    def event(kind: Literal["started", "step", "finding", "failed"], round_: int, **fields: Any) -> Event:
        nonlocal seq
        seq += 1
        return Event(
            investigator=investigator, seq=seq, round=round_, kind=kind, cost_usd=round(spent, 6), **fields
        )

    def declined(headline: str) -> Finding:
        return Finding(
            status="declined", headline=headline,
            models_tried=bench.models_tried, models_kept=bench.models_kept,
        )

    yield event("started", 0, arguments={"question": question, "prompt_version": PROMPT_VERSION})

    for round_ in range(1, budget.max_rounds + 1):
        if round_ == budget.max_rounds - 2:
            messages.append({"role": "user", "content": "Three rounds left. Wrap up and call finish."})
        try:
            turn = model(messages, TOOLS)
        except ModelUnavailable:
            yield event("failed", round_, ok=False, summary="The model could not be reached")
            return
        spent += turn.cost_usd
        messages.append(_assistant_message(turn))
        if not turn.tool_calls:
            messages.append({"role": "user", "content": "Use a tool. Call finish when you are done."})

        for call in turn.tool_calls:
            experiments += 1
            why, arguments, finding, result, error = None, {}, None, None, None
            try:
                arguments = _parse(call.arguments)
                why = _checked(arguments.pop("why", None), seen)
                if experiments > budget.max_experiments and call.name != "finish":
                    raise ToolError("No experiments left. Call finish.")
                if call.name == "finish":
                    finding = _finish(bench, arguments, seen)
                else:
                    result = _run(bench, call.name, arguments, question)
            except ToolError as exc:
                error = str(exc)

            if finding is not None:
                yield event("finding", round_, tool="finish", why=why, finding=finding)
                return
            reply = {"error": error} if result is None else result.data
            seen |= numbers_in(reply)
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": json.dumps(reply, ensure_ascii=False)}
            )
            yield event(
                "step", round_, tool=call.name, why=why, arguments=arguments, ok=error is None,
                summary=error if result is None else result.summary,
                result={} if result is None else result.data,
            )

        if spent >= budget.max_cost_usd:
            yield event("finding", round_, finding=declined("Stopped at the spending limit before reaching an answer."))
            return

    yield event("finding", budget.max_rounds, finding=declined("Ran out of steps before reaching an answer."))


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


def _run(bench: Workbench, name: str, arguments: dict[str, Any], question: str) -> Result:
    tools: dict[str, Callable[..., Result]] = {
        "look": bench.look,
        "fit": bench.fit,
        "challenge": bench.challenge,
        "compare": bench.compare,
        "simulate": bench.simulate,
    }
    if name not in tools:
        raise ToolError(f"No tool named {name!r}.")
    if name == "simulate":
        changes = arguments.get("changes_percent")
        if not isinstance(changes, dict) or not all(
            isinstance(v, int | float) and not isinstance(v, bool) for v in changes.values()
        ):
            raise ToolError("changes_percent must map a driver to a number.")
        for driver, percent in changes.items():
            if not is_stated(question, float(percent)):
                raise ToolError(f"The question does not ask for {driver} to change by {percent}%.")
    try:
        return tools[name](**arguments)
    except (TypeError, AttributeError) as exc:
        raise ToolError("Those arguments do not match the tool's definition.") from exc


def _finish(bench: Workbench, arguments: dict[str, Any], seen: set[float]) -> Finding:
    answered = arguments.get("status")
    raw = arguments.get("doubts")
    doubts = [d for d in (_checked(x, seen) for x in raw) if d] if isinstance(raw, list) else []
    settle = _checked(arguments.get("would_settle_it"), seen)
    if answered == "declined":
        return Finding(
            status="declined", headline="This data can’t answer that.",
            doubts=doubts, would_settle_it=settle,
            models_tried=bench.models_tried, models_kept=bench.models_kept,
        )
    if answered != "answered":
        raise ToolError("status must be 'answered' or 'declined'.")
    if not bench.outcomes:
        raise ToolError("Simulate the what-if before answering, or decline.")
    if not bench.useful:
        raise ToolError("No model beat guessing the average on unseen weeks, so decline.")
    return Finding(
        status="answered", headline=bench.headline(), outcomes=bench.outcomes, changes=bench.changes,
        doubts=doubts, would_settle_it=settle,
        models_tried=bench.models_tried, models_kept=bench.models_kept,
    )
