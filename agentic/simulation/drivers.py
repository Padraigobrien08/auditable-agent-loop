"""
Estimate how much each driver moves an outcome, from past data.

One model for now: a log-log regression, where each driver multiplies the outcome. Calendar
month is included whenever the data covers every month in at least two different years, because
a season that moves both a driver and the outcome is otherwise credited to the driver.

The estimates come from observational data. They are associations with the season held fixed,
not proof of cause, and the ranges cover this one model's uncertainty only. Disagreement
between plausible models is a later step (docs/decisions/2026-12-25-what-if-simulator.md, §4).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
import pandas as pd

#: Two-sided level of every range the simulator reports.
RANGE_LEVEL = 0.80

#: Below this many spare rows the t approximation and the estimates are both too weak to report.
MIN_DEGREES_OF_FREEDOM = 30


class SimulationError(ValueError):
    """The request cannot be simulated as asked."""


class UnusableDataError(SimulationError):
    """The data cannot support an estimate. Reported to the user, never papered over."""


@dataclass(frozen=True)
class DriverEffect:
    """How the outcome responds to one driver, as an elasticity on the log scale."""

    driver: str
    elasticity: float
    #: The same estimate with calendar month left out; ``None`` if month was not used.
    elasticity_ignoring_season: float | None
    observed_min: float
    observed_max: float


@dataclass(frozen=True)
class DriverModel:
    outcome: str
    effects: tuple[DriverEffect, ...]
    #: Covariance of the elasticities, in the order of ``effects``.
    covariance: np.ndarray
    degrees_of_freedom: int
    uses_season: bool
    #: Month (1-12) with the highest outcome once drivers are held fixed, and its lift over the
    #: average of the other months. ``None`` when month was not used.
    peak_month: int | None
    peak_month_lift: float | None

    def effect(self, driver: str) -> DriverEffect:
        for effect in self.effects:
            if effect.driver == driver:
                return effect
        raise SimulationError(f"unknown driver: {driver!r}")


def t_critical(level: float, dof: int) -> float:
    """Two-sided Student-t critical value (Cornish-Fisher expansion, no scipy).

    Within 0.001 of the exact value at the dof this module accepts.
    """
    z = NormalDist().inv_cdf(0.5 + level / 2)
    return (
        z
        + (z**3 + z) / (4 * dof)
        + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * dof**2)
    )


def _covers_seasons(times: pd.Series) -> bool:
    years_per_month = times.dt.year.groupby(times.dt.month).nunique()
    return len(years_per_month) == 12 and int(years_per_month.min()) >= 2


def _least_squares(design: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if np.linalg.matrix_rank(design) < design.shape[1]:
        raise UnusableDataError("the drivers move together too closely to tell their effects apart")
    coef = np.linalg.lstsq(design, target, rcond=None)[0]
    residual = target - design @ coef
    dof = len(target) - design.shape[1]
    covariance = np.linalg.inv(design.T @ design) * float(residual @ residual) / dof
    return coef, covariance


def fit_driver_model(
    frame: pd.DataFrame, *, outcome: str, drivers: list[str], time_column: str
) -> DriverModel:
    """Fit ``log(outcome) ~ log(drivers) + calendar month``."""
    data = frame[[time_column, outcome, *drivers]].dropna()
    if (data[[outcome, *drivers]] <= 0).any().any():
        raise UnusableDataError("this model needs every value to be above zero")
    times = pd.to_datetime(data[time_column])
    seasonal = _covers_seasons(times)
    if len(data) - (1 + len(drivers) + (11 if seasonal else 0)) < MIN_DEGREES_OF_FREEDOM:
        raise UnusableDataError("too few rows to estimate these effects")

    target = np.log(data[outcome].to_numpy(dtype=float))
    base = np.column_stack(
        [np.ones(len(data)), *(np.log(data[d].to_numpy(dtype=float)) for d in drivers)]
    )
    span = slice(1, 1 + len(drivers))
    plain, plain_cov = _least_squares(base, target)

    peak_month = peak_lift = None
    coef, covariance, columns = plain, plain_cov, base.shape[1]
    if seasonal:
        months = times.dt.month.to_numpy()
        dummies = np.column_stack([(months == m).astype(float) for m in range(2, 13)])
        coef, covariance = _least_squares(np.column_stack([base, dummies]), target)
        columns += 11
        levels = np.concatenate([[0.0], coef[1 + len(drivers):]])
        top = int(np.argmax(levels))
        peak_month = top + 1
        peak_lift = math.exp(levels[top] - np.delete(levels, top).mean()) - 1

    return DriverModel(
        outcome=outcome,
        effects=tuple(
            DriverEffect(
                driver=d,
                elasticity=float(coef[1 + i]),
                elasticity_ignoring_season=float(plain[1 + i]) if seasonal else None,
                observed_min=float(data[d].min()),
                observed_max=float(data[d].max()),
            )
            for i, d in enumerate(drivers)
        ),
        covariance=covariance[span, span],
        degrees_of_freedom=len(data) - columns,
        uses_season=seasonal,
        peak_month=peak_month,
        peak_month_lift=peak_lift,
    )
