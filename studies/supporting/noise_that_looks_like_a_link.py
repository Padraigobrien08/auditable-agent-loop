"""
How often does each test see a link between two columns of pure noise? A good one: 5% and 1%.

    python3 -m studies.supporting.noise_that_looks_like_a_link
"""

from __future__ import annotations

import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from analyst.patterns import _correlation, _leftover, _months, _smooth_terms, link

MONTHS, TABLES = 264, 1000
_SHORTEST_SLIDE = 24


def _noise(rng: np.random.Generator, stays: float) -> np.ndarray:
    out = np.zeros(MONTHS + 200)
    for i, shock in enumerate(rng.normal(0, 1, len(out) - 1), 1):
        out[i] = stays * out[i - 1] + shock
    return out[200:]


def one(args: tuple[int, float]) -> list[bool]:
    seed, stays = args
    rng = np.random.default_rng([11, seed, MONTHS])
    index = pd.period_range("2000-01", periods=MONTHS, freq="M").astype(str)
    table = pd.DataFrame({"a": _noise(rng, stays), "b": _noise(rng, stays)}, index=index)
    terms = _smooth_terms(_months(table))
    x, y = (_leftover(table[c].to_numpy(), terms) for c in ("a", "b"))
    seen = abs(_correlation(x, y))
    slides = range(_SHORTEST_SLIDE, MONTHS - _SHORTEST_SLIDE + 1)
    slid = (1 + sum(abs(_correlation(np.roll(x, s), y)) >= seen for s in slides)) / (1 + len(slides))
    plain = seen * math.sqrt(MONTHS)
    p = link(table, "a", "b", 0).p
    return [plain > 1.96, plain > 2.576, slid < 0.05, slid < 0.01, p < 0.05, p < 0.01]


def main() -> None:
    columns = pd.MultiIndex.from_product([["plain correlation", "sliding", "used by the app"], ["5%", "1%"]])
    rows = {}
    with ProcessPoolExecutor(6) as pool:
        for stays in (0.0, 0.7, 0.9, 0.97):
            results = list(pool.map(one, [(s, stays) for s in range(TABLES)], chunksize=25))
            rows[stays] = 100 * np.mean(results, axis=0)
    print(f"Fooled, % of {TABLES} noise tables of {MONTHS} months. Rows: how much of a month carries over.")
    print(pd.DataFrame(rows, index=columns).T.round(1).to_string())


if __name__ == "__main__":
    main()
