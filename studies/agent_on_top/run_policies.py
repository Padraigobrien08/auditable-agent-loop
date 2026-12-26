"""
Grade the fixed behaviours. Free: no model is called.

    python3 -m studies.agent_on_top.run_policies --first-seed 0 --seeds 30 --out <file.jsonl>
    python3 -m studies.agent_on_top.run_policies --shops study-1 --seeds 30 --out <file.jsonl>

Seeds below 1000 are for practice.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from studies.agent_vs_script import worlds
from studies.agent_vs_script.score import grade

from . import shops
from .policies import POLICIES


def _one(job: tuple[str, str, int]) -> list[dict]:
    source, kind, seed = job
    if source == "study-1":
        world = worlds.build(kind, seed)
        results = ["store_visits"] if kind == "visits" else []
    else:
        world, results = shops.build(kind, seed), list(shops.KINDS[kind].results)
    rows = []
    for name, policy in POLICIES.items():
        answer = policy(world.frame, results)
        rows.append(
            {"world": kind, "seed": seed, "truth": world.truth, "who": name,
             "grade": grade(world, answer), **asdict(answer)}
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shops", choices=["study-1", "study-2"], default="study-2")
    parser.add_argument("--first-seed", type=int, default=0)
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    kinds = list(worlds.TRAPS if args.shops == "study-1" else shops.KINDS)
    seeds = range(args.first_seed, args.first_seed + args.seeds)
    with ProcessPoolExecutor(max_workers=6) as pool:
        jobs = [(args.shops, kind, seed) for kind in kinds for seed in seeds]
        rows = [row for result in pool.map(_one, jobs, chunksize=4) for row in result]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    table = pd.DataFrame(rows)
    for outcome in ("right", "misleading"):
        share = (table["grade"] == outcome).groupby([table["world"], table["who"]]).mean().unstack()
        share = share.loc[kinds, list(POLICIES)]
        share.loc["AVERAGE"] = share.mean()
        print(f"\n{outcome}, % of shops\n{(100 * share).round().astype(int).to_string()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
