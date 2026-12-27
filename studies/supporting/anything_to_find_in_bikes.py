"""
Is there anything deeper than a plain regression to find in the hourly bike rides?

Tries every single experiment, keeps the one that predicts best, and tries them all again. Reads only
the first two thirds of the days, so the rest stays unseen for a real test.

    python3 -m studies.supporting.anything_to_find_in_bikes
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from analyst.patterns import IdeaError
from analyst.regression import Regression, Spec

from .anything_to_find import every_change

_DATA = Path(__file__).parents[2] / "demo" / "datasets" / "bikes.csv"
_EXPLORED = 487 * 24
_YES_OR_NO = ("workday", "wet")
_DELAYS = (1, 2, 3, 6)
_ROUNDS = 4


def main() -> None:
    frame = pd.read_csv(_DATA, index_col="hour", nrows=_EXPLORED)
    columns = tuple(c for c in frame if c != "rides")
    regression, spec = Regression(frame, "rides", _EXPLORED, "hour"), Spec(columns)
    start = regression.compare(Spec(()), spec)
    print(f"{frame.index[0]} to {frame.index[-1]}, average {frame['rides'].mean():.0f} rides an hour")
    print(f"typical miss {start.before:.1f} from hour and month alone, {start.after:.1f} with the plain regression")
    for number in range(1, _ROUNDS + 1):
        tried = []
        for change in every_change(columns, "hour"):
            if change.kind == "curve" and change.column in _YES_OR_NO or change.kind == "delay" and change.delay not in _DELAYS:
                continue
            try:
                tried.append((change, regression.compare(spec, spec.plus(change))))
            except IdeaError:
                continue
        kept = sorted(((c, v) for c, v in tried if v.better), key=lambda t: t[1].after)
        print(f"round {number}: {len(kept)} of {len(tried)} pass", flush=True)
        for change, verdict in kept[:8]:
            print(f"  {change.kind} {change.column} {change.by or change.delay or ''}: "
                  f"p={verdict.p:.5f}, {verdict.before:.1f} to {verdict.after:.1f}")
        if not kept:
            break
        spec = spec.plus(kept[0][0])


if __name__ == "__main__":
    main()
