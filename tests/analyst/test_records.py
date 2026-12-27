"""Looking a day up: what it says, what it refuses, and what an agent may not claim from it."""

from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
import pytest

from analyst import Budget, Reading, Records, Table, explore, explore_as_team
from tests.analyst.scripted import call
from tests.analyst.test_explain import Agent, _bare
from tests.analyst.test_explore import STOP, STORM, _shop
from tests.analyst.test_team import ENOUGH, WEATHER, Team, _jobs

FLOOD = "Flood: Storm Zelda closed Main Street."
FIRST, LAST = "2020-01-01", "2020-07-18"  # The earlier part of the shop's 300 days.


def _records() -> Records:
    days = pd.date_range("2020-01-01", periods=300).strftime("%Y-%m-%d")
    frame = pd.DataFrame({"rain": [n % 10 for n in range(300)], "reports": None}, index=days)
    frame.loc["2020-02-10", ["rain", "reports"]] = [85, FLOOD]  # The day the shop sold far less.
    frame.loc["2020-10-01", "rain"] = 400  # In the held-back part.
    return Records("The weather office", frame, {"rain": Reading("{} mm of rain", "more")})


def _table() -> Table:
    return replace(_shop(), records=_records())


def _look_up(when: str):
    return call("look_up", why="Was there a storm?", when=when)


def test_a_record_says_what_stands_out_and_what_does_not():
    strange, plain = (_records().on(day, FIRST, LAST) for day in ("2020-02-10", "2020-02-14"))
    assert strange.unusual and strange.lines == (
        f"Official report. {FLOOD}", "85 mm of rain, more than on any other day in this period.",
    )
    assert not plain.unusual and plain.lines == ("Nothing stands out. 4 mm of rain.",)


def test_a_reading_that_ties_with_many_days_is_not_unusual():
    # 9 mm is the most on an ordinary day, but one day in ten has it.
    assert not _records().on("2020-01-10", FIRST, LAST).unusual


def test_there_is_no_record_of_a_later_or_missing_day():
    records = _records()
    assert records.on("2020-10-01", FIRST, LAST) is None
    assert records.on("1999-01-01", FIRST, LAST) is None
    empty = Records("X", pd.DataFrame({"rain": [None], "reports": [None]}, index=["2020-01-01"]), records.readings)
    assert empty.on("2020-01-01", FIRST, LAST) is None


def test_an_agent_can_look_a_day_up_and_is_told_what_it_says():
    agent = Agent([_look_up("2020-02-10"), STORM, STOP], results=())
    events = list(explore(_table(), "sales", Budget(), agent))
    step = next(e for e in events if e.tool == "look_up")
    assert step.ok and step.summary.startswith("Monday 10 February 2020: Official report. Flood")
    assert step.result["unusual"] and step.result["source"] == "The weather office"
    assert "more than on any other day" in agent.told[2]


@pytest.mark.parametrize("when", ["2020-10-01", "1999-01-01", "last week"])
def test_a_day_it_may_not_see_is_refused_and_the_run_goes_on(when):
    events = list(explore(_table(), "sales", Budget(), Agent([_look_up(when), STORM, STOP], results=())))
    assert not next(e for e in events if e.tool == "look_up").ok
    assert "400" not in json.dumps([e.model_dump(mode="json") for e in events])
    assert events[-1].kind == "explanation"


def test_without_records_there_is_nothing_to_look_up():
    agent = Agent([_look_up("2020-02-10"), STORM, STOP], results=())
    events = list(explore(_shop(), "sales", Budget(), agent))
    assert not next(e for e in events if e.tool == "look_up").ok
    assert not any("look up what" in told for told in agent.told)
    assert all(p.record is None for p in events[-1].explanation.odd_periods)


def _claims(event: str, sure: str = "recorded", table: Table | None = None):
    """Every strange day is given the same event."""
    script = Agent([STORM, STOP], results=())

    def model(messages, tools):
        turn = script(messages, tools)
        if tools[0]["function"]["name"] != "name_events":
            return turn
        names = tools[0]["function"]["parameters"]["properties"]
        return replace(turn, tool_calls=[_bare(call("name_events", **{n: {"event": event, "sure": sure} for n in names}))])

    return list(explore(table or _table(), "sales", Budget(), model))[-1].explanation.odd_periods


def test_only_what_the_record_backs_is_called_recorded():
    periods = _claims("People stayed in because of Storm Zelda.")
    flood = next(p for p in periods if p.when == "Monday 10 February 2020")
    assert (flood.sure, flood.source) == ("recorded", "The weather office") and FLOOD in flood.record
    # Nothing stands out on the other days, so there the same claim has nothing behind it.
    others = [(p.sure, p.event) for p in periods if p is not flood]
    assert others and set(others) == {("no_idea", None)}


def test_an_ordinary_day_cannot_be_the_reason_even_with_no_name_in_the_claim():
    periods = _claims("Heavy rain kept people at home.")
    assert {p.when for p in periods if p.sure == "recorded"} == {"Monday 10 February 2020"}


def test_a_name_the_record_does_not_have_makes_it_a_guess():
    periods = _claims("The city shut down for Hurricane Boris.")
    assert {p.when for p in periods if p.sure == "guess"} == {"Monday 10 February 2020"}
    assert "recorded" not in {p.sure for p in periods}


def test_recorded_is_not_an_answer_where_there_are_no_records():
    assert {p.sure for p in _claims("Rain.", table=_shop())} == {"no_idea"}


def test_an_investigator_can_look_a_day_up_and_the_lead_knows_it():
    team = Team([_jobs(WEATHER), ENOUGH], {WEATHER: [_look_up("2020-02-10"), STOP]})
    events = list(explore_as_team(_table(), "sales", Budget(), team, 60.0))
    assert [e.ok for e in events if e.tool == "look_up"] == [True]
    assert [e.ok for e in events if e.tool == "stop"] == [True]  # Looking a day up counts as looking.
    assert any("They can look up what The weather office recorded" in told for told in team.told)
