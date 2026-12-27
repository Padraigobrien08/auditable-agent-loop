"""What changing some drivers does to the outcome, by a fitted model. Not a forecast."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from .drivers import RANGE_LEVEL, DriverModel, SimulationError, t_critical


@dataclass(frozen=True)
class Ratio:
    """What the outcome is multiplied by, with its range."""

    value: float
    low: float
    high: float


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
