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


class Claim(_Record):
    """One thing the final regression says, and whether it still held on later months."""

    #: ``no_clear_sign``: it did not clearly help even on the earlier months, so it was not tested again.
    status: Literal["held_up", "did_not_hold", "could_not_check", "no_clear_sign"]
    about: Literal["column", "change"]
    headline: str = Field(description="Written by code from the numbers, never by the model.")
    detail: str
    #: What the agent thinks it means, which code cannot check.
    meaning: str | None = None


class OddPeriod(_Record):
    """A day, or a year, that the regression got badly wrong, and what the agent says happened."""

    when: str
    miss: str
    #: What the table itself says about it.
    seen: str
    #: What an outside source recorded that day, and who. Words and numbers from code, not from the agent.
    record: str | None = None
    source: str | None = None
    event: str | None = None
    #: The agent's own word for how sure it is. Only ``recorded`` is checked: something stands out in the
    #: record, and it has every name the agent used. Whether it caused the miss is never known.
    sure: Literal["recorded", "know", "guess", "no_idea"] = "no_idea"


class Explanation(_Record):
    """What goes with one column, after a regression and a few experiments on it."""

    target: str
    headline: str = Field(description="Written by code from the numbers, never by the model.")
    detail: str
    claims: list[Claim] = []
    odd_periods: list[OddPeriod] = []
    #: What is missing because an investigator failed or ran out of time.
    gaps: list[str] = []
    #: Columns the agent judged to be results of the target, which the regression therefore leaves out.
    left_out: list[str] = []
    experiments: int = 0
    kept: int = 0
    explored: str
    held_back: str
    #: The model's words, which code cannot check. Null when it gave none.
    explanation: str | None = None
    would_disprove: str | None = None


class Event(_Record):
    investigator: str
    seq: int
    #: Steps that share a round were asked for at the same time.
    round: int
    #: Whether the model chose this step, or it is one of the checks code always runs.
    by: Literal["agent", "code"] = "agent"
    kind: Literal["started", "step", "finding", "report", "explanation", "failed"]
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
    explanation: Explanation | None = None
    cost_usd: float = Field(default=0.0, description="Total spent so far, by the whole team if there is one.")
