"""
What an outside source recorded on each day, kept apart from the table being explained.

An agent reads it to say what happened on a strange day. Code writes every number, and says how unusual the day was
among the days the agent may see, because "it rained" explains nothing in a place where it often rains. The rows
come from a reviewed file, never from a live search, so no page on the internet can talk to an agent through it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

#: A reading is unusual if it beats this share of the other days.
_UNUSUAL = 0.95


@dataclass(frozen=True)
class Reading:
    #: Such as "{} mm of rain".
    words: str
    more: str
    #: How to say that it is low, for readings where low is worth a remark.
    less: str = ""


@dataclass(frozen=True)
class DayRecord:
    lines: tuple[str, ...]
    #: Whether anything stands out: an official report, or a reading that is rare in this period.
    unusual: bool

    @property
    def words(self) -> str:
        return " ".join(self.lines)


@dataclass(frozen=True)
class Records:
    #: Who recorded it, as visitors know it.
    source: str
    #: One row a day, like 2011-02-28. ``reports`` holds official accounts, or is blank.
    days: pd.DataFrame
    readings: Mapping[str, Reading]

    def on(self, day: str, first: str, last: str) -> DayRecord | None:
        """The record of one day, against the others from ``first`` to ``last``. Nothing if there is none."""
        seen = self.days.loc[first:last]
        if day not in seen.index:
            return None
        row, others = seen.loc[day], seen.drop(index=day)
        plain: list[str] = []
        rare: list[str] = []
        for column, reading in self.readings.items():
            value, rest = row[column], others[column].dropna()
            if pd.isna(value):
                continue
            said, remark = reading.words.format(f"{value:g}"), ""
            for word, share in ((reading.more, np.mean(rest < value)), (reading.less, np.mean(rest > value))):
                if word and share >= _UNUSUAL:
                    remark = f"{word} than on {'any other day' if share == 1 else f'{int(share * 100)}% of days'} in this period"
            (rare if remark else plain).append(f"{said}, {remark}" if remark else said)
        reported = [] if pd.isna(row["reports"]) else [f"Official report. {said}" for said in str(row["reports"]).split(" / ")]
        lines = [*reported, *(f"{_start(words)}." for words in rare)]
        if plain:
            rest_of_it = ", ".join(plain)
            lines.append(f"Also: {rest_of_it}." if lines else f"Nothing stands out. {_start(rest_of_it)}.")
        return DayRecord(tuple(lines), bool(reported or rare)) if lines else None


def _start(words: str) -> str:
    return words[0].upper() + words[1:]
