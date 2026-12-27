"""
The table the analyst looks through for patterns: for now, one bundled set of public climate records.

Where each column comes from is in ``demo/datasets/climate.md``.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

import pandas as pd

from analyst import Budget, Column, Event, Table, find_insights
from backend.config.settings import Settings
from backend.services import analyst_service
from backend.services.what_if_service import DATASETS, DatasetNotFound

_CLIMATE = {
    "temperature": Column("global temperature", "°C", "Global land and sea temperature against the 1951 to 1980 average"),
    "co2": Column("CO2", "ppm", "Carbon dioxide in the air at Mauna Loa, Hawaii"),
    "el_nino": Column("the El Niño index", "°C", "Sea surface temperature in the central tropical Pacific, against normal"),
    "pacific_pattern": Column("the Pacific pattern index", "points", "Pacific Decadal Oscillation, a pattern of North Pacific sea temperature"),
    "air_clarity": Column("air clarity", "points", "Share of sunlight that gets through clean air above Mauna Loa, from 0 to 1"),
}


@lru_cache(maxsize=1)
def _climate() -> Table:
    return Table(pd.read_csv(DATASETS / "climate.csv", index_col="month"), _CLIMATE)


def start_search(slug: str, settings: Settings) -> Iterator[Event]:
    """Check everything that can refuse, then return the stream of events."""
    if slug != "climate":
        raise DatasetNotFound(slug)
    return analyst_service.run_live(
        "insights", settings, lambda model, limit: find_insights(_climate(), Budget(max_cost_usd=limit), model)
    )
