"""
Grade the language-model arms on generated shops. This spends money, so it needs a limit.

    python3 -m studies.agent_vs_script.run_models --first-seed 0 --seeds 1 --out <dir> --limit-usd 0.5

Every run is saved with everything the model did. Runs already saved are skipped, so an interrupted
study can continue, and their cost counts towards the limit.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

from agentic.simulation import SimulationError, fit_driver_model, outcome_ratio
from analyst import Budget, Dataset, Model, investigate
from analyst.investigator import ModelUnavailable
from analyst.prompt import FIT_TOOL, PROMPT_VERSION
from analyst.workbench import ToolError, Workbench

from .score import Answer, grade
from .scripts import DRIVER, OUTCOME
from .worlds import QUESTION, TRAPS, World, build

_WORKERS = 6
_ATTEMPTS = 3
#: Most that one attempt may cost, about five times a normal one. A run that has already spent this
#: much is not retried, so twice this is set aside for each run in progress.
_ATTEMPT_LIMIT_USD = 0.05
_SET_ASIDE_USD = 2 * _ATTEMPT_LIMIT_USD

_ONE_CHOICE_PROMPT = """\
You are a careful data analyst. A what-if question will be answered from one model of a table of \
past data. Choose that model. Code will fit it, check whether the outcome drives the cause instead, \
and work out the answer. You will not see the result, so think about what could mislead: things that \
move together may share a cause, act late, or run backwards, and allowing for something that is \
itself a result of the driver hides part of its effect.

