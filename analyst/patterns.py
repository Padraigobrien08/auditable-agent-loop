"""
Tests of one idea about a monthly table: two columns move together, a column has a yearly high
point, or a column is rising or falling.

Months next to each other are alike, which fools the usual tests into seeing patterns in noise. So a
link is judged by how many independent months the two columns really hold (Bartlett's effective
sample size), not by how many rows there are. On noise where each month keeps 90% of the last, a
plain correlation test is fooled 53% of the time and this one 5%, which is what it aims for. See
``studies/supporting/noise_that_looks_like_a_link.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from agentic.simulation.drivers import t_critical

#: Columns this well described by a smooth line over time cannot be told apart from time itself.
_JUST_A_TREND = 0.98
_FEWEST_MONTHS = 120
#: What is allowed for counts at the same time and for this many months before.
_REACH = 6
#: "Recent" for the order of two columns: this many months back.
_RECENT = 6
_ALIKE_FOR = 24

Outcome = Literal["yes", "no", "cannot_tell"]


class IdeaError(ValueError):
    """The idea is not one this table can test."""


@dataclass(frozen=True)
class Test:
    #: ``cannot_tell`` means the data could not have shown it either way.
    outcome: Outcome
    #: Chance of a pattern at least this strong if there were none. 1.0 when it cannot be tested.
    p: float
    #: For a link, the change in the second column with a typical swing in the first. For a season,
    #: how far the high point stands above the rest of the year. For a trend, the change in ten years.
    size: float
    note: str | None = None


def _smooth_terms(months: pd.PeriodIndex) -> np.ndarray:
    t = np.linspace(-1, 1, len(months))
    dummies = (months.month.to_numpy()[:, None] == np.arange(2, 13)).astype(float)
    return np.column_stack([np.ones(len(t)), t, t**2, dummies])


def _leftover(y: np.ndarray, terms: np.ndarray) -> np.ndarray:
    known = ~np.isnan(y) & ~np.isnan(terms).any(axis=1)
    beta, *_ = np.linalg.lstsq(terms[known], y[known], rcond=None)
    out = np.full(len(y), np.nan)
    out[known] = y[known] - terms[known] @ beta
    return out


def _correlation(a: np.ndarray, b: np.ndarray) -> float:
    both = ~np.isnan(a) & ~np.isnan(b)
    return float(np.corrcoef(a[both], b[both])[0, 1])


def _independent_months(x: np.ndarray, y: np.ndarray) -> float:
    """Fewer than the rows when both columns stay high, or low, for months at a time."""
    both = ~np.isnan(x) & ~np.isnan(y)
    n, longest = int(both.sum()), len(x) // 4

    def alike(v: np.ndarray) -> np.ndarray:
        products = [np.nanmean(v[k:] * v[:-k]) for k in range(1, longest)]
        return np.array(products) / np.nanmean(v**2)

    weights = 1 - np.arange(1, longest) / len(x)
    return n / max(1.0, 1 + 2 * float(np.sum(weights * alike(x) * alike(y))))


def swing(table: pd.DataFrame, column: str) -> float:
    """How much a column typically moves once the season and any smooth trend are taken out."""
    return float(np.nanstd(_leftover(table[column].to_numpy(float), _smooth_terms(months(table)))))


def just_a_trend(table: pd.DataFrame, column: str) -> bool:
    """Whether a smooth line over time describes the column so well that the two can't be told apart."""
    y = table[column].to_numpy(float)
    return bool(1 - np.nanvar(_leftover(y, _smooth_terms(months(table)))) / np.nanvar(y) > _JUST_A_TREND)


def link(table: pd.DataFrame, first: str, second: str, delay: int, allowing_for: tuple[str, ...] = ()) -> Test:
    """Does ``second`` move with what ``first`` did ``delay`` months earlier, beyond season and trend?"""
    terms = _smooth_terms(months(table))
    for column in (first, second):
        y = table[column].to_numpy(float)
        if not np.nanvar(y) > 0:
            raise IdeaError(f"{column} never changes.")
        if just_a_trend(table, column):
            return Test("cannot_tell", 1.0, 0.0, f"{column} is so close to a smooth trend that anything else "
                        "with a trend would seem to follow it")
    # A cause of both may reach each of them at a different time, so its recent past counts too.
    others = [table[c].shift(delay + k).to_numpy(float) for c in allowing_for for k in range(_REACH + 1)]
    terms = np.column_stack([terms, *others])
    x = _leftover(table[first].shift(delay).to_numpy(float), terms)
    y = _leftover(table[second].to_numpy(float), terms)
    if min((~np.isnan(x)).sum(), (~np.isnan(y)).sum()) < _FEWEST_MONTHS:
        raise IdeaError("Too few months have a value for every column.")
    seen = _correlation(x, y)
    freedom = max(1.0, _independent_months(x, y) - 2)
    p = _two_sided(seen * math.sqrt(freedom / (1 - seen**2)), round(freedom))
    return Test("yes" if p < 0.05 else "no", p, seen * float(np.nanstd(y)))


