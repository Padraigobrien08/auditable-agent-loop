"""The experiment loop, on made-up months where we know what drives the target."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analyst import Budget, Column, Table, explain
from analyst.explain import Chooser
from analyst.investigator import ModelTurn, ModelUnavailable
from analyst.patterns import IdeaError
from analyst.regression import _PULL, HOUR_OF_DAY, TIME_OF_YEAR, Change, Regression, Spec, _fits
from tests.analyst.scripted import call


@lru_cache
def _table() -> Table:
    """Sales follow heat, much more from November to April, and rain two months late. Queues follow sales."""
    rng = np.random.default_rng(3)
    index = pd.period_range("1960-01", periods=720, freq="M")

    def smooth() -> np.ndarray:
        out = np.zeros(720)
        for i in range(1, 720):
            out[i] = 0.7 * out[i - 1] + rng.normal()
        return out / out.std()

    heat, rain, chess = smooth(), smooth(), smooth()
    cool = np.isin(index.month, (11, 12, 1, 2, 3, 4))
    sales = np.where(cool, 1.0, 0.2) * heat + 0.6 * np.roll(rain, 2) + 0.5 * smooth()
    frame = pd.DataFrame(
        {"sales": sales, "heat": heat, "rain": rain, "chess": chess, "queues": sales + 0.1 * smooth()}, index=index.astype(str)
    )
    return Table(frame, {c: Column(c, "units", f"Monthly {c}") for c in frame})


def _bare(answer):
    """The helper adds a "why", which these tools do not take."""
    return type(answer)(answer.id, answer.name, json.dumps({k: v for k, v in json.loads(answer.arguments).items() if k != "why"}))


class Agent:
    """Judges ``results`` to be results of the target, then tries ``plays`` in order."""

    def __init__(self, plays=(), results=("queues",), cost_usd: float = 0.0, explanation: str = "A guess.",
                 event: str = "The big parade.") -> None:
        self._event = event
        self._plays, self._results, self._cost, self._explanation = iter(plays), results, cost_usd, explanation
        self.told: list[str] = []

    def __call__(self, messages, tools) -> ModelTurn:
        self.told.append(json.dumps(messages))
        asked = tools[0]["function"]
        if asked["name"] == "leave_out":
            answer = call("leave_out", **{
                c: {"reason": "Because.", "direction": p["properties"]["direction"]["enum"][1 if c in self._results else 0]}
                for c, p in asked["parameters"]["properties"].items()
            })
            answer = _bare(answer)
        elif asked["name"] == "explain_results":
            answer = _bare(call("explain_results", **{name: f"Meaning of {name}." for name in asked["parameters"]["properties"]}))
        elif asked["name"] == "name_events":
            answer = _bare(call("name_events", **{
                name: {"event": self._event, "sure": sure} for name, sure in
                zip(asked["parameters"]["properties"], ("know", "guess", *["no_idea"] * 4), strict=False)
            }))
        elif asked["name"] == "conclude":
            answer = call("conclude", explanation=self._explanation, would_disprove="The opposite.")
        else:
            answer = next(self._plays)
        return ModelTurn(tool_calls=[answer], cost_usd=self._cost)


SPLIT = call("split", column="heat", by=TIME_OF_YEAR)
DELAY = call("delay", column="rain", months=2)
WRONG = call("curve", column="chess")
ALSO_WRONG = call("together", column="heat", by="chess")


def _run(agent, budget: Budget | None = None, table: Table | None = None, chooser: Chooser = "agent"):
    events = list(explain(table or _table(), "sales", budget or Budget(), agent, chooser))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    return events, events[-1].explanation


def test_real_changes_are_kept_lucky_ones_are_not_and_what_is_left_holds_up():
    events, answer = _run(Agent([WRONG, DELAY, SPLIT, ALSO_WRONG]))
    tried = {e.tool: e.result["kept"] for e in events if "kept" in e.result}
    assert tried == {"curve": False, "delay": True, "split": True, "together": False}
    assert (answer.experiments, answer.kept, answer.left_out) == (4, 2, ["queues"])
    assert {c.headline for c in answer.claims if c.status == "held_up"} == {
        "When heat is high, sales tends to be higher.", "When rain is high, sales tends to be higher 2 months later.",
        "The effect of heat depends on the time of year.", "Rain counts 2 months later.",
    }
    assert [(c.status, c.headline) for c in answer.claims if c.status != "held_up"] == [("no_clear_sign", "Chess.")]
    assert answer.headline == "Heat and rain go with sales."


def test_the_size_is_given_for_each_group_when_they_differ():
    _, answer = _run(Agent([SPLIT, DELAY, WRONG, ALSO_WRONG]))
    heat = next(c for c in answer.claims if c.headline.startswith("When heat"))
    sizes = [float(n) for n in re.findall(r"[+−]([\d.]+)", heat.detail)]
    # About 1.0 in the cool months and 0.2 in the rest.
    assert sizes[1] == pytest.approx(1.0, abs=0.15) and sizes[2] == pytest.approx(0.2, abs=0.15)
    assert "from November to April" in heat.detail


def test_the_agent_never_sees_the_later_months():
    agent = Agent([WRONG, DELAY, SPLIT, ALSO_WRONG])
    _run(agent)
    told = "".join(agent.told)
    assert "1960 to 1999" in told and not any(str(year) in told for year in range(2000, 2020))


def test_changing_the_later_months_changes_no_experiment():
    table = _table()
    frame = table.frame.copy()
    frame.iloc[len(table.explored) :] *= 50
    plain, changed = Spec(("heat", "rain")), Spec(("heat", "rain")).plus(Change("delay", "rain", delay=2))
    first, second = (Regression(f, "sales", len(table.explored)).compare(plain, changed) for f in (table.frame, frame))
    assert first == second


@pytest.mark.parametrize(("bad", "complaint"), [
    (call("split", column="queues", by="heat"), "does not use queues"),
    (call("split", column="sales", by=TIME_OF_YEAR), "what you are explaining. Choose from heat, rain, chess"),
    (call("together", column="heat", by="heat"), "two different columns"),
    (call("delay", column="rain", months=0), "already has that"),
    (call("delay", column="rain", months=40), "from 0 to 12"),
    (call("delay", column="rain", months="soon"), "whole number"),
])
def test_unusable_experiments_are_refused_and_the_agent_asked_again(bad, complaint):
    events, answer = _run(Agent([bad, DELAY, SPLIT, WRONG, ALSO_WRONG]))
    refused = [e for e in events if not e.ok]
    assert len(refused) == 1 and complaint in refused[0].summary
    assert answer.experiments == 4


def test_the_same_experiment_is_not_run_twice():
    events, answer = _run(Agent([WRONG, WRONG, DELAY, SPLIT, ALSO_WRONG]))
    assert [e.summary for e in events if not e.ok] == [
        "You already tried that. Tried so far: the effect of chess is a curve, not a straight line. Choose something else."
    ]
    assert answer.experiments == 4


def test_invented_numbers_are_withheld():
    _, answer = _run(Agent([WRONG, DELAY, SPLIT, ALSO_WRONG], explanation="Heat explains 73.4% of it."))
    assert answer.explanation is None and answer.would_disprove == "The opposite."


def test_without_a_model_or_money_the_plain_regression_is_still_reported():
    def down(messages, tools):
        raise ModelUnavailable("down")

    for agent, budget in ((down, None), (Agent(cost_usd=1.0), Budget(max_cost_usd=0.5))):
        _, answer = _run(agent, budget)
        assert answer.experiments == 0 and any(c.status == "held_up" for c in answer.claims)


def test_everything_can_be_left_out():
    _, answer = _run(Agent(results=("heat", "rain", "chess", "queues")))
    assert (answer.headline, answer.claims, answer.experiments) == ("Nothing here clearly goes with sales.", [], 0)


def test_an_unknown_target_is_refused():
    with pytest.raises(IdeaError, match="no column called profit"):
        next(explain(_table(), "profit", Budget(), Agent()))


@lru_cache
def _hours() -> Table:
    """Working days bring sales at 8 am and cost them at noon. Rain cuts them, and only on working days."""
    rng = np.random.default_rng(5)
    index = pd.date_range("2020-01-01", periods=24 * 300, freq="h")
    workday, wet = (index.dayofweek < 5).astype(int), (rng.random(300) < 0.2).astype(int).repeat(24)
    sales = 1000 + 5 * rng.normal(size=len(index)) + 200 * workday * (index.hour == 8) - 300 * workday * (index.hour == 12)
    frame = pd.DataFrame({"sales": sales - 40 * wet * workday, "workday": workday, "wet": wet}).astype(float)
    frame.index = index.strftime("%Y-%m-%d %H:%M")
    frame.iloc[100:103] = np.nan
    return Table(frame, {
        "sales": Column("the number of sales", "sales", ""), "workday": Column("working days", "", "", "on working days", "on other days"),
        "wet": Column("rain", "", "", "in rain", "when dry"),
    }, "hour")


def test_an_effect_can_differ_by_hour_of_the_day():
    plays = [call("split", column="workday", by=HOUR_OF_DAY), call("split", column="wet", by="workday"),
             call("delay", column="wet", hours=5), call("delay", column="workday", hours=1)]
    agent = Agent(plays, results=())
    events, answer = _run(agent, table=_hours())
    kept = [e.result["change"] for e in events if e.result.get("kept")]
    assert kept == ["the effect of working days depends on the hour of day", "the effect of rain differs on working days and on other days"]
    assert (answer.explored, answer.held_back) == ("1 January 2020 to 18 July 2020", "19 July 2020 to 26 October 2020")
    details = {c.headline: c.detail for c in answer.claims if c.status == "held_up"}
    workday = next(d for h, d in details.items() if h == "On working days, the number of sales tends to be higher at some hours and lower at others.")
    # The two hours planted, less the 40 that rain costs on a fifth of days.
    best, worst = re.search(r"\+(\d+) sales at 8 am and −(\d+) sales at noon", workday).groups()
    assert int(best) == pytest.approx(190, abs=15) and int(worst) == pytest.approx(310, abs=15)
    assert re.search(r"−(39|40|41) sales on working days", details["In rain, the number of sales tends to be lower."])
    # Hours, weeks and days, never months or years.
    told = json.loads(agent.told[-1])[0]["content"]
    assert "one row for every hour" in told and "predicts weeks left out" in told


def test_experiments_that_come_to_nothing_new_are_refused():
    plays = [call("curve", column="wet"), call("split", column="wet", by="workday"), call("together", column="workday", by="wet"),
             call("split", column="workday", by="wet"), *(call("delay", column="wet", hours=n) for n in (1, 2, 3))]
    events, _ = _run(Agent(plays, results=()), table=_hours())
    refused = [e.summary for e in events if not e.ok]
    assert "only ever yes or no" in refused[0] and all("already tried" in s for s in refused[1:]) and len(refused) == 3


def test_a_split_by_the_wrong_kind_of_time_is_refused():
    plays = [call("split", column="workday", by=TIME_OF_YEAR), *(call("delay", column="wet", hours=n) for n in (1, 2, 3, 4))]
    events, _ = _run(Agent(plays, results=()), table=_hours())
    assert [e.summary for e in events if not e.ok] == ["by must be hour_of_day or a column."]


def test_large_sizes_are_written_out():
    from analyst.explain import _figures

    assert [_figures(n, 2) for n in (0.1234, 7.26, 373.4, 12345.0)] == ["0.12", "7.3", "370", "12,000"]


def _plain_fit(terms, y, use):
    """The same fit written the slow way, from the rows themselves."""
    pull = np.zeros((12, terms.shape[1]))
    pull[np.arange(12), np.arange(1, 13)] = np.sqrt(_PULL)

    def solve(x, target):
        return np.linalg.lstsq(np.vstack([x, pull]), np.append(target, np.zeros(12)), rcond=None)[0]

    miss = y - terms @ solve(terms[use], y[use])
    pairs = np.flatnonzero(use[1:] & use[:-1]) + 1
    carried = np.clip(miss[pairs] @ miss[pairs - 1] / (miss[pairs - 1] @ miss[pairs - 1]), 0, 0.95)
    return solve(terms[pairs] - carried * terms[pairs - 1], y[pairs] - carried * y[pairs - 1])


def test_the_quick_fit_matches_the_plain_one_even_when_a_month_was_never_seen():
    table = _hours()
    regression = Regression(table.frame, "sales", len(table.explored), "hour")
    terms = regression._terms(Spec(("workday", "wet")).plus(Change("split", "workday", HOUR_OF_DAY)))
    y = table.frame["sales"].to_numpy(float)
    known = regression._known(terms, y)
    # Leaves out all of January, which this table has only once, then a stretch in the middle, then the end.
    stretches = [slice(0, 31 * 24), slice(2000, 2400), slice(4500, len(table.explored))]
    for out, quick in zip(stretches, _fits(terms, y, known, stretches), strict=True):
        use = known.copy()
        use[out] = False
        np.testing.assert_allclose(terms[out][:300] @ quick, terms[out][:300] @ _plain_fit(terms, y, use), rtol=1e-6)


def test_code_can_try_every_experiment_and_the_agent_says_what_they_mean():
    events, answer = _run(Agent(), chooser="code")
    searches = [e for e in events if e.tool == "search"]
    kept = [e.result["change"] for e in searches if e.result["kept"]]
    # What was planted is found, and nothing else in three columns' worth of experiments.
    assert set(kept) == {"the effect of heat depends on the time of year", "rain counts 2 months later"}
    assert not searches[-1].result["kept"] and all(e.by == "code" for e in searches)
    assert answer.experiments == sum(e.result["tried"] for e in searches) > 100 and answer.kept == 2
    meanings = {c.headline: c.meaning for c in answer.claims if c.about == "change"}
    assert sorted(m for m in meanings.values() if m) == ["Meaning of result_1.", "Meaning of result_2."]


def test_the_agent_is_asked_what_happened_and_how_sure_it_is():
    agent = Agent()
    _, answer = _run(agent, table=_hours(), chooser="code")
    odd = answer.odd_periods
    assert [(p.event, p.sure) for p in odd] == [("The big parade.", "know"), ("The big parade.", "guess"), *[(None, "no_idea")] * 4]
    assert re.fullmatch(r"[A-Z][a-z]+day \d+ [A-Z][a-z]+ 2020", odd[0].when)
    assert re.fullmatch(r"(On working days|On other days), (in rain|when dry)\.", odd[0].seen)
    assert odd[0].when in agent.told[-1]


def test_an_event_with_an_invented_number_is_withheld():
    _, answer = _run(Agent(event="A parade of 40,000 people."), chooser="code")
    assert answer.odd_periods[0].event is None


def test_the_search_goes_on_without_a_model():
    def down(messages, tools):
        raise ModelUnavailable("down")

    _, answer = _run(down, chooser="code")
    # Nobody has said that queues are a result of sales, so they explain it all and nothing else helps.
    assert (answer.experiments, answer.kept, answer.left_out) == (74, 0, [])
    assert answer.explanation is None and answer.odd_periods == []
    _, empty = _run(Agent(results=("heat", "rain", "chess", "queues")), chooser="code")
    assert (empty.claims, empty.experiments) == ([], 0)


def test_a_change_that_only_undoes_a_columns_harm_is_not_a_discovery():
    # On the first 324 days humidity makes the bike predictions worse, and delaying it undoes that.
    frame = pd.read_csv(Path(__file__).parents[2] / "demo/datasets/bikes.csv", index_col="hour", nrows=324 * 24)
    regression = Regression(frame, "rides", len(frame), "hour")
    spec = Spec(tuple(c for c in frame if c != "rides"))
    spec = spec.plus(Change("split", "workday", HOUR_OF_DAY)).plus(Change("split", "temperature", HOUR_OF_DAY))
    later = Change("delay", "humidity", delay=1)
    assert regression.compare(spec, spec.plus(later)).better
    assert not regression.needed(spec, later)
    assert regression.needed(spec, Change("split", "days_open", HOUR_OF_DAY))
