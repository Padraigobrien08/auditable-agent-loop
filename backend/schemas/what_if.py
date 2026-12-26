"""Request and response shapes for the what-if screen."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from analyst.events import Verdict

ValueFormat = Literal["currency", "count"]


class WhatIfRequest(BaseModel):
    """Changes are fractions: ``{"price": 0.1}`` raises every price by 10%."""

    model_config = ConfigDict(extra="forbid")

    changes: dict[str, float] = Field(default_factory=dict, max_length=20)
    assumptions: dict[str, float] = Field(
        default_factory=dict,
        max_length=20,
        description=(
            "The user's own effect for a driver, replacing the estimate: the fractional change "
            "in the outcome when the driver moves by its ``reference_change``."
        ),
    )


class WhatIfEffect(BaseModel):
    source: Literal["estimated", "assumed"]
    reference_change: float
    value: float
    low: float | None = Field(description="Null when the effect is the user's assumption.")
    high: float | None
    estimated_value: float
    ignoring_season_value: float | None


class WhatIfDriver(BaseModel):
    name: str
    label: str
    change: float
    min_change: float
    max_change: float
    before: float
    after: float
    observed_min: float
    observed_max: float
    periods_outside_data: int
    effect: WhatIfEffect


class WhatIfOutcome(BaseModel):
    name: str
    label: str
    format: ValueFormat
    before: float
    after: float
    low: float
    high: float


class WhatIfIdentity(BaseModel):
    label: str
    rows_checked: int


class WhatIfSeason(BaseModel):
    peak_month: int
    lift: float


class WhatIfPoint(BaseModel):
    time: str
    actual: float
    value: float
    low: float
    high: float


class WhatIfResponse(BaseModel):
    dataset: str
    title: str
    rows: int
    periods_replayed: int
    range_level: float
    drivers: list[WhatIfDriver]
    outcomes: list[WhatIfOutcome]
    identity: WhatIfIdentity
    season: WhatIfSeason | None
    series_outcome: str
    series: list[WhatIfPoint]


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
