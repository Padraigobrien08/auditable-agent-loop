"""Insights from bundled public data, with no question asked. Unauthenticated, off by default, and capped."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from backend.api.routes.what_if import stream_events
from backend.config.settings import get_settings
from backend.services.insights_service import Mode, start_explaining, start_search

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
    return stream_events(f"{dataset}/{target}", lambda: start_explaining(dataset, target, mode, get_settings()))
