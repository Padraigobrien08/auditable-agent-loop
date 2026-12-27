"""
Can an agent that makes its own columns fool the bar, and what can such a column find?

Two stand-ins for a gullible agent make columns from made-up months where there is nothing to find. One
looks at the worst year and makes columns that fit it. The other is worse than any real agent could be: it
tries 300 limits in secret and only submits the one that fits the misses best. Then a real effect that
needs two limits at once is planted, for the right column and for code's full search to find.

    python3 -m studies.supporting.made_up_columns
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from analyst.explore import _SHARE, MOST_TRIES
from analyst.regression import Regression, Spec
from studies.supporting.changes_kept_by_luck import EXPLORED, _table

TABLES = 150
PLAIN = Spec(("a", "b", "c"))
_BARS = _SHARE / np.arange(1, MOST_TRIES + 1) / sum(1 / k for k in range(1, MOST_TRIES + 1))


def _box(frame: pd.DataFrame, limits: dict[str, tuple[float, float]]) -> np.ndarray:
    return np.all([frame[c].between(*ends) for c, ends in limits.items()], axis=0).astype(float)


def _fits_worst_year(rng: np.random.Generator, frame: pd.DataFrame, misses: pd.Series) -> np.ndarray:
    years = misses.groupby(misses.index.str[:4]).mean().abs().sort_values(ascending=False)
    rows = frame[frame.index.str.startswith(years.index[rng.integers(3)])]
    chosen = rng.choice(["a", "b", "c"], size=rng.integers(1, 3), replace=False)
    return _box(frame, {c: (rows[c].min(), rows[c].max()) for c in chosen})


def _best_of_many(rng: np.random.Generator, frame: pd.DataFrame, misses: pd.Series) -> np.ndarray:
    def fit(values: np.ndarray) -> float:
        inside = misses[values[:EXPLORED] == 1]
        return abs(inside.mean()) * np.sqrt(len(inside)) if len(inside) >= 10 else 0.0

    boxes = [
        _box(frame, {c: tuple(np.sort(rng.normal(size=2) * 1.5)) for c in rng.choice(["a", "b", "c"], size=2, replace=False)})
        for _ in range(300)
    ]
    return max(boxes, key=fit)


def _chase(job: tuple[int, str]) -> dict[str, object]:
    seed, name = job
    make = {"fits the worst year": _fits_worst_year, "best of 300 in secret": _best_of_many}[name]
    rng, frame, spec = np.random.default_rng([77, seed]), _table(seed, None), PLAIN
    regression = Regression(frame, "y", EXPLORED)
    for k, bar in enumerate(_BARS):
        values = make(rng, frame, regression.misses(spec))
        if not 10 <= values[:EXPLORED].sum() <= EXPLORED - 10:
            continue
        frame = frame.assign(**{f"made_{k}": values})
        regression = regression.on(frame)
        after = Spec((*spec.columns, f"made_{k}"))
        if regression.compare(spec, after).p < bar:
            spec = after
    made = [c for c in spec.columns if c.startswith("made")]
    held = [regression.compare(spec.without(c), spec, held_back=True).p * len(made) < 0.05 for c in made]
    return {"agent": name, "kept a fluke": bool(made), "and it held up later": any(held)}


def _planted(seed: int) -> dict[str, object]:
    frame = _table(seed, None)
    storm = ((frame["a"] > 0.8) & (frame["b"] > 0.5)).astype(float)
    frame["y"] -= 1.0 * storm
    rough = ((frame["a"] > 0.5) & (frame["b"] > 0.2)).astype(float)
    _, searched = Regression(frame, "y", EXPLORED).best(PLAIN, _SHARE / 4)
    regression = Regression(frame.assign(storm=storm, rough=rough), "y", EXPLORED)
    row: dict[str, object] = {"full search finds something": bool(searched)}
    for name, column in (("the right limits", "storm"), ("rough limits", "rough")):
        p = regression.compare(PLAIN, Spec((*PLAIN.columns, column))).p
        row |= {f"{name}, 1st try": p < _BARS[0], f"{name}, 8th try": p < _BARS[7]}
    return row


def main() -> None:
    jobs = [(seed, name) for name in ("fits the worst year", "best of 300 in secret") for seed in range(TABLES)]
    with ProcessPoolExecutor(6) as pool:
        flukes = pd.DataFrame(pool.map(_chase, jobs, chunksize=5))
        found = pd.DataFrame(pool.map(_planted, range(TABLES), chunksize=5))
    print("Nothing to find, 12 tries on each table:")
    print((100 * flukes.groupby("agent").mean()).round(1).to_string())
    print("\nA planted effect that needs two limits at once is found in:")
    print((100 * found.mean()).round(1).to_string())


if __name__ == "__main__":
    main()
