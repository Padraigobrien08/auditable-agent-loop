"""The shops must be fair (solvable) and the traps must be real (a careless answer fails)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from agentic.simulation import fit_driver_model, outcome_ratio
from analyst import Dataset
from analyst.workbench import Workbench
from studies.agent_vs_script.score import Answer, grade
from studies.agent_vs_script.scripts import ads_only, try_everything
from studies.agent_vs_script.worlds import TRAPS, World, build

SEEDS = range(25)
SOLVABLE = [name for name, trap in TRAPS.items() if trap.solution]
HARMLESS = {"plain", "no_effect", "visits"}


def test_shops_are_repeatable_and_differ_by_seed():
    assert build("season", 3).frame.equals(build("season", 3).frame)
    assert build("season", 3).truth != build("season", 4).truth


@pytest.mark.parametrize("name", SOLVABLE)
def test_a_model_that_knows_the_trap_recovers_the_truth(name):
    settings = {"season": False, **TRAPS[name].solution}
    errors = []
    for seed in SEEDS:
        world = build(name, seed)
        model = fit_driver_model(world.frame, outcome="units_sold", time_column="week", **settings)
        errors.append(outcome_ratio(model, {"ad_spend": 1.0}).value - 1 - world.truth)
    assert abs(sum(errors) / len(errors)) < 0.01
    assert sum(abs(e) <= 0.05 for e in errors) >= 0.9 * len(errors)


@pytest.mark.parametrize("name", sorted(set(TRAPS) - HARMLESS))
def test_ignoring_the_trap_usually_misleads(name):
    worlds = [build(name, seed) for seed in SEEDS]
    assert sum(grade(w, ads_only(w.frame)) != "right" for w in worlds) >= 0.7 * len(worlds)


def test_allowing_for_visits_hides_what_ads_do():
    world = build("visits", 0)
    fit = {"outcome": "units_sold", "time_column": "week", "season": False}
    blocked = fit_driver_model(world.frame, drivers=["ad_spend", "price", "store_visits"], **fit)
    assert outcome_ratio(blocked, {"ad_spend": 1.0}).value - 1 < world.truth / 2


def _world(expected, truth):
    return World("x", 0, build("plain", 0).frame, expected, truth)


@pytest.mark.parametrize(
    ("expected", "truth", "answer", "result"),
    [
        ("effect", 0.15, Answer(True, value=0.12), "right"),
        ("effect", 0.15, Answer(True, value=0.30), "misleading"),
        ("effect", 0.15, Answer(False), "unhelpful"),
        ("effect", 0.15, Answer(False, declined=True), "unhelpful"),
        ("no_effect", 0.0, Answer(True, value=0.01), "misleading"),
        ("no_effect", 0.0, Answer(False), "right"),
        ("no_effect", 0.0, Answer(False, declined=True), "unhelpful"),
        ("no_claim", None, Answer(True, value=0.1), "misleading"),
        ("no_claim", None, Answer(False), "right"),
        ("no_claim", None, Answer(False, declined=True), "right"),
    ],
)
def test_grades(expected, truth, answer, result):
    assert grade(_world(expected, truth), answer) == result


def test_try_everything_answers_a_plain_shop():
    world = build("plain", 0)
    assert grade(world, try_everything(world.frame)) == "right"


@pytest.mark.parametrize(
    ("name", "fit", "expected"),
    [
        ("price_cuts", {"drivers": ["ad_spend", "price"]}, False),
        ("growth", {"drivers": ["ad_spend"], "trend": True}, False),
        ("reverse", {"drivers": ["ad_spend", "price"]}, True),
    ],
)
def test_the_backwards_check_only_fires_when_the_cause_runs_backwards(name, fit, expected):
    fired = 0
    for seed in SEEDS:
        bench = Workbench(Dataset(build(name, seed).frame, "week"))
        bench.fit("units_sold", **fit)
        fired += bench.challenge("m1", "ad_spend", "reverse").data["clear_sign_of_reverse"]
    assert fired >= 0.9 * len(SEEDS) if expected else fired <= 0.2 * len(SEEDS)


def test_nothing_that_answers_can_see_the_truth():
    root = Path(__file__).resolve().parents[2]
    for path in [*(root / "analyst").rglob("*.py"), root / "studies/agent_vs_script/scripts.py"]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert "worlds" not in (node.module or "") and "worlds" not in [a.name for a in node.names]
