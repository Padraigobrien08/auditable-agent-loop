"""Study 4's tables, scoring and rules, with no model."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from analyst import Report
from analyst.events import Insight
from studies.agents_on_patterns import run_models
from studies.agents_on_patterns.analyse import RIVAL, difference, judgements, load
from studies.agents_on_patterns.policies import POLICIES, as_model
from studies.agents_on_patterns.run_models import HIDDEN, NAMED
from studies.agents_on_patterns.run_policies import balance
from studies.agents_on_patterns.score import grade
from studies.agents_on_patterns.tables import FIRST_STUDY_SEED, KINDS, build


def test_the_tables_know_which_links_are_real():
    for kind, false_pair in (("common_cause", True), ("step_in_between", False), ("result", False), ("real", False)):
        world = build(kind, 0)
        assert (frozenset((world.roles["a"], world.roles["b"])) not in world.real) == false_pair
    world = build("common_cause", 0)
    assert world.causes_both[frozenset((world.roles["a"], world.roles["b"]))] == {world.roles["c"]}


def test_hiding_names_changes_only_the_names():
    shown, hidden = build("result", 3), build("result", 3, hide_names=True)
    assert (shown.table.frame.to_numpy() == hidden.table.frame.to_numpy()).all()
    assert all(c.startswith("metric_") for c in hidden.table.frame) and len(hidden.real) == len(shown.real)


def test_practice_stories_are_not_used_in_the_study_and_all_study_stories_are():
    for kind, spec in KINDS.items():
        assert not set(spec.practice) & set(spec.study)
        # Without building the tables' numbers again for each: sixteen seeds cover every story twice over.
        seen = {(s % len(spec.study), (s + s // 8) % 2) for s in range(FIRST_STUDY_SEED, FIRST_STUDY_SEED + 16)}
        assert seen == {(story, d) for story in range(len(spec.study)) for d in (0, 1)}, kind


def _report(*headlines: str, status: str = "held_up") -> Report:
    return Report(explored="", held_back="", insights=[
        Insight(investigator="p1", status=status, headline=h, detail="") for h in headlines  # type: ignore[arg-type]
    ])


def test_scoring_reads_both_columns_and_ignores_what_was_allowed_for():
    world = build("common_cause", 0)
    a, b, c = (world.table.columns[world.roles[r]].label for r in "abc")
    causes = [f"When {c} is high, {a} tends to be higher too.", f"When {c} is high, {b} tends to be higher 2 months later, even allowing for {a}."]
    assert grade(world, _report(*causes)).right
    false = grade(world, _report(*causes, f"When {a} is high, {b} tends to be higher too."))
    assert (false.right, false.false_links, false.lost_links) == (False, 1, 0)
    assert grade(world, _report(causes[0])).lost_links == 1
    assert grade(world, _report(*causes, status="explained_away")).lost_links == 2


def test_reporting_everything_or_nothing_scores_fifty():
    rows = pd.DataFrame([
        {"who": who, "world": kind, "right": right if kind != "common_cause" else False, "false_links": false}
        for who, right, false in (("all", True, 1), ("none", False, 0)) for kind in KINDS
    ])
    assert balance(rows).to_dict() == {"all": 50.0, "none": 50.0}


def test_a_perfect_judge_catches_a_common_cause_that_acts_with_a_delay(tmp_path, monkeypatch):
    # The app once allowed for a cause at a single moment, and missed this.
    world = build("common_cause", 1)
    assert world.delayed
    row = run_models.one((1, "common_cause", NAMED), as_model(world, POLICIES["ideal"]), "scripted")
    assert row["right"] and not row["failed"]
    said = judgements(pd.DataFrame([row]))
    assert said.loc[(NAMED, "common_cause"), "common_cause"] == 1


def test_runs_are_saved_resumed_and_stopped_by_the_limit(tmp_path, monkeypatch):
    made = []

    def fake(job, model, model_name):
        made.append(job)
        return {"seed": job[0], "world": job[1], "who": job[2], "cost_usd": 0.1}

    monkeypatch.setattr(run_models, "one", fake)
    jobs = [(s, "real", who) for s in range(3) for who in (NAMED, HIDDEN)]
    # 0.1 is set aside for each run in progress, so a third would not fit.
    assert run_models.run_all(jobs, None, tmp_path, 0.25, "m") == 4  # type: ignore[arg-type]
    assert run_models.run_all(jobs, None, tmp_path, 5.0, "m") == 0  # type: ignore[arg-type]
    assert sorted(made) == sorted(jobs)


@pytest.mark.parametrize(("wins", "above_zero"), [(12, True), (0, False)])
def test_the_rule_compares_the_same_tables(tmp_path, wins, above_zero):
    rows = [
        {"seed": s, "world": kind, "who": who, "false_links": 0, "right": who == NAMED and s < wins}
        for kind in KINDS for s in range(16) for who in (NAMED, RIVAL)
    ]
    rows.append({"seed": 99, "world": "real", "who": NAMED, "false_links": 0, "right": True})  # Not a full set.
    (tmp_path / "rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert 99 not in set(load(tmp_path)["seed"])
    gap, low, _ = difference(load(tmp_path), NAMED, RIVAL)
    assert gap == pytest.approx(50 * wins / 16) and (low > 0) == above_zero
