"""The experiment loop, on made-up months where we know what drives the target."""

from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
import pandas as pd
import pytest

from analyst import Budget, Column, Table, explain
from analyst.investigator import ModelTurn, ModelUnavailable
from analyst.patterns import IdeaError
from analyst.regression import TIME_OF_YEAR, Change, Regression, Spec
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


class Agent:
    """Judges ``results`` to be results of the target, then tries ``plays`` in order."""

    def __init__(self, plays=(), results=("queues",), cost_usd: float = 0.0, explanation: str = "A guess.") -> None:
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
            answer = type(answer)(answer.id, answer.name, json.dumps(
                {k: v for k, v in json.loads(answer.arguments).items() if k != "why"}))
        elif asked["name"] == "conclude":
            answer = call("conclude", explanation=self._explanation, would_disprove="The opposite.")
        else:
            answer = next(self._plays)
        return ModelTurn(tool_calls=[answer], cost_usd=self._cost)


SPLIT = call("split", column="heat", by=TIME_OF_YEAR)
DELAY = call("delay", column="rain", months=2)
WRONG = call("curve", column="chess")
ALSO_WRONG = call("together", column="heat", by="chess")


def _run(agent, budget: Budget | None = None):
    events = list(explain(_table(), "sales", budget or Budget(), agent))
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
    sizes = [float(w) for w in heat.detail.split(" On ")[0].split() if w.replace(".", "").isdigit()]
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
