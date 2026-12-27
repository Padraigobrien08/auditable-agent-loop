"""
Would NOAA's records help the regression, as columns? And do the badly predicted days stand out in them? (F52)

    python3 -m studies.supporting.records_as_columns

Uses only bike rides up to 1 May 2012, and only the first two thirds of those are ever fitted. F52 also tried rain, snow
and gusts by the hour from Open-Meteo, which is not in the repo. They did no better.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from analyst import Table
from analyst.regression import TIME, Change, Regression, Spec
from backend.services.insights_service import _table

_SEEN_DAYS = 487
#: The days that came up again and again in the practice runs.
_BAD = ("2011-04-30", "2011-05-04", "2011-07-22", "2011-08-27", "2011-09-07", "2011-09-08", "2011-10-29", "2011-11-16")


def seen() -> Table:
    whole = _table("bikes")
    return replace(whole, frame=whole.frame.iloc[: _SEEN_DAYS * 24])


def main() -> None:
    table = seen()
    early, records = table.explored, table.records
    assert records is not None
    first, last = early.index[0][:10], early.index[-1][:10]
    days = records.days.loc[first:last]
    stands_out = pd.Series({day: (r := records.on(day, first, last)) is not None and r.unusual for day in days.index})
    for name, which in (("all", days.index), ("bad", list(_BAD))):
        some = days.loc[which]
        print(f"{name}: {len(some)} days, 13 mm or more on {(some['rain'] >= 13).sum()}, a report on "
              f"{some['reports'].notna().sum()}, something stands out on {stands_out[which].sum()}")

    regression = Regression(table.frame, "rides", len(early), table.every)
    spec = Spec(tuple(c for c in table.columns if c != "rides"))
    for column in ("workday", "temperature"):  # What code's search keeps.
        spec = spec.plus(Change("split", column, TIME["hour"]))
    by_hour = records.days.reindex(table.frame.index.str[:10])
    tried = {"rain": by_hour["rain"], "log_rain": np.log1p(by_hour["rain"]), "high": by_hour["high"], "gust": by_hour["gust"]}
    for name, values in tried.items():
        wider = regression.on(table.frame.assign(**{f"day_{name}": values.to_numpy(float)}))
        plain = Spec((*spec.columns, f"day_{name}"), spec.changes)
        for label, changed in (("plain", plain), ("by hour", plain.plus(Change("split", f"day_{name}", TIME["hour"])))):
            verdict = wider.compare(spec, changed)
            print(f"{name}, {label}: p {verdict.p:.4f}, typical miss {verdict.before:.1f} before, {verdict.after:.1f} after")
    print("Code's bar for 26 tests: 0.0019")


if __name__ == "__main__":
    main()
