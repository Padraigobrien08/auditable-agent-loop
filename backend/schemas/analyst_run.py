"""Saved runs of the analyst, as the Explain page reads them."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from analyst import Event


class SavedRunSummary(BaseModel):
    id: UUID
    dataset: str
    target: str
    mode: str
    #: ``interrupted`` is a run that went quiet without ending, as when the server restarts.
    status: Literal["running", "finished", "stopped", "failed", "interrupted"]
    headline: str | None
    cost_usd: float
    created_at: datetime


class SavedRun(SavedRunSummary):
    events: list[Event]


class SavedRuns(BaseModel):
    live: bool = Field(description="Whether a new run can be started on this server.")
    runs: list[SavedRunSummary]
