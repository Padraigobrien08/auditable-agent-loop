"""The team, driven by scripts instead of models. Most of these break something on purpose."""

from __future__ import annotations

import json
import random
import threading
import time
from functools import lru_cache

import numpy as np
import pandas as pd
import pytest

from analyst import Budget, Table, explore_as_team
from analyst.explore import _SHARE
from analyst.investigator import ModelTurn, ModelUnavailable
from analyst.regression import Regression, Spec
from analyst.team import MOST_INVESTIGATORS, MOST_ROUNDS, _Investigator
from tests.analyst.scripted import call
from tests.analyst.test_explain import Agent
from tests.analyst.test_explore import STOP, STORM, _column, _shop


@lru_cache
def _table() -> Table:
    """The shop, which now also sells more at weekends. No column says when those are."""
    shop = _shop()
    days = np.arange(len(shop.frame)) // 24
    weekend = np.isin((days + 2) % 7, (5, 6))  # 1 January 2020 was a Wednesday.
    return Table(shop.frame.assign(sales=shop.frame["sales"] + 9 * weekend), shop.columns, "hour")


WEEKEND = _column("weekend", ("weekday", 6, 7), why="People have time to shop.")
WEATHER, TIMES, REST = "What does bad weather do?", "Who comes, and when?", "What is left?"
ENOUGH = call("enough", why="Nothing new to ask.")


def _jobs(*questions: str):
    about = {WEATHER: ["wind", "wet"], TIMES: ["hour", "weekday"], REST: ["heat"]}
    return call("assign", why="Different things.", jobs=[{"question": q, "about": about.get(q, ["month"])} for q in questions])


class Team:
    """Plays a script for the lead and one for each question. A play can be a call, an error, or something to run."""

    def __init__(self, lead, scripts=None, cost_usd: float = 0.0, before_each=lambda: None) -> None:
        self._lead = Agent(lead, results=(), cost_usd=cost_usd)
        self._scripts = {q: iter(plays) for q, plays in (scripts or {}).items()}
        self._cost, self._before = cost_usd, before_each
        self.told: list[str] = []
        self.calls = 0

    def __call__(self, messages, tools) -> ModelTurn:
        self.calls += 1
        self.told.append(json.dumps(messages))
        if "one of several investigators" not in messages[0]["content"]:
            return self._lead(messages, tools)
        self._before()
        question = next(json.loads(m["content"])["your_question"] for m in messages if "your_question" in str(m["content"]))
        if tools[0]["function"]["name"] == "report":
            play = call("report", answer=f"About: {question}", unexplained="The rest.")
        else:
            play = next(self._scripts[question], STOP)
        if isinstance(play, Exception):
            raise play
        return ModelTurn(tool_calls=[play() if callable(play) else play], cost_usd=self._cost)


def _run(team, limit: float = 1.0, seconds: float = 60.0, table: Table | None = None):
    events = list(explore_as_team(table or _table(), "sales", Budget(max_cost_usd=limit), team, seconds))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert events[-1].kind == "explanation"
    return events, events[-1].explanation


def _held(answer) -> set[str]:
    return {c.headline for c in answer.claims if c.status == "held_up" and "“" in c.headline}


def _added(events) -> int:
    """What the team kept, besides what code's search had already found."""
    return sum(len(e.result["changes"]) for e in events if e.tool == "combine")


STORMY, WEEKENDS = "When it is “stormy”, sales tends to be lower.", "When it is “weekend”, sales tends to be higher."


def test_different_agents_find_different_things_and_code_puts_them_together():
    team = Team([_jobs(WEATHER, TIMES), ENOUGH], {WEATHER: [STORM], TIMES: [WEEKEND]})
    events, answer = _run(team)
    assert _held(answer) == {STORMY, WEEKENDS}
    assert next(c for c in answer.claims if c.headline == WEEKENDS).meaning == "People have time to shop."
    assert {e.investigator for e in events} == {"lead", "a1", "a2"}
    assert next(e for e in events if e.tool == "combine").summary.endswith("2 of 2 still help.")
    assert answer.gaps == [] and _added(events) == 2
    # The lead hears back from both before it decides on more.
    assert any(f"About: {WEATHER}" in told and f"About: {TIMES}" in told for told in team.told)


