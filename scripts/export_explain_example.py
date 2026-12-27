"""
Copy one recorded run into the frontend, as the example that the Explain page can always replay.

    python3 scripts/export_explain_example.py

It is copied as it was recorded, with nothing left out or tidied. ``tests/test_explain_example.py`` fails if
the two differ.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ROOT / "data/evaluation/explain/2026-12-27-bikes-team-records/run-03.jsonl"
SHOWN = ROOT / "frontend/src/lib/explain-example.json"


def recorded() -> list[dict[str, Any]]:
    return [json.loads(line) for line in RECORDED.read_text().splitlines()]


if __name__ == "__main__":
    SHOWN.write_text(json.dumps(recorded(), ensure_ascii=False, indent=1) + "\n")
    print(f"Wrote {len(recorded())} steps to {SHOWN.relative_to(ROOT)}")