Call fit with your choice, or decline if no model of this table could answer the question.
"""
_DECLINE = {
    "type": "function",
    "function": {
        "name": "decline",
        "description": "No model of this table could answer the question.",
        "parameters": {
            "type": "object",
            "properties": {"why": {"type": "string"}},
            "required": ["why"],
            "additionalProperties": False,
        },
    },
}


class RunFailed(RuntimeError):
    pass


def agent(data: Dataset, model: Model) -> tuple[Answer, float, list[Any]]:
    events = list(investigate(QUESTION, data, Budget(max_cost_usd=_ATTEMPT_LIMIT_USD), model))
    last = events[-1]
    log = [e.model_dump(mode="json") for e in events]
    if last.finding is None:
        raise RunFailed(last.summary)
    main = last.finding.outcomes[0] if last.finding.outcomes else None
    # Ads do not change the price in any shop, so revenue moves by the same share as units sold.
    if last.finding.status == "declined" or main is None or main.name not in {OUTCOME, "revenue"}:
        return Answer(claims_effect=False, declined=True), last.cost_usd, log
    return Answer(main.clear, value=main.value, low=main.low, high=main.high), last.cost_usd, log


def one_choice(data: Dataset, model: Model) -> tuple[Answer, float, list[Any]]:
    """The model picks one experiment from the summary. Code does the rest, as in the best script."""
    bench = Workbench(data)
    turn = model(
        [
            {"role": "system", "content": _ONE_CHOICE_PROMPT},
            {"role": "user", "content": f"{QUESTION}\n\nThe table:\n{json.dumps(bench.look().data)}"},
        ],
        [FIT_TOOL, _DECLINE],
    )
    log = [{"tool": c.name, "arguments": c.arguments} for c in turn.tool_calls]
    declined = Answer(claims_effect=False, declined=True)
    if not turn.tool_calls or turn.tool_calls[0].name != "fit":
        return declined, turn.cost_usd, log
    try:
        choice = json.loads(turn.tool_calls[0].arguments)
        choice.pop("why", None)
        bench.fit(**choice)
        if bench.challenge("m1", DRIVER, "reverse").data["clear_sign_of_reverse"]:
            return declined, turn.cost_usd, log
        fitted = fit_driver_model(
            data.frame,
            outcome=choice["outcome"],
            drivers=choice["drivers"],
            time_column=data.time_column,
            season=choice.get("season", False),
            trend=choice.get("trend", False),
            delays={d: tuple(n) for d, n in (choice.get("delays") or {}).items() if n},
        )
    except (ToolError, SimulationError, TypeError, ValueError, AttributeError) as exc:
        return declined, turn.cost_usd, [*log, {"error": str(exc)}]
    if choice["outcome"] not in {OUTCOME, "revenue"}:
        return declined, turn.cost_usd, log
    ratio, strict = outcome_ratio(fitted, {DRIVER: 1.0}), outcome_ratio(fitted, {DRIVER: 1.0}, level=0.95)
    answer = Answer(
        not strict.low <= 1 <= strict.high, value=ratio.value - 1, low=ratio.low - 1, high=ratio.high - 1
    )
    return answer, turn.cost_usd, log


Arm = Callable[[Dataset, Model], tuple[Answer, float, list[Any]]]
ARMS: dict[str, Arm] = {
    "agent": agent,
    "one_choice": one_choice,
}


class Metered:
    """Counts what every call cost, including calls in attempts that later failed."""

    def __init__(self, model: Model) -> None:
        self._model = model
        self.cost = 0.0

    def __call__(self, messages, tools):
        turn = self._model(messages, tools)
        self.cost += turn.cost_usd
        return turn


#: One run: seed, kind of shop, and who answers.
Job = tuple[int, str, str]


def run_all(model: Model, seeds: range, out: Path, limit_usd: float, model_name: str) -> int:
    """Study 1: both arms on every kind. Returns how many runs the limit left undone."""
    # Seed by seed, so stopping at the limit leaves complete sets of nine.
    jobs = [(seed, name, who) for seed in seeds for name in TRAPS for who in ARMS]
    return run_jobs(
        jobs, lambda job: build(job[1], job[0]), lambda job: ARMS[job[2]], model, out, limit_usd, model_name
    )


def run_jobs(
    jobs: list[Job],
    shop: Callable[[Job], World],
    arm: Callable[[Job], Arm],
    model: Model,
    out: Path,
    limit_usd: float,
    model_name: str,
) -> int:
    """Run, grade and save every job not already saved. Returns how many the limit left undone."""
    out.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    done: set[tuple[str, str, int]] = set()
    spent = 0.0
    for path in out.glob("model-*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done.add((row["who"], row["world"], row["seed"]))
            spent += row["cost_usd"]
    reserved, skipped = 0.0, 0

    def one(job: Job) -> None:
        nonlocal spent, reserved, skipped
        seed, name, who = job
        with lock:
            if spent + reserved + _SET_ASIDE_USD > limit_usd:
                skipped += 1
                return
            reserved += _SET_ASIDE_USD
        world, metered = shop(job), Metered(model)
        # A run the provider never let finish is recorded, and graded unhelpful.
        answer, failed = Answer(claims_effect=False, declined=True), True
        log: list[Any] = []
        for attempt in range(_ATTEMPTS):
            try:
                answer, _, log = arm(job)(Dataset(world.frame, "week"), metered)
                failed = False
                break
            except (RunFailed, ModelUnavailable):
                if metered.cost >= _ATTEMPT_LIMIT_USD:
                    break
                time.sleep(5 * (attempt + 1))
        row = {
            "world": name, "seed": seed, "truth": world.truth, "who": who, "grade": grade(world, answer),
            **asdict(answer), "failed": failed, "cost_usd": metered.cost, "model": model_name,
            "prompt_version": PROMPT_VERSION, "log": log,
        }
        with lock:
            reserved -= _SET_ASIDE_USD
            spent += metered.cost
            with (out / f"model-{who}.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row) + "\n")

    jobs = [(seed, name, who) for seed, name, who in jobs if (who, name, seed) not in done]
    with ThreadPoolExecutor(_WORKERS) as pool:
        list(pool.map(one, jobs))
    print(f"{len(jobs) - skipped} runs, {skipped} left undone, ${spent:.2f} spent in this folder")
    return skipped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-seed", type=int, required=True)
    parser.add_argument("--seeds", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit-usd", type=float, required=True)
    parser.add_argument("--env-file", type=Path, help="Where the provider key and prices are set.")
    args = parser.parse_args()

    from backend.config.settings import Settings
    from backend.services.analyst_service import openai_model

    settings = Settings(_env_file=args.env_file)  # type: ignore[call-arg]
    seeds = range(args.first_seed, args.first_seed + args.seeds)
    return min(1, run_all(openai_model(settings), seeds, args.out, args.limit_usd, settings.analyst_model))


if __name__ == "__main__":
    raise SystemExit(main())
