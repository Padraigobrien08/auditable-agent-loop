"""
How often did the agent judge a column correctly, whatever the final answer was?

    python3 -m studies.ask_directly.judgements <folder>
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from studies.agent_on_top.run_models import HIDDEN, NAMED
from studies.agent_on_top.shops import KINDS, hidden_names


def tally(rows: list[dict], *, hidden: bool) -> dict[str, Counter[str]]:
    """Verdicts given, by what the column really is."""
    verdicts: dict[str, Counter[str]] = {}
    for row in rows:
        spec = KINDS[row["world"]]
        real = {shown: name for name, shown in hidden_names(row["world"]).items()} if hidden else {}
        judged = [e for e in row["log"] if e["tool"] == "judge" and e["ok"]]
        for column, verdict in (judged[-1]["result"]["verdicts"] if judged else {}).items():
            name = real.get(column, column)
            sort = "ads cause it" if name in spec.results else "separate cause" if name in spec.causes else name
            verdicts.setdefault(sort, Counter())[verdict] += 1
    return verdicts


def main() -> int:
    for who in (NAMED, HIDDEN):
        path = Path(sys.argv[1]) / f"model-{who}.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        print(f"\n{who}")
        for sort, counts in sorted(tally(rows, hidden=who == HIDDEN).items()):
            print(f"  {sort:15} {dict(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
