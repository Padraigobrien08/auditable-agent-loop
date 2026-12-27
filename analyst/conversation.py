"""
One agent answering required questions, each with a tool call, within a spending limit.

Every question must be answered, because in ``studies/`` the model skipped what was optional.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from .events import Event
from .investigator import Model, ModelTurn, _assistant_message, _checked, _json, _parse
from .numbers import numbers_in
from .patterns import IdeaError
from .workbench import ToolError

_TRIES = 3


class Conversation:
    def __init__(self, name: str, prompt: str, about: dict[str, Any], limit: float, model: Model) -> None:
        self._name, self._limit, self._model, self._round = name, limit, model, 0
        self.spent = 0.0
        self._seen = numbers_in(about)
        self._messages: list[dict[str, Any]] = [
            {"role": "system", "content": prompt}, {"role": "user", "content": _json(about)},
        ]

    def checked(self, words: Any) -> str | None:
        """The agent's own words, or nothing if they state a number no tool gave it."""
        return _checked(words, self._seen)

    def require(self, tools: list[dict[str, Any]], use: Any) -> Generator[Event, None, None]:
        """Ask until one answer is usable. Any further calls in the same turn are refused."""
        names = {t["function"]["name"] for t in tools}
        for _ in range(_TRIES):
            if self.spent >= self._limit:
                return
            turn: ModelTurn = self._model(self._messages, tools)
            self.spent += turn.cost_usd
            self._round += 1
            self._messages.append(_assistant_message(turn))
            if not turn.tool_calls:
                self._messages.append({"role": "user", "content": "Answer by calling the tool."})
            done = False
            for call in turn.tool_calls:
                why, arguments, summary, result, error = None, {}, None, {}, None
                try:
                    if done or call.name not in names:
                        raise ToolError("Give one answer, with the tool you were given.")
                    arguments = _parse(call.arguments)
                    why = _checked(arguments.pop("why", None), self._seen)
                    summary, result = use(call.name, arguments)
                    done = True
                except (ToolError, IdeaError) as exc:
                    error = str(exc)
                reply = {"error": error} if error else {"result": summary}
                self._seen |= numbers_in(reply)
                self._messages.append({"role": "tool", "tool_call_id": call.id, "content": _json(reply)})
                yield self.step(
                    call.name, why=why, arguments={} if error else arguments, ok=error is None,
                    summary=error or summary, result=result,
                )
            if done:
                return

    def tell(self, content: dict[str, Any]) -> None:
        self._seen |= numbers_in(content)
        self._messages.append({"role": "user", "content": _json(content)})

    def step(self, tool: str, **fields: Any) -> Event:
        return Event(
            investigator=self._name, seq=0, round=self._round, kind="step", tool=tool,
            cost_usd=round(self.spent, 6), **fields,
        )


def tool(name: str, description: str, properties: dict[str, Any], optional: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "additionalProperties": False,
        "required": [p for p in properties if p not in optional],
    }}}


def text(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}
