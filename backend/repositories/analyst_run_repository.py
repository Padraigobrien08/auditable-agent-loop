"""Persistence for :class:`~backend.models.analyst_run.AnalystRun` and its steps (no business rules)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.analyst_run import AnalystRun, AnalystRunEvent


class AnalystRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, run: AnalystRun) -> AnalystRun:
        self._session.add(run)
        self._session.flush()
        return run

    def get(self, run_id: UUID) -> AnalystRun | None:
        return self._session.get(AnalystRun, run_id)

    def add_event(self, run_id: UUID, seq: int, body: dict[str, Any]) -> None:
        self._session.add(AnalystRunEvent(run_id=run_id, seq=seq, body=body))

    def events(self, run_id: UUID) -> list[dict[str, Any]]:
        return list(self._session.scalars(
            select(AnalystRunEvent.body).where(AnalystRunEvent.run_id == run_id).order_by(AnalystRunEvent.seq)
        ))

    def list_finished(self, dataset: str, target: str, limit: int) -> list[AnalystRun]:
        """Newest first."""
        return list(self._session.scalars(
            select(AnalystRun)
            .where(AnalystRun.dataset == dataset, AnalystRun.target == target, AnalystRun.status == "finished")
            .order_by(AnalystRun.created_at.desc(), AnalystRun.id)
            .limit(limit)
        ))
