"""
What a script with no knowledge finds in the climate records, and whether links run one way.

Tests every pair at every delay up to a year, every column's high month, and every trend on the
earlier months, corrects for all of them, and checks the strongest of each on the later months.

    python3 -m studies.supporting.testing_everything
"""

from __future__ import annotations

import itertools
from concurrent.futures import ProcessPoolExecutor
from typing import Any

import pandas as pd

from analyst.patterns import Test, link, season, swing, trend

SPLIT = 528
_TESTS: dict[str, Any] = {"link": link, "season": season, "trend": trend}


def _halves() -> tuple[pd.DataFrame, pd.DataFrame]:
    table = pd.read_csv("demo/datasets/climate.csv", index_col="month")
    return table.iloc[:SPLIT], table.iloc[SPLIT:]


def one(idea: tuple[Any, ...]) -> tuple[tuple[Any, ...], Test]:
    return idea, _TESTS[idea[0]](_halves()[0], *idea[1:])


def main() -> None:
    early, late = _halves()
    ideas: list[tuple[Any, ...]] = [
        *(("link", a, b, delay) for a, b in itertools.permutations(early, 2) for delay in range(13)),
        *(("season", column, month) for column in early for month in range(1, 13)),
        *(("trend", column) for column in early),
    ]
    with ProcessPoolExecutor(6) as pool:
        results = list(pool.map(one, ideas, chunksize=10))
    best: dict[Any, tuple[tuple[Any, ...], Test]] = {}
    for idea, test in results:
        if test.outcome == "yes" and test.p * len(ideas) < 0.05:
            about = frozenset(idea[1:3]) if idea[0] == "link" else (idea[0], idea[1])
            if about not in best or test.p < best[about][1].p:
                best[about] = (idea, test)
    print(f"{len(ideas)} tests, {len(best)} left after correcting for all of them:")
    for idea, before in sorted(best.values(), key=lambda b: b[1].p):
        after: Test = _TESTS[idea[0]](late, *idea[1:])
        held = after.p * len(best) < 0.05 and after.size * before.size > 0
        print(f"  {'held up' if held else 'did not hold'}: {idea}")

    print("\nStrength of each link by which comes first (delay in months):")
    for a, b in (("el_nino", "pacific_pattern"), ("el_nino", "temperature")):
        for first, second in ((a, b), (b, a)):
            for name, part in (("early", early), ("late", late)):
                strength = {d: round(link(part, first, second, d).size / swing(part, second), 2) for d in (0, 1, 3, 6)}
                print(f"  {first} then {second}, {name}: {strength}")


if __name__ == "__main__":
    main()
