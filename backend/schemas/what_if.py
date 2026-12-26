"""Request and response shapes for the what-if screen."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from analyst.events import Verdict


class ReviseRequest(BaseModel):
    """A person's corrections to the judgements an answer rests on."""

    model_config = ConfigDict(extra="forbid")

    outcome: str = Field(max_length=100)
    changes: dict[str, Annotated[float, Field(gt=-1, le=10)]] = Field(
        min_length=1, max_length=5, description="Fractional change by column: 1.0 doubles it."
    )
    verdicts: dict[str, Verdict] = Field(default={}, max_length=20)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=300)
