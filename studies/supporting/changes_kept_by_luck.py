"""
How often does the regression keep a change that is only luck, and how often does it find a real one?

Made-up months where the target follows two of three columns, or follows one with a delay, only in
some months, and so on. All of them carry over from month to month, as climate records do.

    python3 -m studies.supporting.changes_kept_by_luck
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from analyst.regression import TIME_OF_YEAR, Change, Regression, Spec

MONTHS, EXPLORED, TABLES = 792, 528, 150
CHANGES = {
    "delay": Change("delay", "a", delay=3), "curve": Change("curve", "a"),
    "together": Change("together", "a", "b"), "split by column": Change("split", "a", "b"),
    "split by time of year": Change("split", "a", TIME_OF_YEAR),
}


def _smooth(rng: np.random.Generator, stays: float) -> np.ndarray:
    out = np.zeros(MONTHS)
    for i in range(1, MONTHS):
        out[i] = stays * out[i - 1] + rng.normal()
    return out / out.std()


def _table(seed: int, real: str | None) -> pd.DataFrame:
    rng = np.random.default_rng([500, seed])
    index = pd.period_range("1960-01", periods=MONTHS, freq="M")
    a, b, c = (_smooth(rng, 0.9) for _ in range(3))
    cool = np.isin(index.month, (11, 12, 1, 2, 3, 4))
    extra = {
        None: 0.5 * a, "delay": 0.5 * np.roll(a, 3), "curve": 0.5 * a + 0.25 * a**2, "together": 0.5 * a + 0.35 * a * b,
        "split by column": np.where(b > np.median(b), 0.8, 0.2) * a, "split by time of year": np.where(cool, 0.8, 0.2) * a,
    }[real]
    y = extra + 0.5 * b + 0.8 * _smooth(rng, 0.7)
    return pd.DataFrame({"y": y, "a": a, "b": b, "c": c}, index=index.astype(str))


def _one(job: tuple[int, str | None]) -> list[tuple[str, str | None, bool, bool]]:
    seed, real = job
    table, plain = Regression(_table(seed, real), "y", EXPLORED), Spec(("a", "b", "c"))
    tried = CHANGES if real is None else {real: CHANGES[real]}
    return [
        (name, real, table.compare(plain, plain.plus(c)).better, table.compare(plain, plain.plus(c), held_back=True).better)
        for name, c in tried.items()
    ]


def main() -> None:
    jobs = [(seed, real) for real in (None, *CHANGES) for seed in range(TABLES)]
    with ProcessPoolExecutor(6) as pool:
        rows = [row for result in pool.map(_one, jobs, chunksize=10) for row in result]
    table = pd.DataFrame(rows, columns=["change", "real", "kept", "held_up"])
    table["real"] = table["real"].notna()
    print((100 * table.groupby(["real", "change"])[["kept", "held_up"]].mean()).round(1).to_string())


if __name__ == "__main__":
    main()
