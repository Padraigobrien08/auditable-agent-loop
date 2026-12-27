"""
Apply study 4's decision rules to saved runs.

    python3 -m studies.agents_on_patterns.analyse <folder>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .run_models import HIDDEN, NAMED
from .run_policies import show
from .tables import KINDS, build

#: The best rule that needs no AI, chosen on practice tables.
RIVAL = "allow_for_all"
_RESAMPLES = 10_000


def load(folder: Path) -> pd.DataFrame:
    rows = [json.loads(line) for f in sorted(folder.glob("*.jsonl")) for line in f.read_text("utf-8").splitlines()]
    table = pd.DataFrame(rows)
    # If the limit stopped the study early, only complete sets of the five kinds count.
    return table[table.groupby(["who", "seed"])["world"].transform("nunique") == len(KINDS)]


def difference(rows: pd.DataFrame, who: str, baseline: str) -> tuple[float, float, float]:
    """The gap in balanced score, with a 95% range, on the tables both were run on."""
    rng = np.random.default_rng(4)
    gaps = []
    for kind in KINDS:
        part = rows[rows["world"] == kind]
        good = part["false_links"] == 0 if kind == "common_cause" else part["right"]
        wide = good.astype(float).groupby([part["seed"], part["who"]]).first().unstack()[[who, baseline]].dropna()
        gap = (wide[who] - wide[baseline]).to_numpy()
        # Half the score comes from the tables with a false link, and half from the other four kinds.
        weight = 50 if kind == "common_cause" else 50 / (len(KINDS) - 1)
        picks = rng.integers(0, len(gap), (_RESAMPLES, len(gap)))
        gaps.append((weight * gap.mean(), weight * gap[picks].mean(axis=1)))
    spread = sum(resampled for _, resampled in gaps)
    low, high = np.percentile(spread, [2.5, 97.5])
    return float(sum(mean for mean, _ in gaps)), float(low), float(high)


def judgements(rows: pd.DataFrame) -> pd.DataFrame:
    """What the agents said of the third column, when asked about the planted pair."""
    found = []
    for row in rows[rows["who"].isin([NAMED, HIDDEN]) & (rows["world"] != "real")].itertuples():
        world = build(row.world, row.seed, hide_names=row.who == HIDDEN)
        labels = {role: world.table.columns[name].label for role, name in world.roles.items()}
        others = {c.label for c in world.table.columns.values()} - {labels["a"], labels["b"]}
        for step in row.steps:
            verdicts = step["result"].get("verdicts", {})
            if step["tool"] == "suspects" and set(verdicts) == others:
                found.append({"who": row.who, "world": row.world, "said": verdicts[labels["c"]]})
    table = pd.DataFrame(found, columns=["who", "world", "said"])
    return table.groupby(["who", "world", "said"]).size().unstack(fill_value=0)


def main() -> int:
    rows = load(Path(sys.argv[1]))
    show(rows)
    print("\nWhat they said of the third column, for the planted pair")
    print(judgements(rows).to_string())
    print("\nDifference in balanced score (95% range)")
    for who, baseline in ((NAMED, RIVAL), (NAMED, "code_only"), (NAMED, HIDDEN), ("ideal", NAMED)):
        gap, low, high = difference(rows, who, baseline)
        print(f"  {who} minus {baseline}: {gap:+.1f} ({low:+.1f} to {high:+.1f})")
    print(f"\nThe agents stay: {'yes' if difference(rows, NAMED, RIVAL)[1] > 0 else 'no'}")
    print(f"Column names matter: {'yes' if difference(rows, NAMED, HIDDEN)[1] > 0 else 'not shown'}")
    paid = rows[rows["who"].isin([NAMED, HIDDEN])]
    print("\n" + paid.groupby("who").agg(runs=("seed", "size"), cost=("cost_usd", "sum"), failed=("failed", "sum")).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
