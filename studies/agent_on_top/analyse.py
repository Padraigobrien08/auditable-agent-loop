"""
Apply study 2's decision rules to saved answers.

    python3 -m studies.agent_on_top.analyse <folder>
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from studies.agent_vs_script.analyse import difference, load

from .run_models import HIDDEN, NAMED
from .shops import KINDS

FLOOR = "code_only"
#: The agent must be this much more often right than code alone...
MARGIN = 0.10
#: ...and mislead at most this much more often.
MISLEADING_ALLOWED = 0.05


def agent_keeps_its_say(rows: pd.DataFrame) -> bool:
    gap, low, _ = difference(rows, NAMED, baseline=FLOOR)
    return gap >= MARGIN and low > 0 and difference(rows, NAMED, "misleading", FLOOR)[0] <= MISLEADING_ALLOWED


def names_matter(rows: pd.DataFrame) -> bool:
    """Compared on the shops that were run both ways."""
    return difference(rows, NAMED, baseline=HIDDEN)[1] > 0


def main() -> int:
    rows = load(Path(sys.argv[1]))
    for outcome in ("right", "unhelpful", "misleading"):
        share = (rows["grade"] == outcome).groupby([rows["world"], rows["who"]]).mean().unstack()
        share = share.loc[list(KINDS)]
        share.loc["AVERAGE"] = share.mean()
        print(f"\n{outcome}, % of shops\n{(100 * share).round().astype(int).to_string()}")
    print("\nDifferences in points (95% range)")
    for who, baseline in ((NAMED, FLOOR), (NAMED, HIDDEN), ("ideal", NAMED)):
        for outcome in ("right", "misleading"):
            gap, low, high = (100 * x for x in difference(rows, who, outcome, baseline))
            print(f"  {who} minus {baseline}, {outcome}: {gap:+.1f} ({low:+.1f} to {high:+.1f})")
    print(f"\nThe agent keeps its say in the answer: {'yes' if agent_keeps_its_say(rows) else 'no'}")
    print(f"Column names matter: {'yes' if names_matter(rows) else 'not shown'}")
    paid = rows[rows["who"].isin([NAMED, HIDDEN])]
    print("\n" + paid.groupby("who").agg(runs=("seed", "size"), cost=("cost_usd", "sum"), failed=("failed", "sum")).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
