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


#: Whether a column that moves with the change is caused by it (so is left out of the model) or not.
Verdict = Literal["caused_by_change", "separate_cause", "cannot_tell"]


class Assumption(_Record):
    """A judgement the answer rests on, which the data cannot settle and a person may correct."""

    column: str
    verdict: Verdict = Field(description="``cannot_tell`` is treated as a separate cause.")
    reason: str | None = None
    if_switched: str = Field(description="The headline if this one judgement were the other way round.")


class Finding(_Record):
    status: Literal["answered", "declined"]
    headline: str = Field(description="Written by code from the numbers, never by the model.")
    outcomes: list[OutcomeRange] = []
    outcome: str | None = None
    changes: dict[str, float] = {}
    doubts: list[str] = []
    would_settle_it: str | None = None
    assumptions: list[Assumption] = []
    models_tried: int = 0
    models_kept: int = 0


class Insight(_Record):
    #: Whose investigation it came from, matching ``Event.investigator``.
    investigator: str
    #: ``explained_away``: gone once a common cause the agent named is allowed for.
    #: ``could_not_check``: the held-back months could not have shown it either way.
    status: Literal["held_up", "did_not_hold", "could_not_check", "explained_away"]
    headline: str = Field(description="Written by code from the numbers, never by the model.")
    detail: str
    #: The model's judgements, which code cannot check. Null when it gave none.
    interest: Literal["obvious", "worth_knowing"] | None = None
    explanation: str | None = None
    would_disprove: str | None = None


class Report(_Record):
    """What came of looking through a table with no question asked."""

    insights: list[Insight] = []
    ideas_tried: int = 0
    explored: str
    held_back: str


class Event(_Record):
    investigator: str
    seq: int
    #: Steps that share a round were asked for at the same time.
    round: int
    #: Whether the model chose this step, or it is one of the checks code always runs.
    by: Literal["agent", "code"] = "agent"
    kind: Literal["started", "step", "finding", "report", "failed"]
    tool: str | None = None
    #: The model's reason for this step, or null if it was withheld for an unsupported number.
    why: str | None = None
    arguments: dict[str, Any] = {}
    #: One line written by code from the result.
    summary: str | None = None
    result: dict[str, Any] = {}
    ok: bool = True
    finding: Finding | None = None
    report: Report | None = None
    cost_usd: float = Field(default=0.0, description="Total spent so far by this investigator.")
