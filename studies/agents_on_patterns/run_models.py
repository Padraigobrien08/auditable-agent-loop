"""
Grade the real agents, with column names shown and hidden. This spends money, so it needs a limit.

    python3 -m studies.agents_on_patterns.run_models --first-seed 0 --seeds 2 --hidden-seeds 2 \\
        --out <dir> --limit-usd 0.5 --env-file <file>

Every run is saved with everything the agents did. Saved runs are skipped, so an interrupted study can
continue, and their cost counts towards the limit.
"""

from __future__ import annotations

import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

from analyst import Budget, Model, find_insights
from analyst.insights import PROMPT_VERSION

from .score import grade
from .tables import KINDS, build

NAMED, HIDDEN = "agents", "agents_names_hidden"
_WORKERS = 4
_ATTEMPTS = 3
#: Most one attempt may cost, several times a normal one. An agent checks its share before each call,
#: so a run can go a little over, and twice this is set aside for each run in progress.
_ATTEMPT_LIMIT_USD = 0.05
_SET_ASIDE_USD = 2 * _ATTEMPT_LIMIT_USD

Job = tuple[int, str, str]


def one(job: Job, model: Model, model_name: str) -> dict[str, Any]:
    seed, kind, who = job
    world = build(kind, seed, hide_names=who == HIDDEN)
    cost, attempts, failed, events = 0.0, 0, True, []
    while failed and attempts < _ATTEMPTS and cost < _ATTEMPT_LIMIT_USD:
        attempts += 1
        events = list(find_insights(world.table, Budget(max_cost_usd=_ATTEMPT_LIMIT_USD), model))
        cost += events[-1].cost_usd
        # An agent that never concluded lost its connection, or never gave a usable answer.
        agents = {e.investigator for e in events if e.by == "agent"}
        failed = agents != {e.investigator for e in events if e.tool == "conclude" and e.ok}
    report = events[-1].report
    assert report is not None
    return {
        "world": kind, "seed": seed, "delayed": world.delayed, "who": who, **asdict(grade(world, report)),
        "failed": failed, "attempts": attempts, "cost_usd": cost, "model": model_name, "prompt_version": PROMPT_VERSION,
        "steps": [
            e.model_dump(include={"investigator", "by", "tool", "why", "arguments", "summary", "result", "ok"})
            for e in events if e.kind == "step"
        ],
        "insights": [i.model_dump() for i in report.insights],
    }


def run_all(jobs: list[Job], model: Model, out: Path, limit_usd: float, model_name: str) -> int:
    """Returns how many runs the limit left undone."""
    out.mkdir(parents=True, exist_ok=True)
    files = {who: out / f"model-{who}.jsonl" for who in (NAMED, HIDDEN)}
    saved = [json.loads(line) for f in files.values() if f.exists() for line in f.read_text("utf-8").splitlines()]
    done = {(r["seed"], r["world"], r["who"]) for r in saved}
    spent = sum(r["cost_usd"] for r in saved)
    waiting, lock = [job for job in jobs if job not in done], threading.Lock()
    in_progress = 0

    def work() -> None:
        nonlocal spent, in_progress
        while True:
            with lock:
                if not waiting or spent + (in_progress + 1) * _SET_ASIDE_USD > limit_usd:
                    return
                job = waiting.pop(0)
                in_progress += 1
            try:
                row = one(job, model, model_name)
                with lock:
                    spent += row["cost_usd"]
                    with files[job[2]].open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            finally:
                with lock:
                    in_progress -= 1

    with ThreadPoolExecutor(_WORKERS) as pool:
        for future in [pool.submit(work) for _ in range(_WORKERS)]:
            future.result()
    print(f"{len(done) + len(jobs) - len(done & set(jobs)) - len(waiting)} runs saved, {len(waiting)} left undone, ${spent:.2f} spent")
    return len(waiting)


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
    jobs: list[Job] = []
    for i in range(args.seeds):
        jobs += [(args.first_seed + i, kind, NAMED) for kind in KINDS]
        if i < args.hidden_seeds:
            jobs += [(args.first_seed + i, kind, HIDDEN) for kind in KINDS]
    return min(1, run_all(jobs, openai_model(settings), args.out, args.limit_usd, settings.analyst_model))


if __name__ == "__main__":
    raise SystemExit(main())
