"""
Grade the scripts on generated shops. Free: no model is called.

    python3 -m studies.agent_vs_script.run_scripts --seeds 30 --out <file.json>

Seeds start at 0, which are for building and debugging. Seeds from 1000 are kept for the study.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from .score import grade
from .scripts import SCRIPTS
from .worlds import TRAPS, build


def _one(job: tuple[str, int]) -> list[dict]:
    world = build(*job)
    rows = []
    for name, script in SCRIPTS.items():
        answer = script(world.frame)
        rows.append(
            {"world": world.name, "seed": world.seed, "truth": world.truth, "who": name,
             "grade": grade(world, answer), **asdict(answer)}
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-seed", type=int, default=0)
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    jobs = [(name, seed) for name in TRAPS for seed in range(args.first_seed, args.first_seed + args.seeds)]
    with ProcessPoolExecutor(max_workers=6) as pool:
        rows = [row for result in pool.map(_one, jobs, chunksize=4) for row in result]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    table = pd.DataFrame(rows)
    for outcome in ("right", "misleading"):
        share = (table["grade"] == outcome).groupby([table["world"], table["who"]]).mean().unstack()
        share = share.loc[list(TRAPS), list(SCRIPTS)]
        share.loc["AVERAGE"] = share.mean()
        print(f"\n{outcome}, % of shops\n{(100 * share).round().astype(int).to_string()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