def order(table: pd.DataFrame, first: str, second: str) -> Test:
    """Does ``first`` come before ``second``? "yes" if so, "no" if neither clearly does.

    Two smooth columns that move together match at every delay in both orders, so a link at a delay
    says nothing about order. This compares how well each one matches the other's recent past.
    ``size`` is negative when ``second`` comes first.
    """
    terms = _smooth_terms(months(table))
    x, y = (_leftover(table[c].to_numpy(float), terms) for c in (first, second))
    x, y = x / np.nanstd(x), y / np.nanstd(y)

    def recent(v: np.ndarray) -> np.ndarray:
        return np.mean([np.concatenate([np.full(k, np.nan), v[:-k]]) for k in range(1, _RECENT + 1)], axis=0)

    forward, backward = y * recent(x), x * recent(y)
    lead = forward - backward
    size, p = average(lead[~np.isnan(lead)] * np.sign(np.nanmean(forward + backward)))
    return Test("yes" if p < 0.05 and size > 0 else "no", p, size)


def average(values: np.ndarray, alike_for: int = _ALIKE_FOR) -> tuple[float, float]:
    """The average of rows that are alike for up to ``alike_for`` rows, and the chance of one this far from zero by luck.

    Uses Newey and West's error, which counts a run of similar rows as less than that many.
    """
    middle = values - values.mean()
    spread = float(middle @ middle) / len(values)
    for k in range(1, alike_for):
        spread += 2 * (1 - k / alike_for) * float(middle[k:] @ middle[:-k]) / len(values)
    error = math.sqrt(max(spread, 1e-12) / len(values))
    return float(values.mean()), _two_sided(float(values.mean()) / error, len(values) - 1)


def season(table: pd.DataFrame, column: str, peak: int) -> Test:
    """Is the column at its highest around month ``peak``, in most years?"""
    values = table[column]
    # Against the year around it, so a trend does not make December look high.
    around = values.rolling(13, center=True, min_periods=11).mean()
    gap = pd.DataFrame({"gap": (values - around).to_numpy(), "month": months(table).month, "year": months(table).year}).dropna()
    near = gap["month"].isin([(peak - 2) % 12 + 1, peak, peak % 12 + 1])
    by_year = pd.DataFrame({
        "high": gap[near].groupby("year")["gap"].mean(), "rest": gap[~near].groupby("year")["gap"].mean(),
    }).dropna()
    above = by_year["high"] - by_year["rest"]
    n, wins = len(above), int((above > 0).sum())
    p = sum(math.comb(n, k) for k in range(wins, n + 1)) / 2**n
    return Test("yes" if p < 0.05 else "no", p, float(above.mean()), f"in {wins} of {n} years")


def trend(table: pd.DataFrame, column: str) -> Test:
    """Is the column rising or falling? ``size`` is signed."""
    yearly = table[column].groupby(months(table).year).mean().dropna()
    n = len(yearly)
    t = yearly.index.to_numpy(float) - float(np.mean(yearly.index))
    y = yearly.to_numpy() - yearly.mean()
    slope = float(t @ y / (t @ t))
    miss = y - slope * t
    # Years alike their neighbours count for less.
    alike = min(0.9, max(0.0, _correlation(miss[1:], miss[:-1])))
    independent = max(3.0, n * (1 - alike) / (1 + alike))
    error = math.sqrt(float(miss @ miss) / (n - 2) / float(t @ t) * n / independent)
    p = _two_sided(slope / error, max(1, round(independent) - 2)) if error > 0 else 0.0
    return Test("yes" if p < 0.05 else "no", p, 10 * slope)


def _two_sided(t: float, freedom: int) -> float:
    """Found by searching for the level whose critical value is ``t``."""
    low, high = 0.0, 1.0
    for _ in range(40):
        middle = (low + high) / 2
        if t_critical(1 - middle, freedom) > abs(t):
            low = middle
        else:
            high = middle
    return high


def months(table: pd.DataFrame) -> pd.PeriodIndex:
    return pd.PeriodIndex(table.index, freq="M")
