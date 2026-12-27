"""
Saves each step of an analyst run as it happens, and reads runs back.

Saving is never allowed to break the run it saves: if the database fails, the visitor's run goes on
unsaved. A run keeps the steps it had when the server stopped, but it is not picked up again.
"""

from __future__ import annotations

import json
from collections.abc import Generator, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID

import structlog
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from analyst import Event
from backend.db.session import SessionLocal
from backend.models.analyst_run import AnalystRun
from backend.repositories.analyst_run_repository import AnalystRunRepository
from backend.schemas.analyst_run import SavedRun, SavedRunSummary

log = structlog.get_logger(__name__)

RECENT = 5
#: Longer than any run is ever silent. The slowest step is a model call, tried three times.
_QUIET_FOR = timedelta(minutes=15)


class RunNotFound(LookupError):
    """No saved run has that id."""


def begin(dataset: str, target: str, mode: str) -> UUID | None:
    """Open a saved run, or return nothing if it cannot be saved."""
    try:
        with SessionLocal.begin() as db:
            return AnalystRunRepository(db).add(AnalystRun(dataset=dataset, target=target, mode=mode, status="running")).id
    except SQLAlchemyError as exc:
        log.warning("analyst_run_not_saved", stage="begin", error_type=type(exc).__name__)
        return None


def saved(run_id: UUID, events: Iterator[Event]) -> Iterator[Event]:
    """Pass the events on, saving each one before the visitor sees it."""
    saving, status = True, "stopped"
    # Closed with this generator, so that a visitor who leaves still ends the run and its spending.
    with closing(cast(Generator[Event, None, None], events)):
        try:
            for event in events:
                if event.kind == "explanation":
                    status = "finished"
                # A step that was lost would leave a hole, so nothing is saved after the first failure.
                saving = saving and _save(run_id, event, status)
                yield event
            if status != "finished":
                status = "failed"
        except Exception:
            status = "failed"
            raise
        finally:
            if saving and status != "finished":
                _end(run_id, status)


def _save(run_id: UUID, event: Event, status: str) -> bool:
    try:
        with SessionLocal.begin() as db:
            runs = AnalystRunRepository(db)
            runs.add_event(run_id, event.seq, json.loads(event.model_dump_json()))
            if (run := runs.get(run_id)) is not None:
                run.cost_usd, run.updated_at = event.cost_usd, datetime.now(UTC)
                if event.explanation is not None:
                    # In the same transaction as the last step, so a finished run is always complete.
                    run.status, run.headline = status, event.explanation.headline
        return True
    except SQLAlchemyError as exc:
        log.warning("analyst_run_not_saved", stage="event", run_id=str(run_id), error_type=type(exc).__name__)
        return False


def _end(run_id: UUID, status: str) -> None:
    try:
        with SessionLocal.begin() as db:
            if (run := AnalystRunRepository(db).get(run_id)) is not None:
                run.status, run.updated_at = status, datetime.now(UTC)
    except SQLAlchemyError as exc:
        log.warning("analyst_run_not_saved", stage="end", run_id=str(run_id), error_type=type(exc).__name__)


def recent(db: Session, dataset: str, target: str) -> list[SavedRunSummary]:
    return [_summary(run) for run in AnalystRunRepository(db).list_finished(dataset, target, RECENT)]


def load(db: Session, run_id: UUID) -> SavedRun:
    runs = AnalystRunRepository(db)
    if (run := runs.get(run_id)) is None:
        raise RunNotFound(str(run_id))
    return SavedRun(**_summary(run).model_dump(), events=[Event.model_validate(body) for body in runs.events(run_id)])


def _summary(run: AnalystRun) -> SavedRunSummary:
    updated = run.updated_at if run.updated_at.tzinfo else run.updated_at.replace(tzinfo=UTC)
    quiet = run.status == "running" and datetime.now(UTC) - updated > _QUIET_FOR
    return SavedRunSummary(
        id=run.id, dataset=run.dataset, target=run.target, mode=run.mode,
        status="interrupted" if quiet else run.status,  # type: ignore[arg-type]
        headline=run.headline, cost_usd=run.cost_usd, created_at=run.created_at,
    )
