"""
Does any single experiment help on the climate data? Tries every one the agent could choose first.

    python3 -m studies.supporting.anything_to_find
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pandas as pd

from analyst.regression import LONGEST_DELAY, TIME, Change, Every, Regression, Spec

_DATA = Path(__file__).parents[2] / "demo" / "datasets" / "climate.csv"
_EXPLORED = 528


def every_change(columns: tuple[str, ...], every: Every = "month") -> Iterator[Change]:
    for i, column in enumerate(columns):
        yield from (Change("delay", column, delay=d) for d in range(1, LONGEST_DELAY + 1))
        yield Change("curve", column)
        yield from (Change("together", column, by) for by in columns[i + 1 :])
        yield from (Change("split", column, by) for by in (TIME[every], *columns) if by != column)


def main() -> None:
    frame = pd.read_csv(_DATA, index_col="month")
    columns = tuple(c for c in frame if c != "temperature")
    regression, plain = Regression(frame, "temperature", _EXPLORED), Spec(columns)
    tried = [(change, regression.compare(plain, plain.plus(change))) for change in every_change(columns)]
    kept = [(change, verdict) for change, verdict in tried if verdict.better]
    print(f"{len(tried)} possible first experiments, {len(kept)} kept")
    for change, verdict in sorted(kept or tried, key=lambda t: t[1].p)[:5]:
        print(f"  {change.kind} {change.column} {change.by} {change.delay or ''} p={verdict.p:.3f} "
              f"miss {verdict.before:.4f} to {verdict.after:.4f}")


if __name__ == "__main__":
    main()
