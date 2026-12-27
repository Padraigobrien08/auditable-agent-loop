"""The freer agent, driven by a script instead of a model."""

from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
import pandas as pd
import pytest

from analyst import Budget, Column, Table, explore
from analyst.explore import MOST_TRIES, _Explorer
from analyst.investigator import ModelUnavailable
from tests.analyst.scripted import call
from tests.analyst.test_explain import Agent


@lru_cache
def _shop() -> Table:
    """Sales by the hour follow heat, and drop on wet, windy days, which no single column shows."""
    rng = np.random.default_rng(5)
    index = pd.period_range("2020-01-01", periods=300 * 24, freq="h")
    day = np.arange(len(index)) // 24
    heat = np.repeat(rng.normal(size=300), 24) + 0.2 * rng.normal(size=len(index))
    wind = np.repeat(rng.uniform(0, 50, 300), 24)
    wet = np.repeat(rng.random(300) < 0.4, 24).astype(float)
    late = np.asarray(index.hour >= 22) | np.asarray(index.hour <= 4)
    sales = 50 + 5 * heat - 30 * ((wind > 35) & (wet == 1)) + 6 * late + np.repeat(rng.normal(size=300), 24) + 4 * rng.normal(size=len(index))
    sales[day == 40] -= 60
    frame = pd.DataFrame({"sales": sales, "heat": heat, "wind": wind, "wet": wet}, index=index.astype(str).str.slice(0, 13))
    frame.iloc[2000:2010] = np.nan  # Hours with nothing recorded, as in the bike data.
    return Table(frame, {
        "sales": Column("sales", "units", "Hourly sales"), "heat": Column("heat", "°C", "Heat"),
        "wind": Column("wind", "km/h", "Wind"), "wet": Column("rain", "", "Rain", "in rain", "when dry"),
    }, "hour")


def _column(name: str, *conditions, match: str = "all", why: str = "People stay in."):
    return call("make_column", why=why, name=name, match=match, conditions=[{"on": o, "from": a, "to": b} for o, a, b in conditions])


STORM = _column("stormy", ("wind", 35, 60), ("wet", 1, 1))
LOOK = call("look_at", why="Why so low?", when="2020-02-10")
STOP = call("stop", why="No more ideas.")


def _run(plays, table: Table | None = None, **settings):
    agent = Agent(plays, results=(), **settings)
    events = list(explore(table or _shop(), "sales", Budget(), agent))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    return events, events[-1].explanation, agent


def test_the_agent_can_look_make_a_column_and_stop():
    events, answer, agent = _run([LOOK, STORM, STOP])
    look, made = (next(e for e in events if e.tool == name) for name in ("look_at", "make_column"))
    assert look.summary.startswith("Monday 10 February 2020: ") and "less than expected" in look.summary
    assert len(look.result["rows"]) == 24 and look.result["rows"][8].startswith("8 am: ")
    # The model sees those hours too, in the message after.
    assert "looked_at" in agent.told[2]
    assert made.result["kept"] and made.result["change"] == "a new column, “stormy”: wind from 35 to 60 km/h and in rain"
    assert "lower than expected" in made.summary and made.summary.endswith("That was try 1 of 12.")
    claim = next(c for c in answer.claims if "stormy" in c.headline)
    assert (claim.status, claim.headline) == ("held_up", "When it is “stormy”, sales tends to be lower.")
    assert "The agent made this column: wind from 35 to 60 km/h and in rain." in claim.detail
    assert claim.meaning == "People stay in."  # Said before the result was known.
    assert (answer.experiments, answer.kept, len(answer.odd_periods)) == (1, 1, 6)
    assert answer.odd_periods[0].when == "Monday 10 February 2020"


def test_times_can_wrap_and_made_columns_can_be_built_on():
    events, answer, _ = _run([
        _column("late", ("hour", 22, 4)), _column("late_and_dry", ("late", 1, 1), ("wet", 0, 0)), STOP,
    ])
    made = [e for e in events if e.tool == "make_column"]
    assert [e.result["change"].split(": ")[1] for e in made] == ["10 pm to 4 am", "when it is “late” and when dry"]
    # The hour is already in the regression, so a column that says only that adds nothing.
    assert not made[0].result["kept"] and "you can still use it" in made[0].summary


