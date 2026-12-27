"""Insights from bundled public data, with no question asked. Unauthenticated, off by default, and capped."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from analyst import Event
from backend.api.routes.what_if import stream_events
from backend.config.settings import get_settings
from backend.db.session import get_db
from backend.schemas.analyst_run import SavedRun, SavedRuns
from backend.services import analyst_run_service
from backend.services.insights_service import Mode, column_exists, start_explaining, start_search
from backend.services.what_if_service import DatasetNotFound

router = APIRouter(prefix="/insights", tags=["insights"])


@router.post("/{dataset}/search", response_class=StreamingResponse)
def search_for_insights(dataset: str) -> StreamingResponse:
    """Look for patterns. Streams one JSON event per line, as each idea is tested."""
    return stream_events(dataset, lambda: start_search(dataset, get_settings()))


@router.post("/{dataset}/explain/{target}", response_class=StreamingResponse)
def explain_column(dataset: str, target: str, mode: Mode = "free") -> StreamingResponse:
    """
    What goes with one column. Streams one JSON event per line, as each step finishes.

    ``mode`` is who decides what is tried: one agent, freely; a team of them; code, which tries
    everything; or one agent, picking four from a short list.
    """
    saved: list[UUID | None] = []

    def start() -> Iterator[Event]:
        run_id, events = start_explaining(dataset, target, mode, get_settings())
        saved.append(run_id)
        return events

    response = stream_events(f"{dataset}/{target}", start)
    if saved[0]:
        response.headers["X-Run-Id"] = str(saved[0])
    return response


@router.get("/{dataset}/explain/{target}/runs", response_model=SavedRuns)
def list_saved_runs(dataset: str, target: str, db: Session = Depends(get_db)) -> SavedRuns:
    """The latest finished runs on one column, and whether a new one can be started."""
    try:
        column_exists(dataset, target)
    except DatasetNotFound as exc:
        raise HTTPException(status_code=404, detail="No such table or column.") from exc
    return SavedRuns(live=get_settings().analyst_live_enabled, runs=analyst_run_service.recent(db, dataset, target))


@router.get("/runs/{run_id}", response_model=SavedRun)
def read_saved_run(run_id: UUID, db: Session = Depends(get_db)) -> SavedRun:
    """Every step of one run, as it was sent the first time."""
    try:
        return analyst_run_service.load(db, run_id)
    except analyst_run_service.RunNotFound as exc:
        raise HTTPException(status_code=404, detail="No such run.") from exc
