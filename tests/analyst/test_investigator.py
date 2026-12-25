"""What code always does, what the model may change, and the rules it cannot talk its way past."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from analyst import Budget, Dataset, ToolCall, investigate
from analyst.investigator import ModelUnavailable
from analyst.numbers import is_stated, is_supported
from studies.agent_vs_script.worlds import QUESTION as STUDY_QUESTION
from studies.agent_vs_script.worlds import build

from .scripted import BOTH, FINISH, GOOD_RUN, QUESTION, SCOPE, Scripted, call, shop

CHECKS = ["look", "fit", "fit", "challenge", "depends_on"]


def _run(rounds, question=QUESTION, budget=None, data=None, **kwargs):
    return list(investigate(question, data or shop(), budget or Budget(), Scripted(rounds, **kwargs)))


def _study(world, *steps):
    data = Dataset(build(world, 0).frame, "week")
    return _run([[SCOPE], *[[s] for s in steps], [FINISH]], question=STUDY_QUESTION, data=data)


def _tools(events, by):
    return [e.tool for e in events if e.kind == "step" and e.by == by]


def test_a_good_run_finds_the_true_effect():
    events = _run(GOOD_RUN)
    finding = events[-1].finding
    assert finding.headline == "Doubling ad spend would probably raise units sold by about 8%."
    units, revenue = finding.outcomes
    assert units.low < 0.08 < units.high
    # Price did not move, so revenue follows units exactly.
    assert (revenue.name, revenue.basis) == ("revenue", "exact")
    assert revenue.value == pytest.approx(units.value)
    assert finding.doubts == ["Past data is not proof."]


def test_code_runs_every_check_even_if_the_model_does_nothing():
    events = _run([[SCOPE], [FINISH]])
    assert _tools(events, "code") == [*CHECKS, "test_unseen", "simulate"]
    assert events[-1].finding.status == "answered"


def test_the_model_cannot_change_the_answer_by_fitting_something_else():
    quiet = _run([[SCOPE], [FINISH]])[-1].finding
    naive = call("fit", outcome="units_sold", drivers=["ad_spend"], season=True)
    assert _run([[SCOPE], [naive], [FINISH]])[-1].finding.outcomes == quiet.outcomes


def test_leaving_out_a_result_of_the_change_corrects_the_answer():
    truth = build("visits", 0).truth
    before = _study("visits")[-1].finding
    events = _study("visits", call("leave_out", column="store_visits"))
    after = events[-1].finding
    assert abs(before.outcomes[0].value - truth) > 0.1
    assert abs(after.outcomes[0].value - truth) < 0.05
    assert after.left_out == {"store_visits": "Because."}


def test_a_column_the_change_does_not_move_cannot_be_left_out():
    step = next(e for e in _study("visits", call("leave_out", column="emails_sent")) if e.tool == "leave_out")
    assert not step.ok
    events = _study("plain", call("leave_out", column="emails_sent"))
    refused = next(e for e in events if e.tool == "leave_out")
    assert "no clear link" in refused.summary
    assert events[-1].finding.left_out == {}


def test_leaving_out_needs_a_reason():
    no_reason = ToolCall("x", "leave_out", json.dumps({"column": "store_visits"}))
    invented = ToolCall("x", "leave_out", json.dumps({"why": "Ads add 77% visits.", "column": "store_visits"}))
    for bad in (no_reason, invented):
        assert _study("visits", bad)[-1].finding.left_out == {}


def test_it_declines_when_the_outcome_drives_the_cause():
    events = _study("reverse")
    assert events[-1].finding.status == "declined"
    assert "units sold drives ad spend" in events[-1].finding.headline
    # The unseen weeks are not opened for an answer that will not be given.
    assert "test_unseen" not in _tools(events, "code")


def test_events_are_ordered_tagged_and_show_which_steps_ran_together():
    events = _run(GOOD_RUN)
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert {e.investigator for e in events} == {"a1"}
    chosen = [e.round for e in events if e.by == "agent" and e.tool in {"fit", "challenge"}]
    assert len(chosen) == 2 and chosen[0] == chosen[1]
    code = [e.round for e in events if e.by == "code"]
    assert len(set(code)) == len(code)


def test_investigations_share_nothing():
    first = investigate(QUESTION, shop(), Budget(), Scripted(GOOD_RUN), investigator="a1")
    second = investigate(QUESTION, shop(), Budget(), Scripted(GOOD_RUN), investigator="a2")
    interleaved = [e for pair in zip(first, second, strict=True) for e in pair]
    results = {
        name: [e.model_dump(exclude={"investigator"}) for e in interleaved if e.investigator == name]
        for name in ("a1", "a2")
    }
    assert results["a1"] == results["a2"]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"outcome": "units_sold", "changes_percent": {"ad_spend": 50}}, "does not ask"),
        ({"outcome": "units_sold", "changes_percent": {"ad_spend": "100"}}, "to a number"),
        ({"outcome": "units_sold", "changes_percent": {"ad_spend": True}}, "to a number"),
        ({"outcome": "units_sold", "changes_percent": {}}, "at least one change"),
        ({"outcome": "units_sold", "changes_percent": {"weather": 100}}, "No numeric column"),
        ({"outcome": "units_sold", "changes_percent": {"revenue": 100}}, "calculated from units_sold"),
        ({"outcome": "revenue", "changes_percent": {"price": 100}}, "Model units_sold instead"),
        ({}, "Give an outcome"),
    ],
)
def test_a_misread_question_is_sent_back(arguments, message):
    events = _run([[call("scope", **arguments)], *GOOD_RUN])
    assert not events[2].ok and message in events[2].summary
    assert events[-1].finding.status == "answered"


def test_a_question_about_something_else_is_declined():
    events = _run([[call("decline")]])
    assert events[-1].finding.status == "declined"
    lost = _run([[call("scope")]] * 5)
    assert "couldn’t work out" in lost[-1].finding.headline


@pytest.mark.parametrize(
    "bad",
    [
        ToolCall("x", "fit", "{not json"),
        ToolCall("x", "fit", "[]"),
        ToolCall("x", "nonsense", "{}"),
        SCOPE,
        call("fit", outcome="units_sold"),
        call("fit", outcome="units_sold", drivers=["weather"]),
        call("fit", outcome="units_sold", drivers=["revenue"]),
        call("fit", outcome="units_sold", drivers=BOTH, delays={"ad_spend": [99]}),
        call("fit", outcome="units_sold", drivers=BOTH, delays=[1]),
        call("challenge", model="m9", driver="price", test="chance"),
        call("leave_out", column="ad_spend"),
        call("leave_out", column="weather"),
        call("leave_out"),
    ],
)
def test_a_bad_call_is_reported_back_and_the_run_continues(bad):
    events = _run([[SCOPE], [bad], [FINISH]])
    steps = [e for e in events if e.kind == "step" and e.by == "agent"]
    assert not steps[1].ok and steps[1].summary
    assert events[-1].finding.status == "answered"


def test_an_invented_number_is_withheld_but_a_repeated_one_is_kept():
    def why(text):
        step = ToolCall("x", "fit", json.dumps({"why": text, "outcome": "units_sold", "drivers": BOTH}))
        return [e for e in _run([[SCOPE], [step], [FINISH]]) if e.by == "agent" and e.tool == "fit"][0].why

    assert why("Ads alone look like they raise sales 28.9%, or about 29%.")
    assert why("The misses cluster in December.")
    assert why("Ads raise sales 41%.") is None


def test_running_out_of_steps_or_money_still_gives_the_checked_answer():
    quiet = _run([[SCOPE], [FINISH]])[-1].finding.outcomes
    steps = _run([[SCOPE]], budget=Budget(max_rounds=3))
    assert steps[-1].finding.outcomes == quiet
    money = _run([[SCOPE]], budget=Budget(max_cost_usd=0.02), cost_usd=0.01)
    assert money[-1].finding.outcomes == quiet
    assert money[-1].cost_usd == pytest.approx(0.02)


def test_an_unreachable_model_fails_before_the_question_is_read_but_not_after():
    def down(messages, tools):
        raise ModelUnavailable

    events = list(investigate(QUESTION, shop(), Budget(), down))
    assert events[-1].kind == "failed" and events[-1].finding is None

    def then_down(messages, tools, _model=Scripted([[SCOPE]])):
        if tools[0]["function"]["name"] != "scope":
            raise ModelUnavailable
        return _model(messages, tools)

    assert list(investigate(QUESTION, shop(), Budget(), then_down))[-1].finding.status == "answered"


def test_the_model_never_sees_the_held_back_weeks():
    model = Scripted(GOOD_RUN)
    list(investigate(QUESTION, shop(), Budget(), model))
    text = json.dumps(model.messages)
    data = shop()
    held_back = data.frame["week"].iloc[data.explored_rows :]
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
