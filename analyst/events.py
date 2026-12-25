"""
What an investigation emits: an append-only stream of steps, ending in a finding.

Each event names its investigator, so several can share one stream. The screen, replays and
studies all read these events and nothing else.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OutcomeRange(_Record):
    """Fractional change in one outcome: 0.08 is +8%."""

    name: str
    value: float
    low: float
    high: float
    #: Whether a stricter 95% range still excludes no change. The answer claims an effect only then.
    clear: bool
    basis: Literal["estimated", "exact"] = Field(
        description="``exact`` when it follows from another outcome by arithmetic."
    )


class Finding(_Record):
    status: Literal["answered", "declined"]
    headline: str = Field(description="Written by code from the numbers, never by the model.")
    outcomes: list[OutcomeRange] = []
    changes: dict[str, float] = {}
    doubts: list[str] = []
    would_settle_it: str | None = None
    #: Columns the agent argued are results of the change, each with its reason.
    left_out: dict[str, str] = {}
    models_tried: int = 0
    models_kept: int = 0


class Event(_Record):
    investigator: str
    seq: int
    #: Steps that share a round were asked for at the same time.
    round: int
    #: Whether the model chose this step, or it is one of the checks code always runs.
    by: Literal["agent", "code"] = "agent"
    kind: Literal["started", "step", "finding", "failed"]
    tool: str | None = None
    #: The model's reason for this step, or null if it was withheld for an unsupported number.
    why: str | None = None
    arguments: dict[str, Any] = {}
    #: One line written by code from the result.
    summary: str | None = None
    result: dict[str, Any] = {}
    ok: bool = True
    finding: Finding | None = None
    cost_usd: float = Field(default=0.0, description="Total spent so far by this investigator.")
