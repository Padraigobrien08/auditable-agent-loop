"""
Is there anything deeper than a plain regression to find in the hourly bike-sharing data?

Tries every single experiment, keeps the one that predicts best, and tries them all again. Reads only
the first two thirds of the days, so the rest stays unseen for a real test. The data is Fanaee-T and
Gama's Bike Sharing Dataset (CC BY 4.0), https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset

    python3 -m studies.supporting.anything_to_find_in_bikes <hour.csv> total|casual|registered
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from analyst.patterns import IdeaError
from analyst.regression import TIME_OF_YEAR, Regression, Spec

from .anything_to_find import every_change

COLUMNS = ("temperature", "humidity", "wind", "workday", "wet", "days_open")
_YES_OR_NO = ("workday", "wet")
_DELAYS = (1, 2, 3, 6)
_ROUNDS = 4


class Hourly(Regression):
    """The same regression for hours. A split by time lets an effect differ at every hour of the day."""

    def _terms(self, spec: Spec, moved: dict[str, float] | None = None) -> np.ndarray:
        x = {
            c: ((self.frame[c].shift(spec.delay(c)) + (moved or {}).get(c, 0.0) - self._centre[c]) / self._spread[c]).to_numpy(float)
            for c in spec.columns
        }
        times = pd.DatetimeIndex(self.frame.index)
        hours = (times.hour.to_numpy()[:, None] == np.arange(1, 24)).astype(float)
        months = (times.month.to_numpy()[:, None] == np.arange(2, 13)).astype(float)
        terms = [np.ones((len(times), 1)), hours, months, *(v[:, None] for v in x.values())]
        for change in spec.changes:
            if change.kind == "curve":
                terms.append(x[change.column][:, None] ** 2)
            elif change.kind == "together":
                terms.append((x[change.column] * x[change.by])[:, None])
            elif change.kind == "split" and change.by == TIME_OF_YEAR:
                terms.append(hours * x[change.column][:, None])
            elif change.kind == "split":
                high = self.high(spec, change.by).astype(float)
                terms += [high[:, None], (high * x[change.column])[:, None]]
        return np.hstack(terms)


def load(path: str) -> pd.DataFrame:
    rows = pd.read_csv(path)
    days = sorted(rows["dteday"].unique())
    rows = rows[rows["dteday"].isin(days[: len(days) - round(len(days) / 3)])]
    frame = pd.DataFrame({
        "total": rows["cnt"], "casual": rows["casual"], "registered": rows["registered"], "temperature": rows["temp"] * 41,
        "humidity": rows["hum"] * 100, "wind": rows["windspeed"] * 67, "workday": rows["workingday"],
        "wet": rows["weathersit"] >= 3, "days_open": rows["dteday"].map({day: i for i, day in enumerate(days)}),
    }).astype(float)
    frame.index = pd.to_datetime(rows["dteday"]) + pd.to_timedelta(rows["hr"], unit="h")
    # A few hours are missing. Blank rows keep the hour before each one the hour before.
    return frame.reindex(pd.date_range(frame.index[0], frame.index[-1], freq="h"))


def main() -> None:
    target = sys.argv[2]
    frame = load(sys.argv[1])
    regression, spec = Hourly(frame[[target, *COLUMNS]], target, len(frame)), Spec(COLUMNS)
    start = regression.compare(Spec(()), spec)
    print(f"{target}: average {frame[target].mean():.0f} an hour, {frame.index[0]:%Y-%m-%d} to {frame.index[-1]:%Y-%m-%d}")
    print(f"typical miss {start.before:.1f} from hour and month alone, {start.after:.1f} with the plain regression")
    for number in range(1, _ROUNDS + 1):
        tried = []
        for change in every_change(COLUMNS):
            if change.kind == "curve" and change.column in _YES_OR_NO or change.kind == "delay" and change.delay not in _DELAYS:
                continue
            try:
                tried.append((change, regression.compare(spec, spec.plus(change))))
            except IdeaError:
                continue
        kept = sorted(((c, v) for c, v in tried if v.better), key=lambda t: t[1].after)
        print(f"round {number}: {len(kept)} of {len(tried)} pass")
        for change, verdict in kept[:6]:
            by = "hour_of_day" if change.by == TIME_OF_YEAR else change.by
            print(f"  {change.kind} {change.column} {by or change.delay or ''}: p={verdict.p:.5f}, {verdict.before:.1f} to {verdict.after:.1f}")
        if not kept:
            break
        spec = spec.plus(kept[0][0])


if __name__ == "__main__":
    main()
