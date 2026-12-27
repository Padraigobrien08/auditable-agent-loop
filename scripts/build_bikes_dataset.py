"""
Build ``demo/datasets/bikes.csv`` from the public Bike Sharing Dataset, one row an hour.

    python3 scripts/build_bikes_dataset.py

Hours the source leaves out are blank rows, never filled in. A humidity of 0% is impossible, so it is blank
too. The source, its licence and what each
column means are in ``demo/datasets/bikes.md``.
"""

from __future__ import annotations

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

OUTPUT = Path(__file__).resolve().parents[1] / "demo" / "datasets" / "bikes.csv"
SOURCE = "https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip"
SHA256 = "b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401"


def build(rows: pd.DataFrame) -> pd.DataFrame:
    days = pd.to_datetime(rows["dteday"])
    # Temperature follows the source's web page. The readme in the zip gives another formula, which would
    # make Washington's coldest hour of 2011 warmer than freezing.
    frame = pd.DataFrame({
        "rides": rows["cnt"], "temperature": (rows["temp"] * 47 - 8).round(1), "humidity": (rows["hum"] * 100).round().where(rows["hum"] > 0),
        "wind": (rows["windspeed"] * 67).round(1), "workday": rows["workingday"], "wet": (rows["weathersit"] >= 3).astype(int),
        "days_open": (days - days.min()).dt.days,
    })
    frame.index = days + pd.to_timedelta(rows["hr"], unit="h")
    frame = frame.reindex(pd.date_range(days.min(), days.max() + pd.Timedelta(hours=23), freq="h"))
    frame.index = frame.index.strftime("%Y-%m-%d %H:%M")
    frame.index.name = "hour"
    return frame


def main() -> None:
    with urllib.request.urlopen(SOURCE, timeout=60) as response:  # noqa: S310 - fixed https URL above
        content = response.read()
    if hashlib.sha256(content).hexdigest() != SHA256:
        raise SystemExit("The download is not the file this was built from.")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        frame = build(pd.read_csv(io.BytesIO(archive.read("hour.csv"))))
    whole = [c for c in frame if c not in ("temperature", "wind")]
    frame.astype({c: "Int64" for c in whole}).to_csv(OUTPUT, lineterminator="\n")
    print(f"Wrote {len(frame)} hours to {OUTPUT.name}. Blank: {int(frame['rides'].isna().sum())}")


if __name__ == "__main__":
    main()
