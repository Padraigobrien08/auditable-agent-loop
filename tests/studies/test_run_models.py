"""The paid runner, with a scripted model: grading, the spending limit, resuming and failures."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from analyst import ModelTurn
from analyst.investigator import ModelUnavailable
from studies.agent_vs_script import run_models
from studies.agent_vs_script.analyse import BASELINE, agent_chooses, difference, load
from studies.agent_vs_script.worlds import TRAPS
from tests.analyst.scripted import BOTH, FINISH, call

FIT = call("fit", outcome="units_sold", drivers=BOTH, season=True, trend=True)
STEPS = [
    FIT,
    call("fit", outcome="units_sold", drivers=BOTH),
    call("compare", outcome="units_sold"),
    call("simulate", changes_percent={"ad_spend": 100}),
    FINISH,
]


def _sensible(messages, tools):
    """Picks its step from how far the conversation has got, so runs can share it."""
    return ModelTurn(tool_calls=[STEPS[sum(m["role"] == "assistant" for m in messages)]], cost_usd=0.01)


@pytest.fixture(autouse=True)
def _quick(monkeypatch):
    monkeypatch.setattr(run_models, "TRAPS", {k: TRAPS[k] for k in ("plain", "visits")})
    monkeypatch.setattr(run_models.time, "sleep", lambda seconds: None)


def test_both_arms_are_graded_saved_and_not_repeated(tmp_path):
    assert run_models.run_all(_sensible, range(1), tmp_path, 5, "fake") == 0
    rows = load(tmp_path)
    assert sorted(zip(rows["who"], rows["world"], strict=True)) == [
        ("agent", "plain"), ("agent", "visits"), ("one_choice", "plain"), ("one_choice", "visits"),
    ]
    assert set(rows["grade"]) == {"right"}
    assert rows.set_index("who").loc["agent", "cost_usd"].tolist() == pytest.approx([0.05, 0.05])

    def never(messages, tools):
        raise AssertionError("already done")

    assert run_models.run_all(never, range(1), tmp_path, 5, "fake") == 0
    assert len(load(tmp_path)) == 4


def test_it_stops_before_passing_the_limit(tmp_path):
    assert run_models.run_all(_sensible, range(1), tmp_path, 0.09, "fake") == 4
    assert not list(tmp_path.glob("*.jsonl"))


def test_a_run_that_never_finishes_is_recorded_as_unhelpful(tmp_path):
    def down(messages, tools):
        raise ModelUnavailable

    run_models.run_all(down, range(1), tmp_path, 5, "fake")
    rows = load(tmp_path)
    assert rows["failed"].all() and set(rows["grade"]) == {"unhelpful"}


def test_one_choice_treats_a_broken_choice_as_declining():
    from analyst import Dataset, ToolCall

    data = Dataset(run_models.build("plain", 0).frame, "week")
    for arguments in ("{bad", "[]", json.dumps({"outcome": "units_sold", "drivers": ["price"]})):
        answer, _, _ = run_models.one_choice(
            data, lambda m, t, a=arguments: ModelTurn(tool_calls=[ToolCall("x", "fit", a)])
        )
        assert answer.declined


def _rows(agent_right: int, agent_misleading: int = 0):
    rows = []
    for world in ("plain", "visits"):
        for seed in range(20):
            grade = "right" if seed < agent_right else "misleading" if seed >= 20 - agent_misleading else "unhelpful"
            rows += [
                {"world": world, "seed": seed, "who": "agent", "grade": grade},
                {"world": world, "seed": seed, "who": BASELINE, "grade": "right" if seed < 10 else "unhelpful"},
            ]
    return pd.DataFrame(rows)


def test_the_decision_rule():
    assert difference(_rows(18), "agent")[0] == pytest.approx(0.4)
    assert agent_chooses(_rows(18))
    assert not agent_chooses(_rows(10))
    assert not agent_chooses(_rows(18, agent_misleading=1))
