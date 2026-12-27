"""Ideas are tested by code, counted, and only believed if they hold on months the agent never saw."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyst import Budget, Column, Table, find_insights
from analyst.investigator import ModelTurn, ModelUnavailable
from analyst.patterns import link, season, trend
from tests.analyst.scripted import Scripted, call

MONTHS = 600


def _wander(rng: np.random.Generator, stays: float = 0.7) -> np.ndarray:
    out = np.zeros(MONTHS)
    for i in range(1, MONTHS):
        out[i] = stays * out[i - 1] + rng.normal()
    return out


def _table(**changes) -> Table:
    rng = np.random.default_rng(3)
    rain = _wander(rng)
    index = pd.period_range("1970-01", periods=MONTHS, freq="M")
    columns = {
        "rain": rain,
        # Follows rain by four months, is highest in June, and rises by 1.2 every ten years.
        "river": 0.8 * np.roll(rain, 4) + np.where(index.month == 6, 3, 0) + 0.01 * np.arange(MONTHS)
        + rng.normal(0, 1, MONTHS),
        "noise": _wander(rng),
        "steady": np.arange(MONTHS) + rng.normal(0, 1, MONTHS),
        **changes,
    }
    frame = pd.DataFrame(columns, index=index.astype(str))
    return Table(frame, {c: Column(c, "mm", f"About {c}") for c in frame})


def _link(first="rain", second="river", months_later=4, **extra):
    return call("test_link", first=first, second=second, months_later=months_later, **extra)


def _finish(*ideas: str, meaning: str = "Rain takes time to arrive."):
    return [call("finish", best=[{"idea": i, "meaning": meaning} for i in ideas])]


def _run(rounds, table: Table | None = None, budget: Budget | None = None):
    events = list(find_insights(table or _table(), budget or Budget(), Scripted(rounds)))
    return events, events[-1].report


def test_real_patterns_hold_up_and_every_idea_is_counted():
    events, report = _run([
        [_link(), call("test_season", column="river", highest_month=6), call("test_trend", column="river")],
        [_link(second="noise")],
        _finish("i1", "i2", "i3"),
    ])
    assert {i.status for i in report.insights} == {"held_up"}
    assert report.ideas_tried == 4
    assert (report.explored, report.held_back) == ("1970 to 2003", "2003 to 2019")
    assert report.insights[0].headline == "When rain is high, river tends to be higher 4 months later."
    assert [e.result["outcome"] for e in events if e.kind == "step"] == ["yes", "yes", "yes", "no"]


def test_a_pattern_that_stops_is_reported_as_failing():
    table = _table()
    broken = table.frame["river"].to_numpy().copy()
    broken[400:] = np.random.default_rng(9).normal(0, 2, 200)
    _, report = _run([[_link()], _finish("i1")], _table(river=broken))
    assert [i.status for i in report.insights] == ["did_not_hold"]


def test_a_cause_that_stops_moving_cannot_be_checked():
    rain = _table().frame["rain"].to_numpy().copy()
    rain[400:] *= 0.1
    _, report = _run([[_link()], _finish("i1")], _table(rain=rain))
    assert report.insights[0].status == "could_not_check"
    assert "changed much less" in report.insights[0].detail


def test_two_smooth_trends_are_not_called_a_link():
    events, _ = _run([[_link(first="steady", months_later=0)], _finish()])
    assert events[1].result["outcome"] == "cannot_tell"


def test_the_agent_only_ever_sees_the_earlier_months():
    table = _table()
    later = table.frame.copy()
    later.iloc[400:] = 0.0
    rounds = [[_link(), call("test_trend", column="river")], _finish()]
    seen = [_run(rounds, t)[0] for t in (table, Table(later, table.columns))]
    assert [e.result for e in seen[0]] == [e.result for e in seen[1]]


@pytest.mark.parametrize("bad", [
    _link(second="rain"), _link(second="nope"), _link(months_later=99), _link(months_later=True),
    _link(allowing_for=["rain"]), _link(allowing_for="noise"),
    call("test_season", column="rain", highest_month=13), call("nothing"),
    call("finish", best=[{"idea": "i9", "meaning": "x"}]), call("finish", best="i1"),
])
def test_bad_ideas_are_refused_and_not_counted(bad):
    events, report = _run([[bad], _finish()])
    assert not events[1].ok
    assert report.ideas_tried == 0 and report.insights == []


def test_repeats_and_failed_ideas_cannot_be_put_forward():
    events, report = _run([[_link(second="noise"), _link(second="noise")], _finish("i1"), _finish()])
    assert [e.ok for e in events if e.kind == "step"] == [True, False, False]
    assert report.ideas_tried == 1 and report.insights == []


def test_invented_numbers_are_withheld():
    _, report = _run([[_link()], _finish("i1", meaning="It explains 87% of floods.")])
    assert report.insights[0].meaning is None


def test_running_out_still_puts_the_best_forward():
    _, report = _run([[_link()], [_link(second="noise")]], budget=Budget(max_rounds=2))
    assert [i.idea for i in report.insights] == ["i1"]

    def broken(messages, tools) -> ModelTurn:
        raise ModelUnavailable

    assert list(find_insights(_table(), Budget(), broken))[-1].kind == "failed"


def test_noise_rarely_looks_like_a_pattern():
    # Neighbouring months alike, which fools a plain correlation test about half the time.
    fooled = np.zeros(3)
    index = pd.period_range("2000-01", periods=MONTHS, freq="M").astype(str)
    for seed in range(100):
        rng = np.random.default_rng([5, seed])
        frame = pd.DataFrame({"a": _wander(rng, 0.9), "b": _wander(rng, 0.9)}, index=index).head(264)
        fooled += [link(frame, "a", "b", 3).p < 0.05, season(frame, "a", 5).p < 0.05, trend(frame, "a").p < 0.05]
    assert (fooled <= 14).all(), fooled
