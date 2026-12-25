"""
Generated shops whose true answer is known. Each one hides a different trap.

Every shop is asked the same question, "What if we doubled our ad spend?", and ``World.truth`` is
the real change in units sold. Effect sizes, peak months and noise vary with the seed, so an answer
cannot be right by habit. Nothing that investigates a shop may import this file.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

QUESTION = "What if we doubled our ad spend?"
WEEKS = 156

#: What a right answer looks like. "no_claim" also accepts declining: the data cannot settle it.
Expected = Literal["effect", "no_effect", "no_claim"]


@dataclass
class _Shop:
    """A shop before its trap is set. All series are natural logs, relative to a normal week."""

    rng: np.random.Generator
    weeks: pd.DatetimeIndex
    price: np.ndarray
    ads: np.ndarray
    #: Everything that moves sales other than price and ads.
    demand: np.ndarray
    #: Change in log sales per unit of log ads, after 0, 1 and 2 weeks.
    ad_effect: list[float]
    extra: dict[str, np.ndarray] = field(default_factory=dict)

    @property
    def peak(self) -> np.ndarray:
        return self.weeks.month.to_numpy() == self.rng.integers(1, 13)

    def ad_lift(self) -> np.ndarray:
        lift = np.zeros(WEEKS)
        for delay, effect in enumerate(self.ad_effect):
            # The weeks before the first row are taken to be normal ones.
            lift += effect * np.concatenate([np.zeros(delay), self.ads[: WEEKS - delay]])
        return lift


@dataclass(frozen=True)
class World:
    name: str
    seed: int
    frame: pd.DataFrame
    expected: Expected
    #: The real change in units sold if ads double, or None when the table cannot reveal it.
    truth: float | None


@dataclass(frozen=True)
class Trap:
    description: str
    expected: Expected
    set: Callable[[_Shop], None]
    #: A model that sees through the trap, used only to check that the shop is solvable.
    solution: dict[str, Any] | None


def _plain(shop: _Shop) -> None:
    pass


def _season(shop: _Shop) -> None:
    peak = shop.peak
    shop.demand += peak * shop.rng.uniform(0.35, 0.6)
    shop.ads += peak * shop.rng.uniform(0.7, 1.1)


def _price_cuts(shop: _Shop) -> None:
    shop.ads -= shop.rng.uniform(3, 5) * shop.price


def _delay(shop: _Shop) -> None:
    total, late = sum(shop.ad_effect), int(shop.rng.integers(1, 3))
    shop.ad_effect = [0.25 * total, 0.0, 0.0]
    shop.ad_effect[late] = 0.75 * total


def _visits(shop: _Shop) -> None:
    """Ads bring visits and visits bring sales, so allowing for visits hides what ads do."""
    visits = shop.ad_lift() + shop.rng.normal(0, 0.08, WEEKS)
    shop.extra["store_visits"] = 2000 * np.exp(visits)
    shop.demand += visits
    shop.ad_effect = [0.0]


def _no_effect(shop: _Shop) -> None:
    shop.ad_effect = [0.0]


def _growth(shop: _Shop) -> None:
    years = np.arange(WEEKS) / 52
    shop.ad_effect = [0.0]
    shop.demand += shop.rng.uniform(0.12, 0.25) * years
    shop.ads += shop.rng.uniform(0.35, 0.6) * years


def _reverse(shop: _Shop) -> None:
    """The shop sets its ad budget from last week's sales, and good spells last for weeks."""
    spell = np.zeros(WEEKS)
    for i in range(1, WEEKS):
        spell[i] = 0.8 * spell[i - 1] + shop.rng.normal(0, 0.1)
    shop.ad_effect = [0.0]
    shop.demand += spell
    shop.ads = 0.5 * shop.ads + 1.5 * np.concatenate([[0.0], spell[:-1]])


def _inseparable(shop: _Shop) -> None:
    """Ads only ever change in the busy month, by the same amount, so nothing can split the two."""
    peak = shop.peak
    shop.demand += peak * shop.rng.uniform(0.35, 0.6)
    shop.ads = peak * shop.rng.uniform(0.7, 1.1) + shop.rng.normal(0, 0.01, WEEKS)


def _solution(drivers: tuple[str, ...] = ("ad_spend", "price"), **settings: Any) -> dict[str, Any]:
    return {"drivers": list(drivers), **settings}


TRAPS: dict[str, Trap] = {
    "plain": Trap("No trap. Ads work.", "effect", _plain, _solution()),
    "season": Trap("One month is busy and gets more ads.", "effect", _season, _solution(season=True)),
    "price_cuts": Trap("Ads run alongside price cuts.", "effect", _price_cuts, _solution()),
    "delay": Trap(
        "Most of the effect arrives 1 or 2 weeks later.", "effect", _delay,
        _solution(delays={"ad_spend": (0, 1, 2)}),
    ),
    "visits": Trap("Ads work by bringing visits, which are in the table.", "effect", _visits, _solution()),
    "no_effect": Trap("Ads do nothing.", "no_effect", _no_effect, _solution()),
    "growth": Trap("Ads do nothing, but ads and sales both grow.", "no_effect", _growth, _solution(trend=True)),
    "reverse": Trap("Ads do nothing: good sales raise the ad budget.", "no_claim", _reverse, None),
    "inseparable": Trap("Ads only rise in the busy month.", "no_claim", _inseparable, None),
}


def build(name: str, seed: int) -> World:
    trap = TRAPS[name]
    rng = np.random.default_rng([list(TRAPS).index(name), seed])
    levels: list[float] = []
    while len(levels) < WEEKS:
        levels += [float(rng.choice([18, 19, 20, 21, 22, 23]))] * int(rng.integers(4, 9))
    price = np.array(levels[:WEEKS])
    shop = _Shop(
        rng=rng,
        weeks=pd.date_range("2023-01-02", periods=WEEKS, freq="7D"),
        price=np.log(price / 20),
        ads=rng.normal(0, 0.3, WEEKS),
        demand=rng.normal(0, 0.05, WEEKS),
        ad_effect=[math.log(1 + rng.uniform(0.08, 0.25)) / math.log(2)],
        # A column that matters to nothing, so that an extra column is not itself a clue.
        extra={"emails_sent": np.round(1000 * np.exp(rng.normal(0, 0.2, WEEKS)))},
    )
    total = sum(shop.ad_effect)
    trap.set(shop)
    if trap.expected == "no_claim":
        truth = None
    else:
        truth = 2**total - 1 if trap.expected == "effect" else 0.0

    price_effect = rng.uniform(-2, -1)
    units = np.round(500 * np.exp(shop.demand + price_effect * shop.price + shop.ad_lift()))
    frame = pd.DataFrame(
        {
            "week": shop.weeks.strftime("%Y-%m-%d"),
            "price": price,
            "ad_spend": np.round(400 * np.exp(shop.ads), 2),
            **{name: np.round(column) for name, column in shop.extra.items()},
            "units_sold": units,
        }
    )
    frame["revenue"] = (frame["price"] * frame["units_sold"]).round(2)
    return World(name, seed, frame, trap.expected, truth)
