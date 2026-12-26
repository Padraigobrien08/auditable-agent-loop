"""
Is it safer to drop a model when a fuller one, predicting equally well, changes its effect?

Compares ``Workbench.compare`` with and without that rule on fresh copies of the demo shop, where
doubling ads really adds 8%.

    python3 -m studies.supporting.dropping_simpler_models --out <file.json>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from analyst import Dataset
from analyst.workbench import Workbench

from .backwards_check import demo_shop

ADS, BOTH = ["ad_spend"], ["ad_spend", "price"]
#: The models fitted, as (drivers, season). The first path is what real runs 5 and 6 did.
PATHS = {
    "ads, then ads and season": [(ADS, False), (ADS, True)],
    "the same, then price": [(ADS, False), (ADS, True), (BOTH, True)],
}
SEEDS = range(1000, 1100)


class _WithoutTheRule(Workbench):
    def _corrected_by(self, name: str, kept: list[str]) -> str | None:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = []
    for path, fits in PATHS.items():
        for rule, bench_type in (("without the rule", _WithoutTheRule), ("with the rule", Workbench)):
            answers = []
            for seed in SEEDS:
                bench = bench_type(Dataset(demo_shop(seed), "week"))
                for drivers, season in fits:
                    bench.fit("units_sold", drivers, season)
                bench.compare("units_sold")
                bench.simulate({"ad_spend": 100})
                answers.append(bench.outcomes[0])
            report.append(
                {
                    "path": path, "rule": rule, "shops": len(answers),
                    "average_answer_percent": round(100 * sum(a.value for a in answers) / len(answers), 1),
                    "more_than_5_points_off_percent": round(
                        100 * sum(abs(a.value - 0.08) > 0.05 for a in answers) / len(answers)
                    ),
                }
            )
    print(json.dumps(report, indent=1))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
