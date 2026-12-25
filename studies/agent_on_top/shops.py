"""
Generated shops where the numbers alone cannot say which columns to allow for.

Each has a column that moves with ads. In some shops ads cause it, so allowing for it hides what ads
do. In others it is a cause in its own right, so leaving it out credits ads with its work. The two
look alike in the data. Only the column's name tells them apart, so every shop can also be built with
the names hidden.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from studies.agent_vs_script.worlds import WEEKS, World

#: Typical size of each column, so the values look like what the name says.
_RESULTS = {"web_visits": 9000, "brand_searches": 1200, "phone_enquiries": 300}
_CAUSES = {"competitor_price": 22, "temperature": 15, "tourist_arrivals": 3000}


@dataclass(frozen=True)
class Kind:
    description: str
    #: Columns the ads cause. The right model leaves these out.
    results: tuple[str, ...] = ()
    #: Columns that raise both ads and sales. The right model keeps these.
    causes: tuple[str, ...] = ()
    ads_work: bool = True


KINDS: dict[str, Kind] = {
    "web_visits": Kind("Ads work by bringing web visits.", results=("web_visits",)),
    "brand_searches": Kind("Ads work by making people search for the shop.", results=("brand_searches",)),
    "phone_enquiries": Kind("Ads work by making people call.", results=("phone_enquiries",)),
    "competitor_price": Kind("The shop advertises more when a rival is dear.", causes=("competitor_price",)),
    "temperature": Kind("Warm weeks sell more and get more ads.", causes=("temperature",)),
    "tourists_no_effect": Kind(
        "Tourists raise sales and ads. Ads do nothing.", causes=("tourist_arrivals",), ads_work=False
    ),
    "both": Kind("One column of each sort.", results=("web_visits",), causes=("competitor_price",)),
    "neither": Kind("Only a column that matters to nothing."),
}


def hidden_names(kind: str) -> dict[str, str]:
    """Meaningless names for every column that is not price, ads or sales."""
    columns = sorted([*KINDS[kind].results, *KINDS[kind].causes, "emails_sent"])
    return {column: f"metric_{letter}" for column, letter in zip(columns, "abc", strict=False)}


def build(kind: str, seed: int, *, hide_names: bool = False) -> World:
    spec = KINDS[kind]
    rng = np.random.default_rng([100 + list(KINDS).index(kind), seed])
    levels: list[float] = []
    while len(levels) < WEEKS:
        levels += [float(rng.choice([18, 19, 20, 21, 22, 23]))] * int(rng.integers(4, 9))
    price = np.array(levels[:WEEKS])
    ads = rng.normal(0, 0.3, WEEKS)
    demand = rng.normal(0, 0.05, WEEKS) + rng.uniform(-2, -1) * np.log(price / 20)
    extra = {"emails_sent": np.round(1000 * np.exp(rng.normal(0, 0.2, WEEKS)))}

    for name in spec.causes:
        # Lasts for a few weeks at a time, like weather or a rival's pricing.
        level = np.zeros(WEEKS)
        for i in range(1, WEEKS):
            level[i] = 0.6 * level[i - 1] + rng.normal(0, 0.12)
        ads += rng.uniform(1.5, 2.5) * level
        demand += rng.uniform(0.7, 1.2) * level
        extra[name] = np.round(_CAUSES[name] * np.exp(level), 1)

    truth = float(rng.uniform(0.08, 0.25)) if spec.ads_work else 0.0
    lift = math.log(1 + truth) / math.log(2) * ads
    for name in spec.results:
        lift += rng.normal(0, 0.06, WEEKS)
        extra[name] = np.round(_RESULTS[name] * np.exp(lift))

    frame = pd.DataFrame(
        {
            "week": pd.date_range("2023-01-02", periods=WEEKS, freq="7D").strftime("%Y-%m-%d"),
            "price": price,
            "ad_spend": np.round(400 * np.exp(ads), 2),
            **dict(sorted(extra.items())),
            "units_sold": np.round(500 * np.exp(demand + lift)),
        }
    )
    frame["revenue"] = (frame["price"] * frame["units_sold"]).round(2)
    if hide_names:
        frame = frame.rename(columns=hidden_names(kind))
    return World(kind, seed, frame, "effect" if spec.ads_work else "no_effect", truth)
