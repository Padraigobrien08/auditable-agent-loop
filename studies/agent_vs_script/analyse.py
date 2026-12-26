"""
Apply the study's decision rule to saved answers.

    python3 -m studies.agent_vs_script.analyse <folder>
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .worlds import TRAPS

BASELINE = "big_model_checked"
MARGIN = 0.05
_RESAMPLES = 10_000


def load(folder: Path) -> pd.DataFrame:
    return pd.concat(
        [pd.read_json(path, lines=True) for path in sorted(folder.glob("*.jsonl"))], ignore_index=True
    )


def difference(
    rows: pd.DataFrame, who: str, outcome: str = "right", baseline: str = BASELINE
) -> tuple[float, float, float]:
    """``who`` minus the baseline, averaged over the kinds, with a 95% range.

    Paired: both answered the same shops. Shops are resampled within each kind.
    """
    hit = rows.assign(hit=(rows["grade"] == outcome).astype(float))
    wide = hit.pivot(index=["world", "seed"], columns="who", values="hit")
    gaps = (wide[who] - wide[baseline]).dropna()
    rng = np.random.default_rng(0)
    means, resampled = [], []
    for _, gap in gaps.groupby("world"):
        values = gap.to_numpy()
        means.append(values.mean())
        resampled.append(rng.choice(values, (_RESAMPLES, len(values))).mean(axis=1))
    low, high = np.percentile(np.mean(resampled, axis=0), [2.5, 97.5])
    return float(np.mean(means)), float(low), float(high)


def agent_chooses(rows: pd.DataFrame, who: str = "agent") -> bool:
    """The decision rule."""
    gap, low, _ = difference(rows, who)
    return gap >= MARGIN and low > 0 and difference(rows, who, "misleading")[0] <= 0


def main() -> int:
    rows = load(Path(sys.argv[1]))
    for outcome in ("right", "unhelpful", "misleading"):
        share = (rows["grade"] == outcome).groupby([rows["world"], rows["who"]]).mean().unstack()
        share = share.loc[list(TRAPS)]
        share.loc["AVERAGE"] = share.mean()
        print(f"\n{outcome}, % of shops\n{(100 * share).round().astype(int).to_string()}")
    print(f"\nCompared with {BASELINE}, in points (95% range)")
    for who in sorted(set(rows["who"]) - {BASELINE}):
        for outcome in ("right", "misleading"):
            gap, low, high = (100 * x for x in difference(rows, who, outcome))
            print(f"  {who:15} {outcome:11} {gap:+6.1f}  ({low:+.1f} to {high:+.1f})")
    print(f"\nThe agent chooses the experiments: {'yes' if agent_chooses(rows) else 'no'}")
    if "cost_usd" in rows:
        print("\nCost and failed runs\n" + rows.groupby("who").agg(cost=("cost_usd", "sum"), failed=("failed", "sum")).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
