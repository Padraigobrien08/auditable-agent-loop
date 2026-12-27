"""Code finds the patterns, an agent investigates each, and only what holds on later months is believed."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from analyst import Budget, Column, Table, find_insights
from analyst.insights import _directions, _suspicion, scan
from analyst.investigator import ModelTurn, ModelUnavailable
from analyst.patterns import link, order, season, trend
from tests.analyst.scripted import call

MONTHS = 600


def _wander(rng: np.random.Generator, stays: float = 0.7) -> np.ndarray:
    out = np.zeros(MONTHS)
    for i in range(1, MONTHS):
        out[i] = stays * out[i - 1] + rng.normal()
    return out


def _table(**changes) -> Table:
    """River follows rain by four months. Ice cream and swimming both follow heat, not each other."""
    rng = np.random.default_rng(3)
    rain, heat = _wander(rng), _wander(rng)
    index = pd.period_range("1970-01", periods=MONTHS, freq="M")
    columns = {
        "rain": rain,
        "river": 0.8 * np.roll(rain, 4) + 2 * np.cos(2 * np.pi * (index.month - 6) / 12) + rng.normal(0, 0.5, MONTHS),
        "heat": heat,
        "ice_cream": heat + rng.normal(0, 0.7, MONTHS),
        "swimming": heat + rng.normal(0, 0.7, MONTHS),
        **changes,
    }
    frame = pd.DataFrame(columns, index=index.astype(str))
    return Table(frame, {c: Column(c.replace("_", " "), "mm", f"About {c}") for c in frame})


class Agents:
    """Answers whichever question is asked. Safe to share between agents, since it keeps no turn count."""

    def __init__(self, causes: tuple[str, ...] = (), predict=None, conclude=None, cost_usd: float = 0.0) -> None:
        self._causes, self._cost = causes, cost_usd
        self._predict = predict or call("no_test")
        self._conclude = conclude or call(
            "conclude", explanation="A guess.", would_disprove="The opposite.", interest="worth_knowing"
        )
        self.told: list[str] = []

    def __call__(self, messages, tools) -> ModelTurn:
        self.told.append(json.dumps(messages))
        asked = tools[0]["function"]
        if asked["name"] == "suspects":
            others = asked["parameters"]["properties"]
            # Only ice cream and swimming really have something else behind them.
            pair = json.loads(messages[1]["content"])["columns_in_it"]
            shared = {"ice_cream", "swimming"} == set(pair)
            causes = ("heat",) if shared else self._causes
            answer = call("suspects", **{
                c: {"reason": "Because.", **{m: f"{c} causes {m}" if c in causes else "neither" for m in pair}}
                for c in others
            })
            # The tool takes no "why", which the helper adds.
            answer = type(answer)(answer.id, answer.name, json.dumps({k: v for k, v in json.loads(answer.arguments).items() if k != "why"}))
        else:
            answer = self._conclude if asked["name"] == "conclude" else self._predict
        return ModelTurn(tool_calls=[answer], cost_usd=self._cost)


def _run(model=None, table: Table | None = None, budget: Budget | None = None):
    events = list(find_insights(table or _table(), budget or Budget(), model or Agents()))
    return events, {i.headline: i for i in events[-1].report.insights}


RIVER = "When rain is high, river tends to be higher 4 months later."


def test_the_scan_finds_what_is_there_in_the_right_order_and_nothing_else():
    tests, found = scan(_table().explored)
    assert tests == 20 * 13 + 5 * 12 + 5
    links = {(i.column, i.second, i.delay, i.ordered) for i, _ in found if i.kind == "link"}
    assert ("rain", "river", 4, True) in links
    assert {frozenset(x[:2]) for x in links} == {
        frozenset(p) for p in (("rain", "river"), ("heat", "ice_cream"), ("heat", "swimming"), ("ice_cream", "swimming"))
    }
    assert [(i.column, i.peak) for i, _ in found if i.kind == "season"] == [("river", 6)]


def test_a_real_pattern_holds_up_and_one_with_a_common_cause_is_explained_away():
    events, insights = _run()
    assert insights[RIVER].status == "held_up"
    assert insights[RIVER].explanation == "A guess." and insights[RIVER].interest == "worth_knowing"
    shared = next(i for h, i in insights.items() if "ice cream" in h and "swimming" in h)
    assert shared.status == "explained_away" and "heat" in shared.detail
    # Every agent is asked every question, and the numbering runs through all of them.
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    asked = {}
    for e in events:
        if e.kind == "step" and e.by == "agent":
            asked.setdefault(e.investigator, []).append(e.tool)
    assert asked[insights[RIVER].investigator] == ["suspects", "no_test", "conclude"]
    assert asked[shared.investigator] == ["suspects", "conclude"]


@pytest.mark.parametrize(("answers", "meaning"), [
    (("heat causes ice", "heat causes swims"), "common_cause"),
    (("ice causes heat", "heat causes swims"), "step_in_between"),
    (("ice causes heat", "swims causes heat"), "result"),
    (("ice causes heat", "neither"), "result"),
    (("heat causes ice", "neither"), "neither"),
    (("heat causes ice", "cannot_tell"), "cannot_tell"),
])
def test_code_works_out_what_a_column_is_from_which_way_cause_runs(answers, meaning):
    said = [_directions("heat", member).index(a) for member, a in zip(("ice", "swims"), answers, strict=True)]
    assert _suspicion(said) == meaning


def test_blaming_the_wrong_column_does_not_remove_a_real_pattern():
    _, insights = _run(Agents(causes=("ice_cream",)))
    assert insights["When rain is high, river tends to be higher 4 months later, even allowing for ice cream."].status == "held_up"


def test_a_pattern_that_stops_is_reported_as_failing():
    river = _table().frame["river"].to_numpy().copy()
    river[400:] = np.random.default_rng(9).normal(0, 2, 200)
    _, insights = _run(table=_table(river=river))
    assert insights[RIVER].status == "did_not_hold"


def test_a_cause_that_stops_moving_cannot_be_checked():
    rain = _table().frame["rain"].to_numpy().copy()
    rain[400:] *= 0.1
    _, insights = _run(table=_table(rain=rain))
    assert insights[RIVER].status == "could_not_check"
    assert "changed much less" in insights[RIVER].detail


def test_the_agents_only_ever_see_the_earlier_months():
    table = _table()
    later = table.frame.copy()
    later.iloc[400:] = np.random.default_rng(1).normal(0, 50, later.iloc[400:].shape)
    told = []
    for t in (table, Table(later, table.columns)):
        agents = Agents()
        _run(agents, t)
        told.append(sorted(agents.told))
    assert told[0] == told[1]


def test_what_an_agent_turns_up_is_tested_like_any_other_claim():
    # Hidden until heat is allowed for, so the scan cannot see it.
    rng = np.random.default_rng(8)
    table = _table()
    heat = table.frame["heat"].to_numpy()
    fan = _wander(rng)
    table = _table(rain=fan + 1.5 * heat, river=fan - 1.5 * heat * 0.45 + rng.normal(0, 1.2, MONTHS))
    predict = call("test_link", first="rain", second="river", months_later=0, allowing_for=["heat"])
    _, insights = _run(Agents(predict=predict), table)
    found = [i for h, i in insights.items() if "rain" in h and "river" in h and "allowing for heat" in h]
    assert [i.status for i in found] == ["held_up"]


@pytest.mark.parametrize("bad", [
    call("test_link", first="rain", second="rain", months_later=1),
    call("test_link", first="rain", second="nope", months_later=1),
    call("test_link", first="rain", second="heat", months_later=99),
    call("test_link", first="rain", second="heat", months_later=1, allowing_for="heat"),
    call("test_season", column="rain", highest_month=13),
    call("conclude", explanation="x", would_disprove="y", interest="obvious"),
])
def test_unusable_answers_are_refused_and_the_pattern_is_still_reported(bad):
    events, insights = _run(Agents(predict=bad))
    refused = [e for e in events if not e.ok]
    assert refused and all(e.by == "agent" for e in refused)
    assert insights[RIVER].status == "held_up"


def test_testing_the_pattern_itself_is_not_a_prediction():
    events, insights = _run(Agents(predict=call("test_link", first="river", second="rain", months_later=1)))
    mine = [e for e in events if e.investigator == insights[RIVER].investigator and e.tool == "test_link"]
    assert mine and all(not e.ok and "the pattern itself" in e.summary for e in mine)


def test_invented_numbers_are_withheld():
    conclude = call("conclude", explanation="It explains 87% of floods.", would_disprove="No link.", interest="obvious")
    _, insights = _run(Agents(conclude=conclude))
    assert insights[RIVER].explanation is None and insights[RIVER].would_disprove == "No link."


def test_without_a_model_or_money_the_patterns_are_still_reported():
    def broken(messages, tools) -> ModelTurn:
        raise ModelUnavailable

    _, insights = _run(broken)
    assert insights[RIVER].status == "held_up" and insights[RIVER].explanation is None

    # Each agent has an equal share, and stops once it is spent.
    events, insights = _run(Agents(cost_usd=0.05), budget=Budget(max_cost_usd=0.01))
    assert insights[RIVER].status == "held_up" and insights[RIVER].explanation is None
    agents = {e.investigator for e in events if e.by == "agent"}
    assert events[-1].cost_usd == pytest.approx(0.05 * len(agents))


def test_a_fault_in_one_agent_is_not_swallowed():
    def faulty(messages, tools) -> ModelTurn:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        _run(faulty)


def test_two_smooth_trends_are_not_called_a_link():
    frame = pd.DataFrame(
        {"a": np.arange(300) + np.random.default_rng(1).normal(0, 1, 300), "b": np.arange(300) * 2.0 + 1},
        index=pd.period_range("2000-01", periods=300, freq="M").astype(str),
    )
    assert link(frame, "a", "b", 0).outcome == "cannot_tell"


def test_noise_rarely_looks_like_a_pattern():
    # Neighbouring months alike, which fools a plain correlation test about half the time.
    fooled = np.zeros(3)
    index = pd.period_range("2000-01", periods=MONTHS, freq="M").astype(str)
    for seed in range(100):
        rng = np.random.default_rng([5, seed])
        frame = pd.DataFrame({"a": _wander(rng, 0.9), "b": _wander(rng, 0.9)}, index=index).head(264)
        fooled += [link(frame, "a", "b", 3).p < 0.05, season(frame, "a", 5).p < 0.05, trend(frame, "a").p < 0.05]
    assert (fooled <= 14).all(), fooled


def test_order_is_claimed_only_when_one_column_leads():
    wrong = right = 0
    index = pd.period_range("2000-01", periods=MONTHS, freq="M").astype(str)
    for seed in range(60):
        rng = np.random.default_rng([6, seed])
        x = _wander(rng)
        frame = pd.DataFrame({
            "x": x, "same": x + _wander(rng), "later": np.roll(x, 3) + _wander(rng),
        }, index=index).iloc[3:]
        wrong += order(frame, "x", "same").p < 0.05
        right += order(frame, "x", "later").outcome == "yes" and order(frame, "later", "x").size < 0
    assert wrong <= 9 and right >= 57, (wrong, right)
