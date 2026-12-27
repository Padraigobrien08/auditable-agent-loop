"""
Fixed ways of judging what is behind a pattern, run through the app's own search. No model is called.

Each one plays the agent's part and answers only the question that can change a result: which other
columns cause both of the pair.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from analyst import Model, ModelTurn, ToolCall
from analyst.patterns import order

from .tables import World

#: Given the pair and the other columns, the ones to call a common cause.
Judge = Callable[[World, frozenset[str], list[str]], set[str]]


def _nothing(world: World, pair: frozenset[str], others: list[str]) -> set[str]:
    """Code alone: every link that passes is reported."""
    return set()


def _everything(world: World, pair: frozenset[str], others: list[str]) -> set[str]:
    """Allow for every other column, just in case."""
    return set(others)


def _what_came_first(world: World, pair: frozenset[str], others: list[str]) -> set[str]:
    """Allow for a column if it clearly comes before both of the pair."""
    early = world.table.explored
    return {c for c in others if all(order(early, c, member).outcome == "yes" for member in pair)}


def _ideal(world: World, pair: frozenset[str], others: list[str]) -> set[str]:
    return set(world.causes_both.get(pair, ()))


POLICIES: dict[str, Judge] = {
    "code_only": _nothing, "allow_for_all": _everything, "what_came_first": _what_came_first, "ideal": _ideal,
}


def as_model(world: World, judge: Judge) -> Model:
    def answer(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelTurn:
        asked = tools[0]["function"]
        reply: dict[str, Any]
        if asked["name"] == "suspects":
            others = list(asked["parameters"]["properties"])
            pair = json.loads(messages[1]["content"])["columns_in_it"]
            blamed = judge(world, frozenset(pair), others)
            name, reply = "suspects", {
                c: {"reason": "A fixed rule.", **{m: f"{c} causes {m}" if c in blamed else "neither" for m in pair}}
                for c in others
            }
        elif asked["name"] == "conclude":
            name, reply = "conclude", {"explanation": "None.", "would_disprove": "None.", "interest": "obvious"}
        else:
            name, reply = "no_test", {"why": "A fixed rule."}
        return ModelTurn(tool_calls=[ToolCall("1", name, json.dumps(reply))])

    return answer