def test_the_order_in_which_agents_finish_changes_nothing():
    answers = set()
    for seed in range(4):
        rng = random.Random(seed)
        scripts = {WEATHER: [STORM], TIMES: [WEEKEND], REST: [_column("windy_day", ("wind", 35, 60))]}
        _, answer = _run(Team([_jobs(WEATHER, TIMES, REST), ENOUGH], scripts, before_each=lambda r=rng: time.sleep(r.random() / 20)))
        answers.add(answer.model_dump_json())
    assert len(answers) == 1


def test_the_same_thing_found_twice_counts_once():
    again = _column("bad_weather", ("wind", 35, 60), ("wet", 1, 1))
    events, _ = _run(Team([_jobs(WEATHER, TIMES), ENOUGH], {WEATHER: [STORM], TIMES: [again]}))
    combined = next(e for e in events if e.tool == "combine").result
    assert len(combined["changes"]) == 1 and combined["dropped"][0].endswith("found twice")


def test_two_agents_can_give_different_columns_the_same_name():
    scripts = {WEATHER: [_column("special", ("wind", 35, 60), ("wet", 1, 1))], TIMES: [_column("special", ("weekday", 6, 7))]}
    events, answer = _run(Team([_jobs(WEATHER, TIMES), ENOUGH], scripts))
    assert len(_held(answer)) == 2 and _added(events) == 2
    details = [c.detail for c in answer.claims if "special" in c.headline]
    assert sum("Saturday to Sunday" in d for d in details) == sum("km/h and in rain" in d for d in details) == 1
    # Neither saw the other's numbers: each effect has its own sign.
    assert {("higher" in c.headline, "Saturday" in c.detail) for c in answer.claims if "special" in c.headline} == {(True, True), (False, False)}


def test_what_one_agent_works_out_never_reaches_another():
    table = _table()
    shared = Regression(table.frame, "sales", len(table.explored), "hour")
    plain, made = Spec(("heat",)), Spec(("heat", "special"))
    windy, weekend = (table.frame.assign(special=v) for v in (
        (table.frame["wind"] > 35).astype(float), np.isin(pd.PeriodIndex(table.frame.index, freq="h").dayofweek, (5, 6)).astype(float),
    ))
    shared.on(windy).compare(plain, made)
    assert shared.on(weekend).compare(plain, made) == Regression(weekend, "sales", len(table.explored), "hour").compare(plain, made)


def test_a_crash_loses_only_what_was_not_yet_proven():
    events, answer = _run(Team([_jobs(WEATHER, TIMES), ENOUGH], {WEATHER: [STORM, ZeroDivisionError("boom")], TIMES: [WEEKEND]}))
    assert _held(answer) == {STORMY, WEEKENDS}
    assert answer.gaps == [f"One investigator broke off. It was asked: {WEATHER}"]
    failed = next(e for e in events if e.investigator == "a1" and not e.ok)
    assert failed.result == {"gone": True, "error": "ZeroDivisionError"} and "boom" not in failed.model_dump_json()


def test_one_that_hangs_is_left_behind_and_its_money_counted():
    release = threading.Event()

    def hang():
        release.wait(30)
        return STOP

    started = time.monotonic()
    try:
        events, answer = _run(Team([_jobs(WEATHER, TIMES), ENOUGH], {WEATHER: [STORM, hang], TIMES: [WEEKEND]}, cost_usd=0.001), seconds=6)
    finally:
        release.set()
    assert time.monotonic() - started < 25
    # A quarter of what the lead does not keep: half for this round, shared by two.
    assert events[-1].cost_usd > 0.19
    assert _held(answer) == {STORMY, WEEKENDS}
    assert answer.gaps == [f"One investigator ran out of time. It was asked: {WEATHER}"]


@pytest.mark.parametrize("trouble", [ModelUnavailable("down"), RuntimeError("odd")])
def test_if_every_investigator_fails_there_is_still_an_answer(trouble):
    events, answer = _run(Team([_jobs(WEATHER, TIMES), ENOUGH], {WEATHER: [trouble], TIMES: [trouble]}))
    assert len(answer.gaps) == 2 and _added(events) == 0
    assert answer.claims and answer.explanation == "A guess."


