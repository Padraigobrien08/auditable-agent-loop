"""
What-if simulation over the bundled demo datasets.

Which column is the outcome and which are drivers is configured here for now; the agent will
work that out for uploaded data. No database, no model call: the fit is cached and each request
only does arithmetic. The maths lives in :mod:`agentic.simulation`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from agentic.simulation import DriverModel, SimulationError, fit_driver_model, outcome_ratio, replay
from agentic.simulation.drivers import RANGE_LEVEL
from analyst import Dataset
from backend.schemas.what_if import (
    WhatIfDriver,
    WhatIfEffect,
    WhatIfIdentity,
    WhatIfOutcome,
    WhatIfPoint,
    WhatIfRequest,
    WhatIfResponse,
    WhatIfSeason,
)

_DATASETS = Path(__file__).resolve().parents[2] / "demo" / "datasets"

#: The scenario replays this many of the most recent rows.
_PERIODS_REPLAYED = 52


class DatasetNotFound(LookupError):
    """No bundled dataset has this name."""


class InvalidScenario(ValueError):
    """The scenario names an unknown driver or a value outside its limits."""


@dataclass(frozen=True)
class _Driver:
    name: str
    label: str
    min_change: float
    max_change: float
    #: The size of change the effect is quoted for, e.g. "price up 10%".
    reference_change: float


@dataclass(frozen=True)
class _Dataset:
    title: str
    filename: str
    time: str
    units: str
    price: str
    revenue: str
    drivers: tuple[_Driver, ...]


_CATALOG = {
    "shop-sales": _Dataset(
        title="Shop sales",
        filename="shop_sales.csv",
        time="week",
        units="units_sold",
        price="price",
        revenue="revenue",
        drivers=(
            _Driver("price", "Price", -0.3, 0.3, 0.1),
            _Driver("ad_spend", "Ad spend", -0.5, 1.0, 1.0),
        ),
    ),
}


@lru_cache(maxsize=len(_CATALOG))
def _load(slug: str) -> tuple[pd.DataFrame, DriverModel]:
    dataset = _CATALOG[slug]
    frame = pd.read_csv(_DATASETS / dataset.filename).sort_values(dataset.time)
    # The screen calls this link exact, so it is checked on every row rather than assumed.
    product = frame[dataset.price] * frame[dataset.units]
    if not np.allclose(frame[dataset.revenue], product, rtol=0, atol=0.01):
        raise RuntimeError(f"{slug}: revenue is not price times units sold")
    model = fit_driver_model(
        frame,
        outcome=dataset.units,
        drivers=[d.name for d in dataset.drivers],
        time_column=dataset.time,
    )
    return frame, model


def dataset_for_analyst(slug: str) -> Dataset:
    """The same bundled table, for an investigation. The agent works out the roles itself."""
    if slug not in _CATALOG:
        raise DatasetNotFound(slug)
    frame, _ = _load(slug)
    return Dataset(frame, _CATALOG[slug].time)


def _check(dataset: _Dataset, request: WhatIfRequest) -> None:
    drivers = {d.name: d for d in dataset.drivers}
    for name in (*request.changes, *request.assumptions):
        if name not in drivers:
            raise InvalidScenario(f"unknown driver: {name!r}")
    for name, change in request.changes.items():
        driver = drivers[name]
        # Written so that NaN fails too.
        if not driver.min_change <= change <= driver.max_change:
            raise InvalidScenario(
                f"{name} change must be between {driver.min_change:.0%} and {driver.max_change:.0%}"
            )
    for name, effect in request.assumptions.items():
        if not -0.95 <= effect <= 5:
            raise InvalidScenario(f"{name} effect must be between -95% and +500%")


def simulate(slug: str, request: WhatIfRequest) -> WhatIfResponse:
    """Replay the latest periods of a bundled dataset with the requested changes."""
    dataset = _CATALOG.get(slug)
    if dataset is None:
        raise DatasetNotFound(slug)
    _check(dataset, request)
    frame, model = _load(slug)
    recent = frame.tail(_PERIODS_REPLAYED)

    # "Units change by v when the driver moves by its reference step", as an elasticity.
    assumptions = {
        d.name: math.log1p(request.assumptions[d.name]) / math.log1p(d.reference_change)
        for d in dataset.drivers
        if d.name in request.assumptions
    }
    try:
        result = replay(
            recent, model, time_column=dataset.time, changes=request.changes, assumptions=assumptions
        )
    except SimulationError as exc:
        raise InvalidScenario(str(exc)) from exc

    ratio = result.ratio
    price_ratio = 1 + request.changes.get(dataset.price, 0.0)
    units = float(recent[dataset.units].mean())
    revenue = float(recent[dataset.revenue].mean())

    return WhatIfResponse(
        dataset=slug,
        title=dataset.title,
        rows=len(frame),
        periods_replayed=len(recent),
        range_level=RANGE_LEVEL,
        drivers=[
            _driver(d, request, recent, model, result.periods_outside_data) for d in dataset.drivers
        ],
        outcomes=[
            WhatIfOutcome(
                name=dataset.units, label="Units sold", format="count", before=units,
                after=units * ratio.value, low=units * ratio.low, high=units * ratio.high,
            ),
            WhatIfOutcome(
                name=dataset.revenue, label="Revenue", format="currency", before=revenue,
                after=revenue * price_ratio * ratio.value,
                low=revenue * price_ratio * ratio.low,
                high=revenue * price_ratio * ratio.high,
            ),
        ],
        identity=WhatIfIdentity(label="Revenue = price × units sold", rows_checked=len(frame)),
        season=(
            WhatIfSeason(peak_month=model.peak_month, lift=model.peak_month_lift)
            if model.peak_month is not None and model.peak_month_lift is not None
            else None
        ),
        series_outcome=dataset.revenue,
        series=[
            WhatIfPoint(
                time=point.time, actual=actual,
                value=actual * price_ratio * ratio.value,
                low=actual * price_ratio * ratio.low,
                high=actual * price_ratio * ratio.high,
            )
            for point, actual in zip(result.points, recent[dataset.revenue].astype(float), strict=True)
        ],
    )


def _driver(
    driver: _Driver,
    request: WhatIfRequest,
    recent: pd.DataFrame,
    model: DriverModel,
    outside: dict[str, int],
) -> WhatIfDriver:
    fitted = model.effect(driver.name)
    estimate = outcome_ratio(model, {driver.name: driver.reference_change})
    assumed = request.assumptions.get(driver.name)
    naive = fitted.elasticity_ignoring_season
    change = request.changes.get(driver.name, 0.0)
    before = float(recent[driver.name].mean())
    return WhatIfDriver(
        name=driver.name,
        label=driver.label,
        change=change,
        min_change=driver.min_change,
        max_change=driver.max_change,
        before=before,
        after=before * (1 + change),
        observed_min=fitted.observed_min,
        observed_max=fitted.observed_max,
        periods_outside_data=outside.get(driver.name, 0),
        effect=WhatIfEffect(
            source="estimated" if assumed is None else "assumed",
            reference_change=driver.reference_change,
            value=estimate.value - 1 if assumed is None else assumed,
            low=estimate.low - 1 if assumed is None else None,
            high=estimate.high - 1 if assumed is None else None,
            estimated_value=estimate.value - 1,
            ignoring_season_value=(
                None if naive is None else (1 + driver.reference_change) ** naive - 1
            ),
        ),
    )
