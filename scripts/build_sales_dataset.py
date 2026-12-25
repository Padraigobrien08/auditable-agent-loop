"""
Generate the shop sales dataset for the what-if simulator, with known true effects.

Each week has a price, an ad spend, units sold and revenue. The true effects are the constants
below, so an estimate made from the CSV can be scored against them. The simulator must never
read this file: it only sees the CSV.

One link misleads on purpose. December raises sales, and the shop also advertises more in
December, so a model that ignores the season credits ads with December's sales. Price changes
ignore the season, so the price effect can be recovered fairly.

    python3 scripts/build_sales_dataset.py

Writes ``demo/datasets/shop_sales.csv``. See
``docs/decisions/2026-12-25-what-if-simulator.md`` (section 4, step 1).
"""

from __future__ import annotations

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT = REPO_ROOT / "demo" / "datasets" / "shop_sales.csv"

SEED = 20261225
START = date(2023, 1, 2)
WEEKS = 156

FIELDS = ("week", "price", "ad_spend", "units_sold", "revenue")

#: The true effects. Each one multiplies units sold.
UNITS_IF_PRICE_UP_10_PERCENT = 0.85
UNITS_IF_ADS_DOUBLE = 1.08
UNITS_IN_DECEMBER = 1.60

#: The same two effects as elasticities, which is what a log-log regression estimates.
PRICE_ELASTICITY = math.log(UNITS_IF_PRICE_UP_10_PERCENT) / math.log(1.10)
AD_ELASTICITY = math.log(UNITS_IF_ADS_DOUBLE) / math.log(2)

#: Not an effect on sales. This is the shop's own habit, and it is what makes ads misleading.
ADS_IN_DECEMBER = 2.5

BASE_PRICE = 20.0
BASE_ADS = 400.0
BASE_UNITS = 500.0
PRICE_POINTS = (18.0, 19.0, 20.0, 21.0, 22.0, 23.0)
ADS_NOISE = 0.25
UNITS_NOISE = 0.05


def build_rows(seed: int = SEED) -> list[dict[str, object]]:
    rng = random.Random(seed)
    rows: list[dict[str, object]] = []
    price = BASE_PRICE
    weeks_until_price_change = 0

    for i in range(WEEKS):
        week = START + timedelta(weeks=i)
        december = week.month == 12

        if weeks_until_price_change == 0:
            price = rng.choice([p for p in PRICE_POINTS if p != price])
            weeks_until_price_change = rng.randint(4, 8)
        weeks_until_price_change -= 1

        ads = BASE_ADS * math.exp(rng.gauss(0, ADS_NOISE))
        if december:
            ads *= ADS_IN_DECEMBER
        ads = round(ads, 2)

        expected = BASE_UNITS
        expected *= (price / BASE_PRICE) ** PRICE_ELASTICITY
        expected *= (ads / BASE_ADS) ** AD_ELASTICITY
        if december:
            expected *= UNITS_IN_DECEMBER
        units = round(expected * math.exp(rng.gauss(0, UNITS_NOISE)))

        rows.append(
            {
                "week": week.isoformat(),
                "price": f"{price:.2f}",
                "ad_spend": f"{ads:.2f}",
                "units_sold": units,
                "revenue": f"{price * units:.2f}",
            }
        )
    return rows


def main() -> int:
    rows = build_rows()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(FIELDS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {OUTPUT.relative_to(REPO_ROOT)} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
