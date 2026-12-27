"""
What-if questions over bundled demo data. Unauthenticated: it reads no stored work. ``revise`` is
arithmetic only. ``ask`` calls a model, so it is off by default and capped.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from analyst import Event, Finding
from backend.config.settings import get_settings
from backend.schemas.what_if import AskRequest, ReviseRequest
from backend.services.analyst_service import DailyLimitReached, LiveRunsUnavailable, revise, start_investigation
from backend.services.what_if_service import DatasetNotFound, InvalidScenario

router = APIRouter(prefix="/what-if", tags=["what-if"])


def _not_found(dataset: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"No dataset named {dataset!r}")


@router.post("/{dataset}/revise", response_model=Finding)
def revise_what_if(dataset: str, body: ReviseRequest) -> Finding:
    """Answer again after a person corrects what the answer assumed. No model is called."""
    try:
        return revise(dataset, body)
    except DatasetNotFound as exc:
        raise _not_found(dataset) from exc
    except InvalidScenario as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def stream_events(dataset: str, start: Callable[[], Iterator[Event]]) -> StreamingResponse:
    """Send a live run's events as they happen, or say why it cannot start."""
    try:
        events = start()
    except DatasetNotFound as exc:
        raise _not_found(dataset) from exc
    except LiveRunsUnavailable as exc:
        raise HTTPException(status_code=503, detail="Live questions are switched off.") from exc
    except DailyLimitReached as exc:
        raise HTTPException(status_code=429, detail="Today's limit for live questions is used up.") from exc

    def lines() -> Iterator[str]:
        for event in events:
            yield event.model_dump_json() + "\n"

    return StreamingResponse(
        lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


@router.post("/{dataset}/ask", response_class=StreamingResponse)
def ask_what_if(dataset: str, body: AskRequest) -> StreamingResponse:
    """Investigate a question. Streams one JSON event per line, as each step finishes."""
    return stream_events(dataset, lambda: start_investigation(dataset, body.question, get_settings()))
