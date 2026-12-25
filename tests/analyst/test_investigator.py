"""The loop, its limits, and the rules the model cannot talk its way past."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from analyst import Budget, ToolCall, investigate
from analyst.investigator import ModelUnavailable
from analyst.numbers import is_stated, is_supported

from .scripted import BOTH, FINISH, GOOD_RUN, QUESTION, Scripted, call, shop


def _run(rounds, question=QUESTION, budget=None, **kwargs):
    return list(investigate(question, shop(), budget or Budget(), Scripted(rounds, **kwargs)))


def test_a_good_run_finds_the_true_effect_and_drops_the_misleading_model():
    events = _run(GOOD_RUN)
    finding = events[-1].finding
    assert finding.status == "answered"
    assert finding.headline == "Doubling ad spend would probably raise units sold by about 8%."
    units, revenue = finding.outcomes
    assert units.low < 0.08 < units.high
    # Price did not move, so revenue follows units exactly.
    assert (revenue.name, revenue.basis) == ("revenue", "exact")
    assert revenue.value == pytest.approx(units.value)
    compared = next(e for e in events if e.tool == "compare")
    assert "m1" in compared.result["dropped"]
    assert (finding.models_tried, finding.models_kept) == (3, len(compared.result["kept"]))


def test_events_are_ordered_tagged_and_show_which_steps_ran_together():
    events = _run(GOOD_RUN)
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert {e.investigator for e in events} == {"a1"}
    fits = [e.round for e in events if e.tool == "fit"]
    assert fits[1] == fits[2] != fits[0]


def test_investigations_share_nothing():
    first = investigate(QUESTION, shop(), Budget(), Scripted(GOOD_RUN), investigator="a1")
    second = investigate(QUESTION, shop(), Budget(), Scripted(GOOD_RUN), investigator="a2")
    interleaved = [e for pair in zip(first, second, strict=True) for e in pair]
    results = {
        name: [e.model_dump(exclude={"investigator"}) for e in interleaved if e.investigator == name]
        for name in ("a1", "a2")
    }
    assert results["a1"] == results["a2"]


def _errors(rounds, **kwargs):
    return [e.summary for e in _run(rounds, budget=Budget(max_rounds=len(rounds)), **kwargs) if not e.ok]


def test_no_model_can_be_fitted_after_the_held_back_weeks_are_opened():
    fit = call("fit", outcome="units_sold", drivers=BOTH, season=True)
    later = call("fit", outcome="units_sold", drivers=["price"])
    compare = call("compare", outcome="units_sold")
    rival = call("fit", outcome="units_sold", drivers=BOTH)
    assert "no new models" in _errors([[fit, rival], [compare], [later]])[0]
    assert "already been used" in _errors([[fit, rival], [compare], [compare]])[0]


def test_one_model_cannot_be_compared_with_nothing():
    fit = call("fit", outcome="units_sold", drivers=BOTH, season=True)
    assert "nothing to be compared with" in _errors([[fit], [call("compare", outcome="units_sold")]])[0]


def test_a_model_that_predicts_well_for_the_wrong_reason_is_dropped():
    # Without price, both models miss the unseen weeks about equally. Only one allows for December.
    ads, seasonal = (call("fit", outcome="units_sold", drivers=["ad_spend"], season=s) for s in (False, True))
    events = _run([[ads], [seasonal], *GOOD_RUN[4:]])
    assert events[1].result["columns_not_tried_in_any_model"] == ["price"]
    compared = next(e for e in events if e.tool == "compare")
    assert compared.result["dropped_because_a_fuller_model_changes_the_effect"] == {"m1": "m2"}
    units = events[-1].finding.outcomes[0]
    assert units.low < 0.08 < units.high < 0.2


def test_answers_need_a_simulation_and_a_useful_model():
    assert "Simulate" in _errors([[FINISH]])[0]


def test_only_the_change_in_the_question_can_be_simulated():
    rounds = [*GOOD_RUN[:5], [call("simulate", changes_percent={"ad_spend": 50})]]
    assert "does not ask" in _errors(rounds)[0]


def test_a_total_cannot_be_explained_by_its_own_parts():
    rounds = [
        [call("fit", outcome="units_sold", drivers=["revenue"])],
        [call("fit", outcome="revenue", drivers=["price", "ad_spend"])],
    ]
    circular, partial = _errors(rounds)
    assert "calculated from units_sold" in circular
    assert "Model units_sold instead" in partial


@pytest.mark.parametrize(
    "bad",
    [
        ToolCall("x", "fit", "{not json"),
        ToolCall("x", "fit", "[]"),
        ToolCall("x", "nonsense", "{}"),
        call("fit", outcome="units_sold"),
        call("fit", outcome="units_sold", drivers=["weather"]),
        call("fit", outcome="units_sold", drivers=BOTH, delays={"ad_spend": [99]}),
        call("fit", outcome="units_sold", drivers=BOTH, delays=[1]),
        call("challenge", model="m9", driver="price", test="chance"),
        call("simulate", changes_percent={"ad_spend": "100"}),
        call("simulate", changes_percent={"ad_spend": True}),
        call("compare", outcome="units_sold"),
    ],
)
def test_a_bad_call_is_reported_back_and_the_run_continues(bad):
    events = _run([[bad], *GOOD_RUN])
    assert not events[1].ok and events[1].summary
    assert events[-1].finding.status == "answered"


def test_an_invented_number_is_withheld_but_a_repeated_one_is_kept():
    def why(text):
        rounds = [
            [call("fit", outcome="units_sold", drivers=["ad_spend"])],
            [ToolCall("x", "look", json.dumps({"why": text}))],
        ]
        return _run(rounds)[2].why

    assert why("Ads look like they raise sales 28.9%, or about 29%.")
    assert why("The misses cluster in December.")
    assert why("Ads raise sales 41%.") is None


def test_limits_end_a_run_with_an_honest_answer():
    steps = _run([], budget=Budget(max_rounds=4))
    assert steps[-1].finding.status == "declined"
    assert "Ran out of steps" in steps[-1].finding.headline
    money = _run([], budget=Budget(max_cost_usd=0.02), cost_usd=0.01)
    assert "spending limit" in money[-1].finding.headline
    assert money[-1].cost_usd == pytest.approx(0.02)


def test_an_unreachable_model_is_a_failure_not_a_finding():
    def down(messages, tools):
        raise ModelUnavailable

    events = list(investigate(QUESTION, shop(), Budget(), down))
    assert events[-1].kind == "failed" and events[-1].finding is None


def test_the_model_never_sees_the_held_back_weeks_before_comparing():
    model = Scripted(GOOD_RUN[:4])
    list(investigate(QUESTION, shop(), Budget(max_rounds=4), model))
    text = json.dumps(model.messages)
    data = shop()
    held_back = data.frame["week"].iloc[data.explored_rows:]
    assert not [week for week in held_back if week in text]


@pytest.mark.parametrize(
    ("question", "percent", "stated"),
    [
        ("What if we doubled ads?", 100, True),
        ("What if we halve ads?", -50, True),
        ("What if we raise prices 10%?", 10, True),
        ("What if we cut prices by 10%?", -10, True),
        ("What if we cut prices by 10%?", 10, False),
        ("What if we raise prices 10%?", 20, False),
        ("What if we raise prices?", 10, False),
    ],
)
def test_the_change_must_be_stated(question, percent, stated):
    assert is_stated(question, percent) is stated


def test_rounding_a_seen_number_is_allowed():
    assert is_supported("about 8%, in 2023-12-04", {7.8})
    assert not is_supported("about 9%", {7.8})


def test_the_analyst_does_not_import_the_platform():
    root = Path(__file__).resolve().parents[2] / "analyst"
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [a.name for a in node.names] if isinstance(node, ast.Import)
                else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0
                else []
            )
            assert not [n for n in names if n.split(".")[0] in {"backend", "edgar_project", "src", "openai"}]
