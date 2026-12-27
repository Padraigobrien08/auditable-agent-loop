"""A stand-in for the model that replays fixed tool calls. No network."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

import scripts.build_sales_dataset as sales
from analyst import Dataset, ModelTurn, ToolCall

QUESTION = "What if we doubled our ad spend?"
BOTH = ["price", "ad_spend"]


def shop() -> Dataset:
    return Dataset(pd.read_csv(sales.OUTPUT), "week")


def call(name: str, /, **arguments: Any) -> ToolCall:
    return ToolCall(id=f"call_{name}", name=name, arguments=json.dumps({"why": "Because.", **arguments}))


SCOPE = call("scope", outcome="units_sold", changes_percent={"ad_spend": 100})
FINISH = call("finish", doubts=["Past data is not proof."], would_settle_it="A test.")

GOOD_RUN: list[list[ToolCall]] = [
    [SCOPE],
    [
        call("fit", outcome="units_sold", drivers=BOTH, season=True),
        call("challenge", model="m2", driver="ad_spend", test="chance"),
    ],
    [FINISH],
]


def judge(tools: list[dict[str, Any]], verdicts: dict[str, str]) -> ToolCall:
    asked = [c for c in tools[0]["function"]["parameters"]["properties"] if c != "why"]
    return call(
        "judge",
        **{c: {"reason": f"Because of what {c} means.", "verdict": verdicts.get(c, "separate_cause")} for c in asked},
    )


class Scripted:
    """Plays the rounds in order. Asked to judge, it gives ``verdicts``, or "separate_cause"."""

    def __init__(
        self, rounds: list[list[ToolCall]], cost_usd: float = 0.0, verdicts: dict[str, str] | None = None
    ) -> None:
        self._verdicts = verdicts or {}
        self._rounds = list(rounds)
        self._cost = cost_usd
        self.messages: list[dict[str, Any]] = []

    def __call__(self, messages, tools) -> ModelTurn:
        self.messages = messages
        if tools[0]["function"]["name"] == "judge":
            return ModelTurn(tool_calls=[judge(tools, self._verdicts)], cost_usd=self._cost)
        calls = self._rounds.pop(0) if self._rounds else [call("nothing")]
        return ModelTurn(tool_calls=calls, cost_usd=self._cost)
