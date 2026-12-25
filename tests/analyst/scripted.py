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


def call(name: str, **arguments: Any) -> ToolCall:
    return ToolCall(id=f"call_{name}", name=name, arguments=json.dumps({"why": "Because.", **arguments}))


FINISH = call("finish", status="answered", doubts=["Past data is not proof."], would_settle_it="A test.")

GOOD_RUN: list[list[ToolCall]] = [
    [call("look")],
    [call("fit", outcome="units_sold", drivers=["ad_spend"])],
    [
        call("fit", outcome="units_sold", drivers=BOTH, season=True),
        call("fit", outcome="units_sold", drivers=BOTH, season=True, trend=True),
    ],
    [call("challenge", model="m2", driver="ad_spend", test="chance")],
    [call("compare", outcome="units_sold")],
    [call("simulate", changes_percent={"ad_spend": 100})],
    [FINISH],
]


class Scripted:
    def __init__(self, rounds: list[list[ToolCall]], cost_usd: float = 0.0) -> None:
        self._rounds = list(rounds)
        self._cost = cost_usd
        self.messages: list[dict[str, Any]] = []

    def __call__(self, messages, tools) -> ModelTurn:
        self.messages = messages
        calls = self._rounds.pop(0) if self._rounds else [call("look")]
        return ModelTurn(tool_calls=calls, cost_usd=self._cost)