@pytest.mark.parametrize(("bad", "complaint"), [
    (call("look_at", why="x", when="2020-09-30"), "1 January 2020 to"),
    (call("look_at", why="x", when="last week"), "must look like 2011-02-28"),
    (_column("sales", ("wind", 0, 9)), "a new, short name"),
    (_column("Storm 9", ("wind", 0, 9)), "a new, short name"),
    (_column("odd", ("sales", 0, 9)), "on must be one of"),
    (_column("odd", ("hour", 7, 30)), "from 0 to 23"),
    (_column("odd", ("wind", 9, 1)), "from must not be above to"),
    (_column("odd", ("wind", 900, 901)), "yes on only 0 days"),
    (_column("odd", ("month", 2, 2), ("day_of_month", 10, 10)), "yes on only 1 days"),
    (_column("raining", ("wet", 1, 1)), "the same as wet"),
    (_column("odd"), "one to four conditions"),
    (STOP, "Nothing has been tried yet"),
])
def test_what_cannot_be_done_is_refused_and_does_not_count(bad, complaint):
    events, answer, _ = _run([bad, STORM, STOP])
    refused = next(e for e in events if not e.ok)
    assert complaint in refused.summary
    assert answer.experiments == 1


def test_a_result_of_the_target_cannot_be_used_in_a_new_column():
    agent = Agent([_column("busy", ("heat", 0, 9)), STORM, STOP], results=("heat",))
    events = list(explore(_shop(), "sales", Budget(), agent))
    assert "on must be one of" in next(e for e in events if not e.ok).summary


def test_every_idea_raises_the_bar_and_all_of_them_share_five_percent():
    explorer = _Explorer(_shop(), "sales", 1.0, Agent())
    bars = []
    for _ in range(MOST_TRIES):
        bars.append(explorer._bar())
        explorer._experiments += 1
    assert bars == sorted(bars, reverse=True) and bars[0] == pytest.approx(3 * bars[2])
    assert sum(bars) == pytest.approx(0.025)  # The other half is for the searches.


def test_the_tries_run_out_and_a_search_does_not_use_them():
    ideas = [_column(f"idea_{chr(97 + n)}", ("wind", n, n + 4)) for n in range(MOST_TRIES)]
    _, answer, _ = _run([call("search", why="A quick look."), *ideas, STOP])
    assert answer.experiments > MOST_TRIES + 40
    explorer = _Explorer(_shop(), "sales", 1.0, Agent())
    explorer._experiments = MOST_TRIES
    assert [t["function"]["name"] for t in explorer._tools()] == ["look_at", "search", "stop"]


def test_it_never_sees_the_later_days():
    _, _, agent = _run([LOOK, STORM, STOP])
    told = "".join(agent.told)
    assert "2020-02-10" in told and "August 2020" not in told and "September 2020" not in told


def test_a_later_period_changes_no_result():
    table = _shop()
    frame = table.frame.copy()
    frame.iloc[len(table.explored):, 0] *= 50
    first, second = (_run([STORM, STOP], table=t)[0] for t in (table, Table(frame, table.columns, "hour")))
    assert [e.summary for e in first if e.kind != "explanation"] == [e.summary for e in second if e.kind != "explanation"]


def test_it_works_by_the_month_and_without_a_model():
    from tests.analyst.test_explain import _table

    events, answer, _ = _run([call("look_at", why="x", when="1975"), _column("warm_winter", ("month", 11, 4), ("heat", 0.5, 9)), STOP], table=_table())
    assert len(next(e for e in events if e.tool == "look_at").result["rows"]) == 12
    assert next(e for e in events if e.tool == "make_column").result["change"].endswith("November to April and heat from 0.5 to 9 units")

    def down(messages, tools):
        raise ModelUnavailable("down")

    *_, last = explore(_table(), "sales", Budget(), down)
    assert (last.explanation.experiments, last.explanation.explanation) == (0, None)
    assert json.loads(last.model_dump_json())["explanation"]["odd_periods"] == []
