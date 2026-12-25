"""
Grade the real agent, with column names shown and hidden. This spends money, so it needs a limit.

    python3 -m studies.agent_on_top.run_models --first-seed 0 --seeds 1 --hidden-seeds 1 \\
        --out <dir> --limit-usd 0.5 --env-file <file>

Saving, resuming and the limit work as in ``studies.agent_vs_script.run_models``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from analyst import Model
from studies.agent_vs_script.run_models import Job, agent, run_jobs

from .shops import KINDS, build

NAMED, HIDDEN = "agent", "agent_names_hidden"


def run_all(
    model: Model, first_seed: int, seeds: int, hidden_seeds: int, out: Path, limit_usd: float, model_name: str
) -> int:
    jobs: list[Job] = []
    for i in range(seeds):
        jobs += [(first_seed + i, kind, NAMED) for kind in KINDS]
        if i < hidden_seeds:
            jobs += [(first_seed + i, kind, HIDDEN) for kind in KINDS]
    return run_jobs(
        jobs, lambda job: build(job[1], job[0], hide_names=job[2] == HIDDEN), lambda job: agent,
        model, out, limit_usd, model_name,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-seed", type=int, required=True)
    parser.add_argument("--seeds", type=int, required=True)
    parser.add_argument("--hidden-seeds", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit-usd", type=float, required=True)
    parser.add_argument("--env-file", type=Path, help="Where the provider key and prices are set.")
    args = parser.parse_args()

    from backend.config.settings import Settings
    from backend.services.analyst_service import openai_model

    settings = Settings(_env_file=args.env_file)  # type: ignore[call-arg]
    undone = run_all(
        openai_model(settings), args.first_seed, args.seeds, args.hidden_seeds, args.out, args.limit_usd,
        settings.analyst_model,
    )
    return min(1, undone)


if __name__ == "__main__":
    raise SystemExit(main())
