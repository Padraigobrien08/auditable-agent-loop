"""
Build ``demo/datasets/climate.csv`` from public NASA and NOAA monthly records.

    python3 scripts/build_climate_dataset.py

Downloads five small text files. Months a source has no value for are left blank, never filled in.
The sources and what each column means are in ``demo/datasets/climate.md``.
"""

from __future__ import annotations

import io
import urllib.request
from pathlib import Path

import pandas as pd

OUTPUT = Path(__file__).resolve().parents[1] / "demo" / "datasets" / "climate.csv"
START, END = "1960-01", "2025-12"

_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_SEASONS = ["DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ"]
SOURCES = {
    "temperature": "https://data.giss.nasa.gov/gistemp/tabledata_v4/GLB.Ts+dSST.csv",
    "co2": "https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_mm_mlo.csv",
    "el_nino": "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt",
    "pacific_pattern": "https://www.ncei.noaa.gov/pub/data/cmb/ersst/v5/index/ersst.v5.pdo.dat",
    "air_clarity": "https://gml.noaa.gov/webdata/grad/mloapt/mauna_loa_transmission.dat",
}


def _month(year: pd.Series, month: pd.Series) -> pd.Series:
    return year.astype(int).astype(str) + "-" + month.astype(int).astype(str).str.zfill(2)


def _long(table: pd.DataFrame, year: str) -> pd.Series:
    """One row a year and one column a month, to one value a month."""
    table = table.rename(columns=str.lower)
    long = table.melt(year, _MONTHS, var_name="name", value_name="value")
    return pd.Series(
        pd.to_numeric(long["value"], errors="coerce").to_numpy(),
        index=_month(long[year], long["name"].map({m: i + 1 for i, m in enumerate(_MONTHS)})),
    )


def parse(name: str, text: str) -> pd.Series:
    if name == "temperature":
        return _long(pd.read_csv(io.StringIO(text), skiprows=1), "year")
    if name == "co2":
        t = pd.read_csv(io.StringIO(text), comment="#")
        return pd.Series(t["average"].to_numpy(), index=_month(t["year"], t["month"]))
    if name == "el_nino":
        t = pd.read_csv(io.StringIO(text), sep=r"\s+")
        months = t["SEAS"].map({s: i + 1 for i, s in enumerate(_SEASONS)})
        return pd.Series(t["ANOM"].to_numpy(), index=_month(t["YR"], months))
    if name == "pacific_pattern":
        return _long(pd.read_csv(io.StringIO(text), sep=r"\s+", skiprows=1), "year").where(lambda v: v < 90)
    rows = [line.split() for line in text.splitlines() if "-" in line.split(" ")[0] and len(line.split()) == 3]
    index = [f"{r[0][4:]}-{_MONTHS.index(r[0][:3].lower()) + 1:02d}" for r in rows]
    return pd.Series(pd.to_numeric([r[2] for r in rows], errors="coerce"), index=index).where(lambda v: v > 0)


def main() -> None:
    columns = {}
    for name, url in SOURCES.items():
        with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - fixed https URLs above
            columns[name] = parse(name, response.read().decode())
    months = pd.period_range(START, END, freq="M").astype(str)
    frame = pd.DataFrame({name: series.reindex(months) for name, series in columns.items()})
    frame.index.name = "month"
    frame.to_csv(OUTPUT, lineterminator="\n")
    print(f"Wrote {len(frame)} months to {OUTPUT.name}. Blank: {frame.isna().sum().to_dict()}")


if __name__ == "__main__":
    main()
