"""
Replay past periods with some drivers changed.

Each period keeps everything that actually happened in it, including its noise, and only the
changed drivers move. The result compares two versions of the same past; it is not a forecast.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .drivers import RANGE_LEVEL, DriverModel, SimulationError, t_critical


@dataclass(frozen=True)
class Ratio:
    """What the outcome is multiplied by, with its range."""

    value: float
    low: float
    high: float


@dataclass(frozen=True)
class ReplayPoint:
    time: str
    actual: float
    value: float
    low: float
    high: float


@dataclass(frozen=True)
class ReplayResult:
    points: tuple[ReplayPoint, ...]
    ratio: Ratio
    #: Driver -> number of replayed periods it would push outside anything in the data.
    periods_outside_data: dict[str, int]


def outcome_ratio(
    model: DriverModel,
    changes: Mapping[str, float],
    assumptions: Mapping[str, float] | None = None,
    *,
    level: float = RANGE_LEVEL,
) -> Ratio:
    """
    Combined effect of ``changes`` (driver -> fractional change, 0.10 for +10%).

    ``assumptions`` replaces a driver's estimated elasticity with the user's own. It carries no
    range, because the user stated it rather than the data suggesting it.
    """
    assumptions = assumptions or {}
    for driver in (*changes, *assumptions):
        model.effect(driver)
    for driver, change in changes.items():
        if not change > -1:
            raise SimulationError(f"{driver} cannot fall by 100% or more")

    # On the log scale the outcome moves by the sum of elasticity * log(1 + change).
    steps = np.array([math.log1p(changes.get(e.driver, 0.0)) for e in model.effects])
    elasticities = np.array([assumptions.get(e.driver, e.elasticity) for e in model.effects])
    shift = float(steps @ elasticities)
    loading = steps * np.array([e.driver not in assumptions for e in model.effects])
    spread = math.sqrt(max(0.0, float(loading @ model.covariance @ loading)))
    margin = t_critical(level, model.degrees_of_freedom) * spread
    return Ratio(math.exp(shift), math.exp(shift - margin), math.exp(shift + margin))


def replay(
    frame: pd.DataFrame,
    model: DriverModel,
    *,
    time_column: str,
    changes: Mapping[str, float],
    assumptions: Mapping[str, float] | None = None,
) -> ReplayResult:
    """Apply ``changes`` to every row of ``frame``. See :func:`outcome_ratio`."""
    ratio = outcome_ratio(model, changes, assumptions)
    outside = {}
    for effect in model.effects:
        change = changes.get(effect.driver, 0.0)
        if change:
            moved = frame[effect.driver].astype(float) * (1 + change)
            outside[effect.driver] = int(
                ((moved < effect.observed_min) | (moved > effect.observed_max)).sum()
            )
    actual = frame[model.outcome].astype(float)
    return ReplayResult(
        points=tuple(
            ReplayPoint(str(t), a, a * ratio.value, a * ratio.low, a * ratio.high)
            for t, a in zip(frame[time_column], actual, strict=True)
        ),
        ratio=ratio,
        periods_outside_data=outside,
    )
