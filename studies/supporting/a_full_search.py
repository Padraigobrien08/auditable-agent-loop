"""
When code tries every experiment, does it find a planted effect, and does it make any up?

The same made-up months as ``changes_kept_by_luck``. Each table is searched up to four times over, as in
``analyst.explain``. The planted column to look for is ``a``; nothing is ever planted in ``c``.

    python3 -m studies.supporting.a_full_search
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from analyst.explain import MOST_EXPERIMENTS
from analyst.regression import Regression, Spec
from studies.supporting.changes_kept_by_luck import CHANGES, EXPLORED, TABLES, _table


def _one(job: tuple[int, str | None]) -> dict[str, object]:
    seed, real = job
    table, spec = Regression(_table(seed, real), "y", EXPLORED), Spec(("a", "b", "c"))
    for _ in range(MOST_EXPERIMENTS):
        _, clear = table.best(spec)
        if not clear:
            break
        spec = spec.plus(clear[0][0])
    kinds = [(c.kind, "a" in (c.column, c.by)) for c in spec.changes]
    return {
        "planted": real or "nothing",
        "found the planted one": real is not None and table.standard(CHANGES[real]) in map(table.standard, spec.changes),
        "found something in a": any(in_a for _, in_a in kinds),
        "kept something about c": any("c" in (c.column, c.by) for c in spec.changes),
        "changes kept": len(kinds),
    }


def main() -> None:
    jobs = [(seed, real) for real in (None, *CHANGES) for seed in range(TABLES)]
    with ProcessPoolExecutor(6) as pool:
        table = pd.DataFrame(pool.map(_one, jobs, chunksize=10))
    shares = table.groupby("planted", sort=False).mean()
    shares.iloc[:, :3] *= 100
    print(shares.round(1).to_string())


if __name__ == "__main__":
    main()
