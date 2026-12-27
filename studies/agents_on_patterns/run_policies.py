"""
Grade the fixed ways of judging. Free: no model is called.

    python3 -m studies.agents_on_patterns.run_policies --first-seed 0 --seeds 16 --out <file.jsonl>
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd

from analyst import Budget, find_insights

from .policies import POLICIES, as_model
from .score import grade
from .tables import KINDS, build


def _one(job: tuple[str, int]) -> list[dict[str, Any]]:
    world = build(*job)
    rows = []
    for name, judge in POLICIES.items():
        report = list(find_insights(world.table, Budget(), as_model(world, judge)))[-1].report
        assert report is not None
        rows.append({
            "world": world.kind, "seed": world.seed, "delayed": world.delayed, "who": name,
            **asdict(grade(world, report)),
        })
    return rows


def balance(rows: pd.DataFrame) -> pd.Series:
    """
    Halfway between how often a false link is kept out and how often real ones are all kept.

    Reporting everything scores 50, and so does reporting nothing, however many false links we planted.
    """
    planted = rows["world"] == "common_cause"
    kept_out = (rows[planted]["false_links"] == 0).groupby(rows["who"]).mean()
    kept_in = (rows[~planted]["right"]).groupby(rows["who"]).mean()
    return 50 * (kept_out + kept_in)


def show(rows: pd.DataFrame) -> None:
    print("Balanced score out of 100. Overall, then same month, then with delays:")
    parts = {"overall": rows, "same month": rows[~rows["delayed"]], "with delays": rows[rows["delayed"]]}
    print(pd.DataFrame({name: balance(part) for name, part in parts.items()}).round(1).T.to_string())
    for measure, title in (("right", "right, % of tables"), ("false_links", "false links reported, per 100 tables"),
                           ("lost_links", "real links missed, per 100 tables")):
        for delayed, part in rows.groupby("delayed"):
            table = part.groupby(["world", "who"])[measure].mean().unstack().reindex(list(KINDS))
            table.loc["AVERAGE"] = table.mean()
            print(f"\n{title}, {'with delays' if delayed else 'same month'}\n{(100 * table).round().astype(int).to_string()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-seed", type=int, required=True)
    parser.add_argument("--seeds", type=int, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    jobs = [(kind, seed) for kind in KINDS for seed in range(args.first_seed, args.first_seed + args.seeds)]
    with ProcessPoolExecutor(6) as pool:
        rows = [row for result in pool.map(_one, jobs) for row in result]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    show(pd.DataFrame(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
