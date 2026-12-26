"""
Which columns does code ask the model about, on study 2's practice shops? No model is called.

    python3 -m studies.supporting.what_gets_asked --out <file.json>
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from analyst import Dataset
from analyst.checks import StandardChecks
from analyst.workbench import Workbench
from studies.agent_on_top.shops import KINDS, build

SEEDS = range(30)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    seen, asked = Counter[str](), Counter[str]()
    for kind, spec in KINDS.items():
        for seed in SEEDS:
            bench = Workbench(Dataset(build(kind, seed).frame, "week"))
            linked = StandardChecks(bench, "units_sold", {"ad_spend": 1.0}).linked().data["columns"]
            sorts = {
                **dict.fromkeys(spec.results, "ads cause it"),
                **dict.fromkeys(spec.causes, "a separate cause"),
                "price": "price",
                "emails_sent": "unrelated",
            }
            for column, sort in sorts.items():
                seen[sort] += 1
                asked[sort] += column in linked
    report = {sort: {"columns": seen[sort], "asked_about": asked[sort]} for sort in seen}
    print(json.dumps(report, indent=1))
    if args.out:
        args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
