"""
Runs a live investigation: connects the analyst to OpenAI and holds it to a budget.

Off unless ``analyst_live_enabled`` is set, because the page is public and each run costs money.
A run also refuses to start when its model has no configured price, since a spending limit over
unpriced calls would never bind.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime

import structlog

from analyst import Budget, Event, Finding, Model, ModelTurn, ToolCall, answer_with, investigate
from analyst.investigator import ModelUnavailable
from analyst.workbench import ToolError
from backend.config.settings import Settings
from backend.llm.pricing import parse_model_prices
from backend.schemas.what_if import ReviseRequest
from backend.services.what_if_service import InvalidScenario, dataset_for_analyst

log = structlog.get_logger(__name__)

_MAX_OUTPUT_TOKENS = 2_000


class LiveRunsUnavailable(RuntimeError):
    """Live runs are switched off or not fully configured."""


class DailyLimitReached(RuntimeError):
    """Today's spending limit leaves no room for another run."""


class DailySpend:
    """Reserves each run's full budget up front, then settles to what it really cost.

    In memory, so each API process has its own limit and a restart clears it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._day: date | None = None
        self._total = 0.0

    def reserve(self, amount: float, limit: float) -> None:
        with self._lock:
            today = datetime.now(UTC).date()
            if self._day != today:
                self._day, self._total = today, 0.0
            if self._total + amount > limit:
                raise DailyLimitReached
            self._total += amount

    def settle(self, reserved: float, actual: float) -> None:
        with self._lock:
            self._total = max(0.0, self._total - reserved + actual)


daily_spend = DailySpend()


def openai_model(settings: Settings) -> Model:
    """The analyst's model, over chat completions with tools."""
    key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else ""
    price = parse_model_prices(settings.llm_model_prices).get(settings.analyst_model)
    if settings.llm_provider != "openai" or not key or price is None:
        raise LiveRunsUnavailable

    from openai import OpenAI, OpenAIError

    client = OpenAI(api_key=key, base_url=settings.openai_base_url, timeout=settings.openai_timeout_s)

    def call(messages, tools) -> ModelTurn:
        try:
            response = client.chat.completions.create(
                model=settings.analyst_model,
                messages=messages,
                tools=tools,
                tool_choice="required",
                max_completion_tokens=_MAX_OUTPUT_TOKENS,
            )
        except OpenAIError as exc:
            log.warning("analyst_model_call_failed", error_type=type(exc).__name__, error=str(exc)[:300])
            raise ModelUnavailable from exc
        usage = response.usage
        cost = price.cost_usd(usage.prompt_tokens, usage.completion_tokens) if usage else 0.0
        message = response.choices[0].message
        return ModelTurn(
            tool_calls=[
                ToolCall(id=c.id, name=c.function.name, arguments=c.function.arguments)
                for c in message.tool_calls or []
                if c.type == "function"
            ],
            text=message.content,
            cost_usd=cost,
        )

    return call


def run_live(label: str, settings: Settings, start: Callable[[Model, float], Iterator[Event]]) -> Iterator[Event]:
    """Check everything that can refuse, then return the events, counted against today's limit."""
    if not settings.analyst_live_enabled:
        raise LiveRunsUnavailable
    model = openai_model(settings)
    limit = settings.analyst_max_cost_usd
    daily_spend.reserve(limit, settings.analyst_daily_cost_usd)
    return _run(label, start(model, limit), limit)


def start_investigation(slug: str, question: str, settings: Settings) -> Iterator[Event]:
    if not settings.analyst_live_enabled:
        raise LiveRunsUnavailable
    data = dataset_for_analyst(slug)
    return run_live(
        question, settings, lambda model, limit: investigate(question, data, Budget(max_cost_usd=limit), model)
    )


def revise(slug: str, request: ReviseRequest) -> Finding:
    """Answer again under a person's judgements. Arithmetic only, so it is free and needs no limit."""
    try:
        return answer_with(dataset_for_analyst(slug), request.outcome, request.changes, request.verdicts)
    except ToolError as exc:
        raise InvalidScenario(str(exc)) from exc


def _run(question: str, events: Iterator[Event], reserved: float) -> Iterator[Event]:
    spent = 0.0
    kind = "abandoned"
    try:
        for event in events:
            spent = event.cost_usd
            kind = event.kind
            yield event
    finally:
        # Also reached when the visitor leaves part-way through.
        daily_spend.settle(reserved, spent)
        log.info("analyst_run_ended", last_event=kind, cost_usd=spent, question=question)
