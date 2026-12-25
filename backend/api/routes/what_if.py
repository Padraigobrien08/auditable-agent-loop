"""
What-if simulation over bundled demo data. Unauthenticated: it reads no stored work, calls no
model and spends nothing.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.schemas.what_if import WhatIfRequest, WhatIfResponse
from backend.services.what_if_service import DatasetNotFound, InvalidScenario, simulate

router = APIRouter(prefix="/what-if", tags=["what-if"])


@router.post("/{dataset}/simulate", response_model=WhatIfResponse)
def simulate_what_if(dataset: str, body: WhatIfRequest) -> WhatIfResponse:
    """Replay the dataset's latest periods with some drivers changed."""
    try:
        return simulate(dataset, body)
    except DatasetNotFound as exc:
        raise HTTPException(status_code=404, detail=f"No dataset named {dataset!r}") from exc
    except InvalidScenario as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
