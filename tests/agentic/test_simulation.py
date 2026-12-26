"""The simulator is scored against data whose true effects are known."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import scripts.build_sales_dataset as sales
from agentic.simulation import SimulationError, UnusableDataError, fit_driver_model, outcome_ratio, replay
from agentic.simulation.drivers import RANGE_LEVEL, t_critical


def _frame(seed: int = sales.SEED) -> pd.DataFrame:
    frame = pd.DataFrame(sales.build_rows(seed))
    return frame.astype({"price": float, "ad_spend": float, "units_sold": float, "revenue": float})


def _fit(frame: pd.DataFrame, drivers=("price", "ad_spend")):
    return fit_driver_model(frame, outcome="units_sold", drivers=list(drivers), time_column="week")


def test_finds_the_true_effects_and_the_busy_month():
    model = _fit(_frame())
    assert outcome_ratio(model, {"price": 0.10}).value == pytest.approx(0.85, abs=0.02)
    assert outcome_ratio(model, {"ad_spend": 1.0}).value == pytest.approx(1.08, abs=0.04)
    assert model.peak_month == 12
    assert model.peak_month_lift == pytest.approx(0.60, abs=0.08)


@pytest.mark.parametrize(
    ("changes", "truth"),
    [
        ({"price": 0.10}, 0.85),
        ({"ad_spend": 1.0}, 1.08),
        ({"price": 0.10, "ad_spend": 1.0}, 0.85 * 1.08),
    ],
)
def test_ranges_contain_the_truth_about_as_often_as_they_claim(changes, truth):
    hits = []
    for seed in range(400):
        ratio = outcome_ratio(_fit(_frame(seed)), changes)
        hits.append(ratio.low <= truth <= ratio.high)
    # 400 trials at 80% have a standard error of 2 points.
    assert np.mean(hits) == pytest.approx(RANGE_LEVEL, abs=0.06)


def test_ignoring_the_season_would_credit_ads_with_december():
    ads = _fit(_frame()).effect("ad_spend")
    assert 2**ads.elasticity_ignoring_season - 1 > 0.25


def test_short_data_does_not_claim_a_season():
    model = _fit(_frame().head(60))
    assert not model.uses_season
    assert model.peak_month is None


def test_replay_moves_every_period_by_the_same_ratio_and_flags_extrapolation():
    frame = _frame()
    model = _fit(frame)
    result = replay(frame, model, time_column="week", changes={"price": 0.10})
    assert all(p.value == pytest.approx(p.actual * result.ratio.value) for p in result.points)
    assert all(p.low < p.value < p.high for p in result.points)
    assert result.periods_outside_data["price"] == int((frame["price"] * 1.1 > 23).sum())


def test_no_change_is_exactly_the_past():
    frame = _frame()
    result = replay(frame, _fit(frame), time_column="week", changes={})
    assert (result.ratio.value, result.ratio.low, result.ratio.high) == (1.0, 1.0, 1.0)


def test_an_assumption_replaces_the_estimate_and_its_range():
    model = _fit(_frame())
    mine = {"price": math.log(0.70) / math.log(1.10)}
    ratio = outcome_ratio(model, {"price": 0.10}, mine)
    assert ratio.value == ratio.low == ratio.high == pytest.approx(0.70)
    # The other driver keeps its own uncertainty.
    both = outcome_ratio(model, {"price": 0.10, "ad_spend": 1.0}, mine)
    assert both.low < both.value < both.high


def test_refuses_what_it_cannot_estimate():
    frame = _frame()
    with pytest.raises(UnusableDataError):
        _fit(frame.head(20))
    with pytest.raises(UnusableDataError):
        _fit(frame.assign(ad_spend=0.0))
    with pytest.raises(UnusableDataError):
        _fit(frame.assign(twin=frame["price"] * 2), drivers=("price", "twin"))
    with pytest.raises(SimulationError):
        outcome_ratio(_fit(frame), {"weather": 0.1})
    with pytest.raises(SimulationError):
        outcome_ratio(_fit(frame), {"price": -1.0})


@pytest.mark.parametrize(("dof", "exact"), [(30, 1.3104), (60, 1.2958), (142, 1.2876)])
def test_t_critical_matches_published_tables(dof, exact):
    assert t_critical(0.80, dof) == pytest.approx(exact, abs=0.001)


def test_a_delayed_effect_is_found_where_it_acts():
    frame = _frame()
    # Ads act one week late: move the ad column a week earlier than the sales it caused.
    frame["ad_spend"] = frame["ad_spend"].shift(-1)
    frame = frame.dropna()
    now, late = (
        fit_driver_model(
            frame, outcome="units_sold", drivers=["price", "ad_spend"], time_column="week",
            delays={"ad_spend": (n,)},
        ).effect("ad_spend").elasticity
        for n in (0, 1)
    )
    assert 2**late - 1 == pytest.approx(0.08, abs=0.04)
    assert abs(now) < abs(late) / 2


def test_predictions_match_the_fit_and_leave_unknown_delays_blank():
    frame = _frame()
    model = fit_driver_model(
        frame, outcome="units_sold", drivers=["price", "ad_spend"], time_column="week",
        delays={"ad_spend": (0, 2)}, trend=True,
    )
    predicted = model.predict(frame)
    assert predicted.isna().sum() == 2
    actual = pd.Series(frame["units_sold"].to_numpy(), index=predicted.index)
    assert np.allclose((np.log(actual) - np.log(predicted)).dropna(), model.residuals)


def test_two_rows_for_one_week_are_refused():
    frame = _frame()
    with pytest.raises(UnusableDataError):
        _fit(pd.concat([frame, frame.head(1)]))
