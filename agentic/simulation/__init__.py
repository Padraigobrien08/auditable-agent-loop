"""What-if simulation: fit how inputs move an outcome, then work out what changing them does."""

from .drivers import (
    DriverEffect,
    DriverModel,
    SimulationError,
    UnusableDataError,
    fit_driver_model,
)
from .ratio import Ratio, outcome_ratio

__all__ = [
    "DriverEffect",
    "DriverModel",
    "Ratio",
    "SimulationError",
    "UnusableDataError",
    "fit_driver_model",
    "outcome_ratio",
]
