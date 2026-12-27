"""
How often does the order test name a leader when there is none, or name the wrong one?

    python3 -m studies.supporting.which_comes_first
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from analyst.patterns import order

TABLES = 500


def _smooth(rng: np.random.Generator, months: int, stays: float) -> np.ndarray:
    out = np.zeros(months + 200)
    for i, shock in enumerate(rng.normal(0, 1, len(out) - 1), 1):
        out[i] = stays * out[i - 1] + shock
    return out[200:] / out[200:].std()


def one(args: tuple[int, int, float, int]) -> tuple[bool, bool]:
    """The second column is the first, some months later, plus as much noise again."""
    seed, months, stays, delay = args
    rng = np.random.default_rng([13, seed, months])
    source = _smooth(rng, months + 20, stays)
    index = pd.period_range("1980-01", periods=months, freq="M").astype(str)
    second = source[20 - delay : months + 20 - delay] + _smooth(rng, months, stays)
    test = order(pd.DataFrame({"first": source[20:], "second": second}, index=index), "first", "second")
    return test.p < 0.05 and test.size > 0, test.p < 0.05 and test.size < 0


def main() -> None:
    rows = {}
    with ProcessPoolExecutor(6) as pool:
        for months in (264, 528):
            for stays in (0.7, 0.9, 0.95):
                for delay in (0, 1, 3):
                    named = list(pool.map(one, [(s, months, stays, delay) for s in range(TABLES)], chunksize=25))
                    first, second = 100 * np.mean(named, axis=0)
                    rows[(months, stays, delay)] = {"first leads": first, "second leads": second}
    print(f"% of {TABLES} tables where a leader was named. At delay 0 there is none; otherwise it is the first.")
    print(pd.DataFrame(rows).T.rename_axis(["months", "carry-over", "delay"]).round(1).to_string())


if __name__ == "__main__":
    main()