def test_nonsense_from_an_investigator_costs_only_its_own_work():
    nonsense = [call("make_column", name="???", match="all", conditions="lots"), call("fly"), call("look_at", when=None)]
    _, answer = _run(Team([_jobs(WEATHER, TIMES), ENOUGH], {WEATHER: nonsense, TIMES: [WEEKEND]}))
    assert _held(answer) == {WEEKENDS}


@pytest.mark.parametrize(("bad", "complaint"), [
    (call("assign", jobs=[]), "one to 3 jobs"),
    (call("assign", jobs="all of it"), "one to 3 jobs"),
    (_jobs(WEATHER, WEATHER), "Make them different"),
    (call("assign", jobs=[{"question": "Why?", "about": ["sales"]}]), "about must list"),
    (call("assign", jobs=[{"question": "Why 93 more?", "about": ["wet"]}]), "no number"),
])
def test_bad_jobs_are_refused(bad, complaint):
    events, answer = _run(Team([bad, _jobs(TIMES), ENOUGH], {TIMES: [WEEKEND]}))
    assert complaint in next(e for e in events if not e.ok).summary
    assert _held(answer) == {WEEKENDS}


def test_code_hands_out_jobs_when_the_lead_cannot():
    events, answer = _run(Agent([call("assign", jobs=[])] * 3 + [STOP] * 30, results=()))
    assert next(e for e in events if e.tool == "assign" and e.by == "code").result["jobs"]
    assert answer.claims


def test_without_a_model_the_search_still_answers():
    def down(messages, tools):
        raise ModelUnavailable("down")

    events, answer = _run(down)
    assert answer.claims and answer.explanation is None
    assert {e.investigator for e in events} == {"lead"}


def test_a_second_round_builds_on_the_first_and_cannot_repeat_it():
    lead = [_jobs(WEATHER), _jobs(WEATHER), _jobs(TIMES)]
    events, answer = _run(Team(lead, {WEATHER: [STORM], TIMES: [_column("dry_weekend", ("weekday", 6, 7), ("stormy", 0, 0))]}))
    assert "has been asked" in next(e for e in events if not e.ok).summary
    made = next(e for e in events if e.investigator == "a2" and e.tool == "make_column")
    assert "Saturday to Sunday and not (wind from 35 to 60 km/h and in rain)" in made.result["change"]
    assert _added(events) == 2 and len([e for e in events if e.tool == "combine"]) == MOST_ROUNDS


def test_the_money_is_shared_and_the_limit_holds():
    looks = [call("look_at", why="x", when=f"2020-02-{d:02d}") for d in range(1, 13)]
    scripts = {q: list(looks) for q in (WEATHER, TIMES, REST)}
    team = Team([_jobs(WEATHER, TIMES, REST), _jobs("And in May?")], {**scripts, "And in May?": looks}, cost_usd=0.01)
    events, _ = _run(team, limit=0.30)
    # Each can go over by the one call it was making.
    assert events[-1].cost_usd == pytest.approx(0.01 * team.calls) and events[-1].cost_usd <= 0.30 + 0.01
    costs = [e.cost_usd for e in events]
    assert costs == sorted(costs)
    assert sum(e.tool == "report" for e in events) == 4  # Enough is kept back for every report.


@pytest.mark.parametrize("limit", [0.10, 0.13, 0.17, 0.21])
def test_every_investigator_can_still_pay_for_its_report(limit):
    looks = [call("look_at", why="x", when=f"2020-02-{d:02d}") for d in range(1, 13)]
    team = Team([_jobs(WEATHER, TIMES), ENOUGH], {WEATHER: looks, TIMES: list(looks)}, cost_usd=0.003)

    def dearer(messages, tools):
        turn = team(messages, tools)
        # A turn costs more the longer the conversation, as with a real model.
        return ModelTurn(tool_calls=turn.tool_calls, cost_usd=0.002 + 0.0002 * len(messages))

    events, answer = _run(dearer, limit=limit)
    assert answer.gaps == [] and sum(e.tool == "report" and e.ok for e in events) == 2
    assert events[-1].cost_usd <= limit


