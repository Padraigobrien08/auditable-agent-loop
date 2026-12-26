"""
Fixed behaviours in the agent's seat, to show the least and most an agent could add.

Each runs through the real investigation with a stand-in for the model, so code's checks and
refusals apply to it as they do to the agent.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pandas as pd

from analyst import Dataset, ModelTurn, ToolCall
from studies.agent_vs_script.run_models import agent
from studies.agent_vs_script.score import Answer


def _call(name: str, **arguments: object) -> ToolCall:
    return ToolCall(name, name, json.dumps({"why": "Fixed policy.", **arguments}))


def leaving_out(frame: pd.DataFrame, columns: list[str]) -> Answer:
    """Say that the change causes these columns, whenever asked, and nothing else."""
    scope, finish = (
        _call("scope", outcome="units_sold", changes_percent={"ad_spend": 100}),
        _call("finish", doubts=[], would_settle_it=""),
    )

    def stand_in(messages, tools) -> ModelTurn:
        first = tools[0]["function"]
        if first["name"] == "judge":
            asked = [c for c in first["parameters"]["properties"] if c != "why"]
            verdicts = {
                c: {"reason": "", "verdict": "caused_by_change" if c in columns else "separate_cause"} for c in asked
            }
            return ModelTurn(tool_calls=[_call("judge", **verdicts)])
        return ModelTurn(tool_calls=[scope if first["name"] == "scope" else finish])

    return agent(Dataset(frame, "week"), stand_in)[0]


def _other_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if c not in {"week", "ad_spend", "units_sold", "revenue"}]


#: Each takes the table and the columns that ads really cause.
POLICIES: dict[str, Callable[[pd.DataFrame, list[str]], Answer]] = {
    "code_only": lambda frame, results: leaving_out(frame, []),
    "leave_out_all": lambda frame, results: leaving_out(frame, _other_columns(frame)),
    "ideal": lambda frame, results: leaving_out(frame, results),
}
