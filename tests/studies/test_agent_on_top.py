"""Study 2's shops must need judgement: no fixed rule may do well, and the right choice must."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pandas as pd
import pytest

from analyst import ModelTurn
from studies.agent_on_top import analyse, run_models
from studies.agent_on_top.policies import POLICIES
from studies.agent_on_top.shops import KINDS, build, hidden_names
from studies.agent_vs_script.analyse import load
from studies.agent_vs_script.score import grade
from studies.ask_directly.judgements import tally
from tests.analyst.scripted import FINISH, SCOPE, judge

SEEDS = range(12)


def _right(kind: str, policy: str) -> float:
    shops = [build(kind, seed) for seed in SEEDS]
    results = list(KINDS[kind].results)
    return sum(grade(s, POLICIES[policy](s.frame, results)) == "right" for s in shops) / len(shops)


@pytest.mark.parametrize("kind", KINDS)
def test_the_right_choice_usually_finds_the_truth(kind):
    assert _right(kind, "ideal") >= 0.7


@pytest.mark.parametrize("kind", [k for k, spec in KINDS.items() if spec.results])
def test_never_leaving_a_column_out_fails_where_ads_cause_it(kind):
    assert _right(kind, "code_only") <= 0.2


@pytest.mark.parametrize("kind", [k for k, spec in KINDS.items() if spec.causes])
def test_leaving_everything_out_fails_where_a_column_is_a_cause(kind):
    assert _right(kind, "leave_out_all") <= 0.2


def test_hiding_names_changes_nothing_else():
    for kind in KINDS:
        named, hidden = build(kind, 3), build(kind, 3, hide_names=True)
        assert (named.frame.to_numpy() == hidden.frame.to_numpy()).all()
        assert named.truth == hidden.truth
        assert not {*KINDS[kind].results, *KINDS[kind].causes, "emails_sent"} & set(hidden.frame.columns)
    # The column order gives nothing away: results and causes both come first and second.
    assert hidden_names("both") == {"competitor_price": "metric_a", "emails_sent": "metric_b", "web_visits": "metric_c"}


def test_the_runner_shows_and_hides_names(tmp_path):
    seen: dict[bool, str] = {}

    def model(messages, tools):
        text = json.dumps(messages)
        seen["metric_a" in text] = text
        name = tools[0]["function"]["name"]
        if name == "judge":
            return ModelTurn(tool_calls=[judge(tools, {})])
        return ModelTurn(tool_calls=[SCOPE if name == "scope" else FINISH])

    assert run_models.run_all(model, 0, 2, 1, tmp_path, 5, "fake") == 0
    rows = load(tmp_path)
    assert rows.groupby("who").size().to_dict() == {run_models.NAMED: 16, run_models.HIDDEN: 8}
    assert "web_visits" not in seen[True]


def _rows(named: int, hidden: int, misleading: int = 0) -> pd.DataFrame:
    def graded(who, right, wrong=0):
        return [
            {"world": k, "seed": s, "who": who,
             "grade": "right" if s < right else "misleading" if s >= 20 - wrong else "unhelpful"}
            for k in KINDS for s in range(20)
        ]

    return pd.DataFrame(
        graded(run_models.NAMED, named, misleading) + graded(run_models.HIDDEN, hidden) + graded(analyse.FLOOR, 10)
    )


def test_the_decision_rules():
    assert analyse.agent_keeps_its_say(_rows(16, 10))
    assert not analyse.agent_keeps_its_say(_rows(11, 10))
    assert not analyse.agent_keeps_its_say(_rows(16, 10, misleading=2))
    assert analyse.names_matter(_rows(16, 10))
    assert not analyse.names_matter(_rows(16, 16))


def test_the_analyst_is_not_told_these_column_names():
    root = Path(__file__).resolve().parents[2]
    names = {n for spec in KINDS.values() for n in (*spec.results, *spec.causes)}
    prompt = (root / "analyst" / "prompt.py").read_text(encoding="utf-8")
    assert not [n for n in names if n in prompt or n.replace("_", " ") in prompt]
    for path in (root / "analyst").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert "studies" not in (node.module or "")


def test_judgements_are_counted_by_what_the_column_really_is(tmp_path):
    def model(messages, tools):
        name = tools[0]["function"]["name"]
        if name == "judge":
            return ModelTurn(tool_calls=[judge(tools, {"web_visits": "caused_by_change", "metric_c": "cannot_tell"})])
        return ModelTurn(tool_calls=[SCOPE if name == "scope" else FINISH])

    run_models.run_all(model, 0, 1, 1, tmp_path, 5, "fake")
    counts = {}
    for who in (run_models.NAMED, run_models.HIDDEN):
        rows = [json.loads(line) for line in (tmp_path / f"model-{who}.jsonl").open(encoding="utf-8")]
        counts[who] = tally(rows, hidden=who == run_models.HIDDEN)
    assert counts[run_models.NAMED]["ads cause it"]["caused_by_change"] == 2
    assert set(counts[run_models.NAMED]["separate cause"]) == {"separate_cause"}
    # In "both", web visits are shown as metric_c when names are hidden.
    assert counts[run_models.HIDDEN]["ads cause it"]["cannot_tell"] == 1
