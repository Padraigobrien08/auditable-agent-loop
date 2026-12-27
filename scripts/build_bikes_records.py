"""
Build ``demo/datasets/bikes_records.csv``: what NOAA recorded in Washington DC on each day of the bikes table.

    python3 scripts/build_bikes_records.py

Two public sources: the daily readings of one weather station, and the Storm Events reports for the District of
Columbia. What each column means is in ``demo/datasets/bikes_records.md``. It never reads the bikes table.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import urllib.request
from pathlib import Path

import pandas as pd

OUTPUT = Path(__file__).resolve().parents[1] / "demo" / "datasets" / "bikes_records.csv"
STATION = "USW00013743"  # Reagan National Airport, across the river from the city.
YEARS = (2011, 2012)
READINGS = (
    "https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&format=json&units=metric"
    f"&stations={STATION}&startDate={YEARS[0]}-01-01&endDate={YEARS[-1]}-12-31&dataTypes=PRCP,SNOW,TMAX,TMIN,WSF5"
)
REPORTS = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 - only the fixed https URLs above
        return response.read()


def first_sentence(words: str) -> str:
    found = re.match(r".+?[.](?=\s+[A-Z]|\s*$)", " ".join(words.split()))
    return found.group(0) if found else ""


def readings(content: bytes) -> pd.DataFrame:
    rows = pd.DataFrame(json.loads(content)).set_index("DATE").drop(columns="STATION").apply(pd.to_numeric)
    return pd.DataFrame({
        "rain": rows["PRCP"], "snow": rows["SNOW"], "high": rows["TMAX"], "low": rows["TMIN"],
        "gust": (rows["WSF5"] * 3.6).round(),
    })


def reports(content: bytes) -> dict[str, str]:
    """For each day, each kind of event once, in the words of the National Weather Service."""
    days: dict[str, dict[str, str]] = {}
    for row in csv.DictReader(io.StringIO(gzip.decompress(content).decode("utf-8", "replace"))):
        if row["STATE"] != "DISTRICT OF COLUMBIA":
            continue
        month = f"{row['BEGIN_YEARMONTH'][:4]}-{row['BEGIN_YEARMONTH'][4:]}"
        if row["BEGIN_YEARMONTH"] != row["END_YEARMONTH"]:
            raise SystemExit("An event runs over two months, which this does not handle.")
        said = " ".join(filter(None, (first_sentence(row["EPISODE_NARRATIVE"]), first_sentence(row["EVENT_NARRATIVE"]))))
        for day in range(int(row["BEGIN_DAY"]), int(row["END_DAY"]) + 1):
            days.setdefault(f"{month}-{day:02d}", {}).setdefault(row["EVENT_TYPE"], said)
    return {day: " / ".join(f"{kind}: {said}" for kind, said in kinds.items()) for day, kinds in days.items()}


def main() -> None:
    listing = fetch(REPORTS).decode("utf-8", "replace")
    found: dict[str, str] = {}
    for year in YEARS:
        # The file name ends in the date it was last corrected.
        newest = max(re.findall(rf"StormEvents_details-ftp_v1\.0_d{year}_c\d{{8}}\.csv\.gz", listing))
        print(newest)
        found |= reports(fetch(REPORTS + newest))
    frame = readings(fetch(READINGS)).reindex(pd.date_range(f"{YEARS[0]}-01-01", f"{YEARS[-1]}-12-31").strftime("%Y-%m-%d"))
    frame.index.name = "date"
    frame["reports"] = pd.Series(found).reindex(frame.index)
    frame.astype({"gust": "Int64"}).to_csv(OUTPUT, lineterminator="\n")
    print(f"Wrote {len(frame)} days, {int(frame['reports'].notna().sum())} with a report. Blank:", dict(frame.drop(columns="reports").isna().sum()))


if __name__ == "__main__":
    main()