def test_a_visitor_who_leaves_stops_the_team():
    going = threading.Event()

    def slow():
        going.set()
        time.sleep(0.1)
        return call("look_at", why="x", when="2020-02-10")

    team = Team([_jobs(WEATHER, TIMES)], {WEATHER: [slow] * 500, TIMES: [slow] * 500})
    events = explore_as_team(_table(), "sales", Budget(), team, 60)
    next(e for e in events if e.tool == "look_at")
    events.close()
    calls = team.calls
    deadline = time.monotonic() + 10
    while any(t.name in ("a1", "a2") for t in threading.enumerate()) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert going.is_set() and not any(t.name in ("a1", "a2") for t in threading.enumerate())
    assert team.calls <= calls + 2  # Each may finish the turn it was on, and starts no other.


def test_the_whole_team_shares_one_chance_of_being_fooled():
    assert _Investigator.share * MOST_INVESTIGATORS * MOST_ROUNDS == pytest.approx(_SHARE)


def test_no_agent_sees_the_later_days():
    team = Team([_jobs(WEATHER, TIMES), ENOUGH], {
        WEATHER: [call("worst_misses", why="x", conditions=[{"on": "wet", "from": 1, "to": 1}]), STORM],
        TIMES: [call("look_at", why="x", when="2020-09-30"), WEEKEND],
    })
    events, _ = _run(team)
    worst = next(e for e in events if e.tool == "worst_misses")
    assert worst.ok and worst.summary.startswith("In rain, the worst is ") and len(worst.result["rows"]) == 5
    told = "".join(team.told)
    assert worst.result["rows"][4] in told
    assert "August 2020" not in told and "September 2020" not in told


def test_an_investigator_may_look_and_say_there_is_nothing_there():
    look = call("look_at", why="x", when="2020-02-10")
    events, answer = _run(Team([_jobs(WEATHER), ENOUGH], {WEATHER: [STOP, look, STOP]}))
    stops = [e.ok for e in events if e.tool == "stop"]
    assert stops == [False, True]  # Not before it has looked at anything.
    assert answer.gaps == []


def test_a_refused_step_still_records_what_was_asked():
    events, _ = _run(Team([_jobs(WEATHER), ENOUGH], {WEATHER: [call("look_at", why="x", when="last week"), STORM]}))
    assert next(e for e in events if not e.ok).arguments["when"] == "last week"


def test_the_lead_is_told_what_counts_before_it_sums_up():
    team = Team([_jobs(TIMES), ENOUGH], {TIMES: [WEEKEND]})
    _run(team)
    told = json.loads(json.loads(team.told[-1])[-1]["content"])["before_you_sum_up"]
    assert "“weekend”" in told["clearly_helps"] and not set(told["clearly_helps"]) & set(told["no_clear_sign_it_matters"])


def test_a_job_that_code_has_already_done_is_refused():
    settled = call("assign", why="x", jobs=[{"question": "Does heat matter more at noon?", "about": ["hour", "heat"]}])
    events, _ = _run(Team([settled, _jobs(TIMES), ENOUGH], {TIMES: [WEEKEND]}))
    first, second = [e for e in events if e.tool == "assign"]
    assert not first.ok and "already tested" in first.summary
    assert second.ok  # The hour and the weekday together are not settled.


def test_two_ranges_that_cannot_both_hold_are_explained():
    both = call("worst_misses", why="x", conditions=[{"on": "hour", "from": 7, "to": 9}, {"on": "hour", "from": 16, "to": 18}])
    events, _ = _run(Team([_jobs(WEATHER), ENOUGH], {WEATHER: [both, STORM]}))
    assert "one range at a time" in next(e for e in events if e.tool == "worst_misses").summary


def test_an_investigator_may_stop_when_its_idea_is_already_in_the_regression():
    # A delay of none is what every column starts with.
    known = call("delay", why="x", column="heat", hours=0)
    events, answer = _run(Team([_jobs(WEATHER), ENOUGH], {WEATHER: [known, STOP]}))
    assert "already has that" in next(e for e in events if e.tool == "delay").summary
    assert [e.ok for e in events if e.tool == "stop"] == [True] and answer.gaps == []
