"""
The bundled public tables the analyst looks through: climate by the month, and bike rides by the hour.

Where each column comes from is in ``demo/datasets/climate.md`` and ``bikes.md``, and what agents can look up
about one day in ``bikes_records.md``.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Literal
from uuid import UUID

import pandas as pd

from analyst import (
    Budget,
    Column,
    Event,
    Model,
    Reading,
    Records,
    Table,
    explain,
    explore,
    explore_as_team,
    find_insights,
)
from backend.config.settings import Settings
from backend.services import analyst_run_service, analyst_service
from backend.services.what_if_service import DATASETS, DatasetNotFound

#: Who decides what is tried: one agent, freely; a team of them; code, which tries everything; or one agent, from a
#: short list.
Mode = Literal["free", "team", "code", "agent"]

_CLIMATE = {
    "temperature": Column("global temperature", "°C", "Global land and sea temperature against the 1951 to 1980 average"),
    "co2": Column("CO2", "ppm", "Carbon dioxide in the air at Mauna Loa, Hawaii"),
    "el_nino": Column("the El Niño index", "°C", "Sea surface temperature in the central tropical Pacific, against normal"),
    "pacific_pattern": Column("the Pacific pattern index", "points", "Pacific Decadal Oscillation, a pattern of North Pacific sea temperature"),
    "air_clarity": Column("air clarity", "points", "Share of sunlight that gets through clean air above Mauna Loa, from 0 to 1"),
}


_BIKES = {
    "rides": Column("the number of bike rides", "rides", "Bikes rented in Washington DC's public bike scheme in the hour"),
    "temperature": Column("temperature", "°C", "Air temperature in Washington DC"),
    "humidity": Column("humidity", "%", "Relative humidity in Washington DC"),
    "wind": Column("wind speed", "km/h", "Wind speed in Washington DC"),
    "workday": Column("working days", "", "1 if the day is neither a weekend nor a public holiday",
                      "on working days", "on weekends and holidays"),
    "wet": Column("rain or snow", "", "1 if there is rain, snow or a thunderstorm", "in rain or snow", "when it is dry"),
    "days_open": Column("the scheme’s age", "days", "Days since the first day of this record, while the scheme was new and growing"),
}

#: What an agent can look up about a day in Washington.
_WASHINGTON = {
    "rain": Reading("{} mm of rain", "more"), "snow": Reading("{} mm of new snow", "more"),
    "high": Reading("a high of {} °C", "hotter", "colder"), "gust": Reading("gusts up to {} km/h", "stronger"),
}



@lru_cache(maxsize=2)
def _table(slug: str) -> Table:
    if slug == "climate":
        return Table(pd.read_csv(DATASETS / "climate.csv", index_col="month"), _CLIMATE)
    if slug == "bikes":
        records = Records("NOAA", pd.read_csv(DATASETS / "bikes_records.csv", index_col="date"), _WASHINGTON)
        return Table(pd.read_csv(DATASETS / "bikes.csv", index_col="hour"), _BIKES, "hour", records)
    raise DatasetNotFound(slug)


def start_search(slug: str, settings: Settings) -> Iterator[Event]:
    """Check everything that can refuse, then return the stream of events."""
    if slug != "climate":
        raise DatasetNotFound(slug)  # The search tests monthly patterns.
    table = _table(slug)
    return analyst_service.run_live(
        "insights", settings, lambda model, limit: find_insights(table, Budget(max_cost_usd=limit), model)
    )


def column_exists(slug: str, target: str) -> None:
    if target not in _table(slug).columns:
        raise DatasetNotFound(f"{slug}/{target}")


def start_explaining(slug: str, target: str, mode: Mode, settings: Settings) -> tuple[UUID | None, Iterator[Event]]:
    """The same, for what goes with one column. Also gives the id it is saved under, if it could be saved."""
    column_exists(slug, target)
    table = _table(slug)

    def run(model: Model, limit: float) -> Iterator[Event]:
        budget = Budget(max_cost_usd=limit)
        if mode == "team":
            return explore_as_team(table, target, budget, model)
        return explore(table, target, budget, model) if mode == "free" else explain(table, target, budget, model, mode)

    events = analyst_service.run_live(f"explain {target}", settings, run)
    run_id = analyst_run_service.begin(slug, target, mode)
    return run_id, analyst_run_service.saved(run_id, events) if run_id else events
