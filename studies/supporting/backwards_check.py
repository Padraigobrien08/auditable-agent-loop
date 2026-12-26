"""
How often does the backwards check raise a false alarm, and does it still catch the real thing?

    python3 -m studies.supporting.backwards_check --out <file.json>
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

import scripts.build_sales_dataset as demo
from analyst import Dataset, workbench
from studies.agent_vs_script.worlds import TRAPS, build

LEVELS = (0.95, 0.98, 0.99, 0.995)
SEEDS = range(100, 400)


def demo_shop(seed: int) -> pd.DataFrame:
    frame = pd.DataFrame(demo.build_rows(seed))
    return frame.apply(lambda c: c if c.name == "week" else pd.to_numeric(c))


def _alarms(job: tuple[str, int]) -> list[bool]:
    kind, seed = job
    data = Dataset(demo_shop(seed) if kind == "demo" else build(kind, seed).frame, "week")
    fired = []
    for level in LEVELS:
        workbench._BACKWARDS_LEVEL = level
        bench = workbench.Workbench(data)
        others = bench.columns_to_allow_for("units_sold", ["ad_spend"])
        bench.fit("units_sold", ["ad_spend", *others], True, True, {"ad_spend": [0, 1, 2]})
        fired.append(bench.challenge("m1", "ad_spend", "reverse").data["clear_sign_of_reverse"])
    return fired


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report: dict = {"shops_of_each_kind": len(SEEDS), "levels": LEVELS, "alarms_percent": {}}
    with ProcessPoolExecutor(max_workers=6) as pool:
        for kind in [*TRAPS, "demo"]:
            fired = pd.DataFrame(pool.map(_alarms, [(kind, s) for s in SEEDS], chunksize=20))
            report["alarms_percent"][kind] = [round(100 * float(x), 1) for x in fired.mean()]
    false_alarms = pd.DataFrame({k: v for k, v in report["alarms_percent"].items() if k != "reverse"})
    report["false_alarms_average_percent"] = [round(float(x), 1) for x in false_alarms.mean(axis=1)]
    print(json.dumps(report, indent=1))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
