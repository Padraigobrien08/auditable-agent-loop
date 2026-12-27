"""
Explains one column from the others with a regression, changed one step at a time.

A change is judged by whether it predicts time left out of the fit better than before (Diebold and
Mariano's test). A month that is warmer than expected is usually followed by another, so whole stretches
of time are left out, and both the fit and the test use only what is new in each row's miss (Cochrane and
Orcutt's method). A row is a month or an hour.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np
import pandas as pd

from .patterns import IdeaError, average, months

Every = Literal["month", "hour"]
LONGEST_DELAY = 12
#: What else an effect can depend on, besides another column.
TIME_OF_YEAR, HOUR_OF_DAY = "time_of_year", "hour_of_day"
TIME: dict[Every, str] = {"month": TIME_OF_YEAR, "hour": HOUR_OF_DAY}
#: How many rows can be alike by more than the last one. For hours, a week.
_ALIKE_FOR: dict[Every, int] = {"month": 24, "hour": 168}
_BLOCKS = 10
#: Where ``_terms`` puts the twelve months, and a pull towards the average month too weak to matter. It
#: settles what the rows cannot: a month that was never in the fit counts as an average one.
_MONTHS, _PULL = slice(1, 13), 0.01
#: The two halves of the year for a split: November to April, and May to October.
_COOL_MONTHS = (11, 12, 1, 2, 3, 4)


@dataclass(frozen=True)
class Change:
    """One experiment. ``by`` is the other column, or for a split it can be a time."""

    kind: Literal["delay", "curve", "together", "split"]
    column: str
    by: str = ""
    delay: int = 0


@dataclass(frozen=True)
class Spec:
    """Which columns the regression uses, and what has been changed since the plain version."""

    columns: tuple[str, ...]
    changes: tuple[Change, ...] = ()

    def delay(self, column: str) -> int:
        return next((c.delay for c in reversed(self.changes) if c.kind == "delay" and c.column == column), 0)

    def plus(self, change: Change) -> Spec:
        unknown = [c for c in (change.column, change.by) if c and c not in self.columns]
        if change.kind == "split" and change.by in TIME.values():
            unknown.remove(change.by)
        if unknown:
            raise IdeaError(f"The regression does not use {unknown[0]}.")
        if change.column == change.by:
            raise IdeaError("Choose two different columns.")
        if change.kind == "delay" and not 0 <= change.delay <= LONGEST_DELAY:
            raise IdeaError(f"The delay must be from 0 to {LONGEST_DELAY}.")
        if change in self.changes or change.kind == "delay" and change.delay == self.delay(change.column):
            raise IdeaError("The regression already has that.")
        return replace(self, changes=(*self.changes, change))

    def minus(self, change: Change) -> Spec:
        return replace(self, changes=tuple(c for c in self.changes if c != change))

    def without(self, column: str) -> Spec:
        return Spec(tuple(c for c in self.columns if c != column),
                    tuple(c for c in self.changes if column not in (c.column, c.by)))


@dataclass(frozen=True)
class Verdict:
    better: bool
    #: Chance of an improvement at least this large if the change did nothing.
    p: float
    #: Typical miss, in the target's unit.
    before: float
    after: float


@dataclass
class Regression:
    """``frame`` holds every row. Only the first ``explored`` rows are ever fitted."""

    frame: pd.DataFrame
    target: str
    explored: int
    every: Every = "month"
    _centre: pd.Series = field(init=False)
    _spread: pd.Series = field(init=False)
    _middle: pd.Series = field(init=False)
    #: Half the change in each column that an effect is given for.
    _half: pd.Series = field(init=False)
    _yes_or_no: set[str] = field(init=False)
    _month: np.ndarray = field(init=False)
    _hour: np.ndarray | None = field(init=False, default=None)
    _known_fits: dict[Spec, np.ndarray] = field(init=False, default_factory=dict)
    _known_predictions: dict[Spec, np.ndarray] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        early = self.frame.iloc[: self.explored]
        self._month = months(self.frame).month.to_numpy()
        if self.every == "hour":
            self._hour = pd.DatetimeIndex(self.frame.index).hour.to_numpy()
        self._centre, self._spread = early.mean(), early.std()
        # A yes or no column goes all the way from one to the other, and half its rows need not be yes.
        two, ends = early.nunique() == 2, (early.min() + early.max()) / 2
        self._yes_or_no = set(early.columns[two])
        self._middle = early.median().where(~two, ends)
        self._half = (self._spread / 2).where(~two, (early.max() - early.min()) / 2)

    def standard(self, change: Change) -> Change:
        """One form for experiments that come to the same thing, so none is run twice."""
        if change.kind == "curve" and change.column in self._yes_or_no:
            raise IdeaError(f"{change.column} is only ever yes or no, so its effect cannot be a curve.")
        if change.kind == "together" or change.kind == "split" and change.by in self._yes_or_no:
            first, second = sorted((change.column, change.by))
            return Change("together", first, second)
        return change

    # --- predictions ------------------------------------------------------------------

    def left_out(self, spec: Spec) -> np.ndarray:
        """What each explored month would be, from a fit that never saw the years around it."""
        if spec not in self._known_predictions:
            terms, y = self._terms(spec), self._y()
            blocks = [slice(b[0], b[-1] + 1) for b in np.array_split(np.arange(self.explored), _BLOCKS)]
            out = np.full(len(y), np.nan)
            for block, beta in zip(blocks, _fits(terms, y, self._known(terms, y), blocks), strict=True):
                out[block] = terms[block] @ beta
            self._known_predictions[spec] = out
        return self._known_predictions[spec]

    def later(self, spec: Spec) -> np.ndarray:
        """What each held-back month would be, from a fit on every explored month."""
        terms = self._terms(spec)
        out = np.full(len(terms), np.nan)
        out[self.explored :] = terms[self.explored :] @ self._coefficients(spec)
        return out

    def compare(self, before: Spec, after: Spec, held_back: bool = False) -> Verdict:
        """Does ``after`` predict better? On years left out of the fit, or on the held-back ones."""
        predict = self.later if held_back else self.left_out
        old, new = self._y() - predict(before), self._y() - predict(after)
        both = ~np.isnan(old) & ~np.isnan(new)
        carried = _carried_over(old)
        gains = _new(old, carried) ** 2 - _new(new, carried) ** 2
        gain, p = average(gains[~np.isnan(gains)], _ALIKE_FOR[self.every])
        old, new = old[both], new[both]
        return Verdict(gain > 0 and p / 2 < 0.05, p / 2 if gain > 0 else 1 - p / 2, _typical(old), _typical(new))

    def experiments(self, spec: Spec) -> Iterator[Change]:
        """Every experiment that could be tried next, each once."""
        seen = {self.standard(c) for c in spec.changes}
        for column in spec.columns:
            others = [c for c in spec.columns if c != column]
            for change in (
                *(Change("delay", column, delay=d) for d in range(LONGEST_DELAY + 1)), Change("curve", column),
                *(Change("split", column, by) for by in (TIME[self.every], *others)),
                *(Change("together", column, by) for by in others),
            ):
                try:
                    spec.plus(change)
                    standard = self.standard(change)
                except IdeaError:
                    continue
                if standard not in seen:
                    seen.add(standard)
                    yield change

    def needed(self, spec: Spec, change: Change) -> bool:
        """
        Whether the columns in a change are worth having once it is made.

        A column can do harm as it stands. A change that only undoes the harm looks like a discovery, when
        leaving the column out would do as well.
        """
        after = spec.plus(change)
        return all(self.compare(after.without(c), after).better for c in (change.column, change.by) if c in spec.columns)

    def on(self, frame: pd.DataFrame) -> Regression:
        """The same regression with new columns in the table. What is already worked out is copied, not shared:
        two agents may give different columns the same name."""
        new = Regression(frame, self.target, self.explored, self.every)
        new._known_fits, new._known_predictions = dict(self._known_fits), dict(self._known_predictions)
        return new

    def best(self, spec: Spec, allowed: float = 0.05) -> tuple[int, list[tuple[Change, Verdict]]]:
        """
        Try every experiment. Returns how many that was, and those that clearly help, best first.

        The more that are tried, the more pass by luck, so each must pass a stricter test (Bonferroni's).
        """
        tried = [(change, self.compare(spec, spec.plus(change))) for change in self.experiments(spec)]
        clear = [(c, v) for c, v in tried if v.p * len(tried) < allowed and self.needed(spec, c)]
        return len(tried), sorted(clear, key=lambda t: t[1].after)

    def misses(self, spec: Spec) -> pd.Series:
        """Actual minus predicted, for explored months left out of the fit."""
        return pd.Series(self._y() - self.left_out(spec), index=self.frame.index).iloc[: self.explored].dropna()

    # --- effects ----------------------------------------------------------------------

    def effect(self, spec: Spec, column: str, where: np.ndarray | None = None) -> float:
        """
        How much the target changes with a typical swing in ``column``, or from no to yes, the others staying
        as they were. Averaged over the explored rows, or over those in ``where``.
        """
        gap = self._gap(spec, column)
        return float(np.nanmean(gap if where is None else gap[where[: self.explored]]))

    def by_hour(self, spec: Spec, column: str) -> pd.Series:
        """The effect at each hour of the day."""
        return pd.Series(self._gap(spec, column)).groupby(np.asarray(self._hour)[: self.explored]).mean()

    def _gap(self, spec: Spec, column: str) -> np.ndarray:
        beta, half = self._coefficients(spec), self._half[column]
        up, down = (self._terms(spec, {column: step}) @ beta for step in (half, -half))
        return (up - down)[: self.explored]

    def high(self, spec: Spec, by: str) -> np.ndarray:
        """Rows where ``by`` is above its middle value, or is yes, or that fall in November to April."""
        if by == TIME_OF_YEAR:
            return np.isin(self._month, _COOL_MONTHS)
        return self.frame[by].shift(spec.delay(by)).to_numpy(float) > self._middle[by]

    # --- plumbing ---------------------------------------------------------------------

    def _y(self) -> np.ndarray:
        return self.frame[self.target].to_numpy(float)

    def _known(self, terms: np.ndarray, y: np.ndarray) -> np.ndarray:
        return ~np.isnan(terms).any(axis=1) & ~np.isnan(y) & (np.arange(len(y)) < self.explored)

    def _coefficients(self, spec: Spec) -> np.ndarray:
        if spec not in self._known_fits:
            terms, y = self._terms(spec), self._y()
            [self._known_fits[spec]] = _fits(terms, y, self._known(terms, y), [slice(0, 0)])
        return self._known_fits[spec]

    def _terms(self, spec: Spec, moved: dict[str, float] | None = None) -> np.ndarray:
        """The time, every column at its delay, and whatever the changes add."""
        x = {
            c: ((self.frame[c].shift(spec.delay(c)) + (moved or {}).get(c, 0.0) - self._centre[c]) / self._spread[c]).to_numpy(float)
            for c in spec.columns
        }
        terms = [np.ones(len(self._month)), *((self._month == m).astype(float) for m in range(1, 13)), *x.values()]
        hours = [] if self._hour is None else [(self._hour == h).astype(float) for h in range(1, 24)]
        terms += hours
        for change in dict.fromkeys(c for c in spec.changes if c.kind != "delay"):
            if change.kind == "curve":
                terms.append(x[change.column] ** 2)
            elif change.kind == "together" or change.by in self._yes_or_no:
                # Split by yes or no comes to the same thing, and keeps that column's own effect readable.
                terms.append(x[change.column] * x[change.by])
            elif change.by == HOUR_OF_DAY:
                terms += [hour * x[change.column] for hour in hours]
            else:
                # Which group a row is in does not move with the column, so its effect is read within each.
                high = self.high(spec, change.by).astype(float)
                if change.by != TIME_OF_YEAR:
                    terms.append(high)
                terms.append(high * x[change.column])
        return np.column_stack(terms)


def _fits(terms: np.ndarray, y: np.ndarray, known: np.ndarray, left_out: list[slice]) -> list[np.ndarray]:
    """
    One fit for each stretch, using every known row outside it.

    Least squares, then again on what is new in each row, given how much of a miss carries over. A fit
    needs only sums over the rows, so each is the sum over all of them less the stretch left out.
    """
    table = np.column_stack([terms, y])
    table[~known] = 0.0
    # A row's news needs the row before it as well.
    pair = known & np.append(False, known[:-1])
    now = np.where(pair[:, None], table, 0.0)
    last = np.where(pair[:, None], np.vstack([np.zeros(table.shape[1]), table[:-1]]), 0.0)
    pull = np.zeros(table.shape[1])
    pull[_MONTHS] = _PULL
    whole = [table.T @ table, now.T @ now, last.T @ last, now.T @ last]
    fits = []
    for out in left_out:
        # The first pair after the stretch reaches back into it.
        touched = slice(out.start, out.stop + 1) if out.stop > out.start else out
        parts = [table[out], *(rows[touched] for rows in (now, last))]
        rows, nows, lasts, cross = (
            total - part for total, part in
            zip(whole, (parts[0].T @ parts[0], parts[1].T @ parts[1], parts[2].T @ parts[2], parts[1].T @ parts[2]), strict=True)
        )
        miss = np.append(-_solve(rows, whole[0], pull), 1.0)
        carried = float(np.clip((miss @ cross @ miss) / (miss @ lasts @ miss), 0.0, 0.95))
        fits.append(_solve(nows - carried * (cross + cross.T) + carried**2 * lasts, whole[0], pull))
    return fits


def _solve(sums: np.ndarray, whole: np.ndarray, pull: np.ndarray) -> np.ndarray:
    """Least squares from the sums of products, the target being the last column."""
    sums = sums + np.diag(pull)
    squares = np.diag(sums)[:-1]
    # Subtracting leaves a trace where a column is empty, such as a month that was left out altogether.
    used = squares - pull[:-1] > 1e-9 * np.diag(whole)[:-1]
    beta = np.zeros(len(squares))
    size = np.sqrt(squares[used])
    products, with_target = sums[:-1, :-1][np.ix_(used, used)], sums[:-1, -1][used]
    # Columns are put on one scale first, so that only true copies of each other count as copies.
    scaled, *_ = np.linalg.lstsq(products / np.outer(size, size), with_target / size, rcond=1e-10)
    beta[used] = scaled / size
    return beta


def _carried_over(misses: np.ndarray) -> float:
    """The share of one month's miss that is still there the next month."""
    now, last = misses[1:], misses[:-1]
    both = ~np.isnan(now) & ~np.isnan(last)
    return float(np.clip(now[both] @ last[both] / (last[both] @ last[both]), 0.0, 0.95))


def _new(values: np.ndarray, carried: float) -> np.ndarray:
    return np.concatenate([np.full_like(values[:1], np.nan), values[1:] - carried * values[:-1]])


def _typical(misses: np.ndarray) -> float:
    return float(np.sqrt(np.mean(misses**2)))
