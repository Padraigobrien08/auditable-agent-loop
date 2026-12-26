"""
Estimate how much each driver moves an outcome, from past data.

A log-log regression, where each driver multiplies the outcome. It can also hold calendar month
fixed, follow a steady trend, and let a driver act some periods late. By default calendar month is
held fixed whenever the data covers every month in at least two different years, because a season
that moves both a driver and the outcome is otherwise credited to the driver.

The estimates come from observational data. They are associations with the season held fixed,
not proof of cause, and a model's ranges cover its own uncertainty only. The analyst compares
several (``analyst/``).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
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
    """How the outcome responds to one driver, as an elasticity on the log scale.

    With several delays this is their sum: the effect of a change that is made and kept.
    """

    driver: str
    elasticity: float
    #: The same estimate with calendar month left out; ``None`` if month was not used.
    elasticity_ignoring_season: float | None
    observed_min: float
    observed_max: float


@dataclass(frozen=True)
class _Layout:
    """Which columns the regression has, so a fit and a prediction build them identically."""

    drivers: tuple[str, ...]
    delays: Mapping[str, tuple[int, ...]]
    time_column: str
    season: bool
    trend: bool
    origin: pd.Timestamp

    @property
    def driver_columns(self) -> list[str]:
        """The driver behind each column after the intercept."""
        return [d for d in self.drivers for _ in self.delays.get(d, (0,))]

    def build(self, frame: pd.DataFrame) -> tuple[pd.Series, np.ndarray]:
        times = pd.to_datetime(frame[self.time_column])
        columns = [np.ones(len(frame))]
        for driver in self.drivers:
            logged = np.log(frame[driver].astype(float))
            columns += [logged.shift(n).to_numpy() for n in self.delays.get(driver, (0,))]
        if self.season:
            months = times.dt.month.to_numpy()
            columns += [(months == m).astype(float) for m in range(2, 13)]
        if self.trend:
            columns.append((times - self.origin).dt.days.to_numpy() / 365.25)
        return times, np.column_stack(columns)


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
    #: Actual minus predicted, on the log scale, indexed by time.
    residuals: pd.Series = field(repr=False)
    _layout: _Layout = field(repr=False)
    _coefficients: np.ndarray = field(repr=False)

    def predict(self, frame: pd.DataFrame) -> pd.Series:
        """Predicted outcome per row. Rows whose delayed drivers fall before the data are NaN."""
        times, design = self._layout.build(frame)
        return pd.Series(np.exp(design @ self._coefficients), index=times)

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
    frame: pd.DataFrame,
    *,
    outcome: str,
    drivers: list[str],
    time_column: str,
    season: bool | None = None,
    trend: bool = False,
    delays: Mapping[str, tuple[int, ...]] | None = None,
) -> DriverModel:
    """
    Fit ``log(outcome) ~ log(drivers)``, plus calendar month and trend if asked.

    ``season=None`` holds month fixed when the data can support it. ``delays`` maps a driver to
    the periods after which it acts, e.g. ``{"ad_spend": (0, 1)}`` for this week and last week.
    """
    data = frame[[time_column, outcome, *drivers]].dropna().sort_values(time_column)
    if (data[[outcome, *drivers]] <= 0).any().any():
        raise UnusableDataError("this model needs every value to be above zero")
    times = pd.to_datetime(data[time_column])
    if times.duplicated().any():
        raise UnusableDataError("this model needs one row per period")
    covered = _covers_seasons(times)
    if season and not covered:
        raise UnusableDataError("telling a season apart needs every month in at least two years")
    seasonal = covered if season is None else season

    def fit(with_season: bool):
        layout = _Layout(
            tuple(drivers), dict(delays or {}), time_column, with_season, trend, times.iloc[0]
        )
        index, design = layout.build(data)
        known = ~np.isnan(design).any(axis=1)
        target = np.log(data[outcome].to_numpy(dtype=float))[known]
        design = design[known]
        if len(target) - design.shape[1] < MIN_DEGREES_OF_FREEDOM:
            raise UnusableDataError("too few rows to estimate these effects")
        coef, covariance = _least_squares(design, target)
        residuals = pd.Series(target - design @ coef, index=index[known])
        # Adds up the delays of each driver.
        owners = layout.driver_columns
        total = np.array([[float(owner == d) for owner in owners] for d in drivers])
        span = slice(1, 1 + len(owners))
        return layout, coef, residuals, total @ coef[span], total @ covariance[span, span] @ total.T

    layout, coef, residuals, elasticities, covariance = fit(seasonal)
    plain = fit(False)[3] if seasonal else None

    peak_month = peak_lift = None
    if seasonal:
        first = 1 + len(layout.driver_columns)
        levels = np.concatenate([[0.0], coef[first : first + 11]])
        top = int(np.argmax(levels))
        peak_month = top + 1
        peak_lift = math.exp(levels[top] - np.delete(levels, top).mean()) - 1

    return DriverModel(
        outcome=outcome,
        effects=tuple(
            DriverEffect(
                driver=d,
                elasticity=float(elasticities[i]),
                elasticity_ignoring_season=None if plain is None else float(plain[i]),
                observed_min=float(data[d].min()),
                observed_max=float(data[d].max()),
            )
            for i, d in enumerate(drivers)
        ),
        covariance=covariance,
        degrees_of_freedom=len(residuals) - len(coef),
        uses_season=seasonal,
        peak_month=peak_month,
        peak_month_lift=peak_lift,
        residuals=residuals,
        _layout=layout,
        _coefficients=coef,
    )
