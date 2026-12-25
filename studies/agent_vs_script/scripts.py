"""
Answers without a language model, for the agent to beat.

``try_everything`` uses the agent's own workbench, so the only thing that differs is who picks the
experiments. The scripts know the question, not the trap.
"""

from __future__ import annotations

from itertools import chain, combinations, product

import pandas as pd

from agentic.simulation import SimulationError, fit_driver_model, outcome_ratio
from analyst import Dataset
from analyst.workbench import ToolError, Workbench

from .score import Answer

OUTCOME, DRIVER = "units_sold", "ad_spend"
_DELAYS: tuple[tuple[int, ...], ...] = ((0,), (0, 1), (0, 1, 2))


def _others(data: Dataset) -> list[str]:
    calculated = {i.result for i in data.identities()}
    return [c for c in data.metrics if c not in calculated | {OUTCOME, DRIVER}]


def _one_model(data: Dataset, drivers: list[str], **settings) -> Answer:
    try:
        model = fit_driver_model(
            data.frame, outcome=OUTCOME, drivers=drivers, time_column=data.time_column, **settings
        )
    except SimulationError:
        return Answer(claims_effect=False, declined=True)
    ratio, strict = outcome_ratio(model, {DRIVER: 1.0}), outcome_ratio(model, {DRIVER: 1.0}, level=0.95)
    clear = not strict.low <= 1 <= strict.high
    return Answer(clear, value=ratio.value - 1, low=ratio.low - 1, high=ratio.high - 1)


def ads_only(frame: pd.DataFrame) -> Answer:
    """The naive answer: sales against ads, and nothing else."""
    return _one_model(Dataset(frame, "week"), [DRIVER], season=False)


def one_big_model(frame: pd.DataFrame) -> Answer:
    """Allow for every column, the season, the trend and delays, all at once."""
    data = Dataset(frame, "week")
    return _one_model(
        data, [DRIVER, *_others(data)], season=True, trend=True, delays={DRIVER: _DELAYS[-1]}
    )


def big_model_checked(frame: pd.DataFrame) -> Answer:
    """The big model, declining when sales look like they drive the ads."""
    data = Dataset(frame, "week")
    bench = Workbench(data)
    try:
        bench.fit(OUTCOME, [DRIVER, *_others(data)], True, True, {DRIVER: list(_DELAYS[-1])})
        backwards = bench.challenge("m1", DRIVER, "reverse").data["clear_sign_of_reverse"]
    except ToolError:
        backwards = True
    return Answer(claims_effect=False, declined=True) if backwards else one_big_model(frame)


def try_everything(frame: pd.DataFrame) -> Answer:
    """Fit every combination, then follow the agent's own steps: compare, simulate, challenge."""
    data = Dataset(frame, "week")
    bench = Workbench(data)
    others = _others(data)
    subsets = chain.from_iterable(combinations(others, n) for n in range(len(others) + 1))
    for extra, season, trend, delay in product(list(subsets), (False, True), (False, True), _DELAYS):
        try:
            bench.fit(OUTCOME, [DRIVER, *extra], season, trend, {DRIVER: list(delay)})
        except ToolError:
            continue
    try:
        kept = bench.compare(OUTCOME).data["kept"]
        bench.simulate({DRIVER: 100})
        backwards = any(
            bench.challenge(name, DRIVER, "reverse").data["clear_sign_of_reverse"] for name in kept
        )
    except ToolError:
        return Answer(claims_effect=False, declined=True)
    if backwards or not bench.useful:
        return Answer(claims_effect=False, declined=True)
    units = bench.outcomes[0]
    return Answer(units.clear, value=units.value, low=units.low, high=units.high)


SCRIPTS = {
    "ads_only": ads_only,
    "one_big_model": one_big_model,
    "big_model_checked": big_model_checked,
    "try_everything": try_everything,
}
