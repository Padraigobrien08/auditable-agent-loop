"""
Did the agent write that ads cause a column, in shops where it did not act on that?

A keyword count over the doubts of study 2's runs, so it is rough. It counts a run when one doubt
names the column and also says that ads cause it, work through it, or are hidden by it.

    python3 -m studies.supporting.said_but_not_done data/evaluation/agent_on_top/study-2 --out <file.json>
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from studies.agent_on_top.run_models import HIDDEN, NAMED
from studies.agent_on_top.shops import KINDS, hidden_names

_CAUSED = re.compile(
    r"caused by|affected by|driven by|result of|response to|through|path|mediat|channel|downstream"
    r"|hid(?:e|es|den|ing)|absorb|mask|soak|part of (?:the |how )?(?:ad|the effect)|create"
)


def says_ads_cause(doubts: list[str], column: str) -> bool:
    name = column.replace("_", "[ _]").rstrip("s")
    return any(re.search(name, d.lower()) and _CAUSED.search(d.lower()) for d in doubts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report: dict = {}
    quotes: dict = {}
    for who in (NAMED, HIDDEN):
        rows = [json.loads(line) for line in (args.folder / f"model-{who}.jsonl").open(encoding="utf-8")]
        for kind, spec in KINDS.items():
            shown = hidden_names(kind) if who == HIDDEN else {}
            for sort, columns in (("ads cause it", spec.results), ("a cause in its own right", spec.causes)):
                for column in columns:
                    doubts = [r["log"][-1]["finding"]["doubts"] for r in rows if r["world"] == kind]
                    said = [d for d in doubts if says_ads_cause(d, shown.get(column, column))]
                    key = f"{who} | {kind} | {column} ({sort})"
                    report[key] = {"runs": len(doubts), "says_ads_cause_it": len(said)}
                    quotes[key] = said[:3]
    print(json.dumps(report, indent=1))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"counts": report, "examples": quotes}, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
