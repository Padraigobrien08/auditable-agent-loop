"""The shop sales dataset holds the effects it claims to, and its misleading link misleads."""

from __future__ import annotations

import csv

import numpy as np
import pytest

import scripts.build_sales_dataset as sales

SEEDS = range(200)


def _estimate(rows, *, know_december: bool) -> dict[str, float]:
    """Percentage change in units for each what-if, from a log-log regression."""
    price = np.log([float(r["price"]) for r in rows])
    ads = np.log([float(r["ad_spend"]) for r in rows])
    units = np.log([float(r["units_sold"]) for r in rows])
    columns = [np.ones(len(rows)), price, ads]
    if know_december:
        columns.append(np.array([float(r["week"][5:7] == "12") for r in rows]))
    coef = np.linalg.lstsq(np.column_stack(columns), units, rcond=None)[0]
    return {
        "price_up_10": 100 * (1.10 ** coef[1] - 1),
        "ads_double": 100 * (2 ** coef[2] - 1),
    }


@pytest.fixture(scope="module")
def many() -> dict[bool, dict[str, np.ndarray]]:
    datasets = [sales.build_rows(seed) for seed in SEEDS]
    out = {}
    for know in (True, False):
        fits = [_estimate(rows, know_december=know) for rows in datasets]
        out[know] = {key: np.array([f[key] for f in fits]) for key in fits[0]}
    return out


def test_committed_csv_matches_the_generator():
    with sales.OUTPUT.open(newline="", encoding="utf-8") as fh:
        committed = list(csv.DictReader(fh))
    assert committed == [{k: str(v) for k, v in row.items()} for row in sales.build_rows()]


def test_revenue_is_exactly_price_times_units():
    for row in sales.build_rows():
        assert float(row["revenue"]) == pytest.approx(float(row["price"]) * row["units_sold"], abs=0.005)


def test_true_effects_are_recovered_once_december_is_known(many):
    assert many[True]["price_up_10"].mean() == pytest.approx(-15, abs=0.5)
    assert many[True]["ads_double"].mean() == pytest.approx(8, abs=0.5)


def test_ignoring_december_overstates_ads(many):
    # Every seed, so the trap does not depend on the one that was committed.
    assert many[False]["ads_double"].min() > 2 * 8


def test_nothing_in_the_columns_names_the_trap():
    assert sales.FIELDS == ("week", "price", "ad_spend", "units_sold", "revenue")
