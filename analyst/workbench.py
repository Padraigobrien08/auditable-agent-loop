"""
The experiments an investigator can run. Every number an investigation reports is made here.

A model is fitted on the explored weeks only. ``compare`` opens the held-back weeks once, and no
model can be fitted after that: otherwise an agent could keep adjusting until one passed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from agentic.simulation import DriverModel, SimulationError, fit_driver_model, outcome_ratio

from .data import Dataset
from .events import OutcomeRange

#: Yes/no questions use this stricter level. An 80% range excludes zero one time in five when there
#: is no effect, which is too often to claim one.
_CLEAR_LEVEL = 0.95

#: The backwards check is stricter still, because one false alarm withholds the whole answer. On 3,000
#: generated shops this took false alarms from about 1 in 20 to 1 in 100, and still caught every shop
#: whose sales really drove its ads. A weaker backwards link than theirs could be missed.
_BACKWARDS_LEVEL = 0.99

#: Random reshuffles behind a "chance" challenge.
_SHUFFLES = 200
_MAX_DELAY = 8


class ToolError(ValueError):
    """The experiment cannot run as asked. The message goes back to the model."""


@dataclass(frozen=True)
class Result:
    summary: str
    data: dict[str, Any]


@dataclass(frozen=True)
class _Fitted:
    settings: dict[str, Any]
    model: DriverModel


def _pct(ratio: float) -> float:
    return round(100 * (ratio - 1), 1)


def signed(percent: float) -> str:
    return "0%" if percent == 0 else f"{'+' if percent > 0 else '−'}{abs(percent):g}%"


def _label(name: str) -> str:
    return name.replace("_", " ")


class Workbench:
    def __init__(self, data: Dataset) -> None:
        self._data = data
        self._models: dict[str, _Fitted] = {}
        self._kept: list[str] | None = None
        self.useful = False
        #: The kept models' ranges do not all overlap, so a middle value would describe none of them.
        self.disagree = False
        self.outcomes: list[OutcomeRange] = []
        self.changes: dict[str, float] = {}

    @property
    def models_tried(self) -> int:
        return len(self._models)

    @property
    def models_kept(self) -> int:
        return len(self._kept or [])

    # --- look -------------------------------------------------------------

    def look(self) -> Result:
        frame = self._data.explored
        identities = [f"{i.result} = {i.left} × {i.right}" for i in self._data.identities()]
        return Result(
            f"{len(frame)} weeks to explore, {len(self._data.frame) - len(frame)} held back",
            {
                "time_column": self._data.time_column,
                "first": str(frame[self._data.time_column].iloc[0]),
                "last": str(frame[self._data.time_column].iloc[-1]),
                "rows_to_explore": len(frame),
                "rows_held_back": len(self._data.frame) - len(frame),
                "columns": {
                    c: {
                        "average": round(float(frame[c].mean()), 2),
                        "lowest": float(frame[c].min()),
                        "highest": float(frame[c].max()),
                    }
                    for c in self._data.metrics
                },
                "exact_relations": identities,
            },
        )

    # --- fit --------------------------------------------------------------

    def fit(
        self,
        outcome: str,
        drivers: list[str],
        season: bool = False,
        trend: bool = False,
        delays: dict[str, list[int]] | None = None,
    ) -> Result:
        if self._kept is not None:
            raise ToolError("The held-back weeks have been opened, so no new models can be fitted.")
        delays = delays or {}
        self.check_columns(outcome, drivers, delays)
        names = sorted(set(drivers))
        settings = {
            "outcome": outcome,
            "drivers": names,
            "season": season,
            "trend": trend,
            "delays": {d: sorted(set(n)) for d, n in sorted(delays.items()) if n},
        }
        for name, fitted in self._models.items():
            if fitted.settings == settings:
                raise ToolError(f"This is the same as {name}, which is already fitted.")
        model = self._fit(self._data.explored, settings)
        name = f"m{len(self._models) + 1}"
        self._models[name] = _Fitted(settings, model)

        effects: dict[str, dict[str, Any]] = {}
        for driver in names:
            low, high = model.effect(driver).observed_min, model.effect(driver).observed_max
            ten = outcome_ratio(model, {driver: 0.1})
            effects[driver] = {
                "if_up_10_percent": _pct(ten.value),
                "if_up_10_likely": [_pct(ten.low), _pct(ten.high)],
            }
            # Doubling is only quoted for drivers that have varied that much.
            if high >= 2 * low:
                double = outcome_ratio(model, {driver: 1.0})
                effects[driver]["if_doubled_percent"] = _pct(double.value)
                effects[driver]["if_doubled_likely"] = [_pct(double.low), _pct(double.high)]
        misses = 100 * (np.exp(model.residuals) - 1)
        weeks = pd.DatetimeIndex(misses.index)
        by_month = misses.groupby(weeks.month).mean()
        largest = misses.reindex(misses.abs().sort_values(ascending=False).index).head(6)
        controls = [*(["time of year"] if season else []), *(["trend"] if trend else [])]
        described = ", ".join(_label(d) + self._delay_note(settings, d) for d in names)
        return Result(
            f"{name}: {_label(outcome)} from {described}"
            + (f", allowing for {' and '.join(controls)}" if controls else ""),
            {
                "model": name,
                "effects": effects,
                "columns_not_tried_in_any_model": self._untried(outcome),
                "typical_miss_percent": round(float(misses.abs().mean()), 1),
                "largest_misses": [
                    {"week": str(t)[:10], "actual_minus_predicted_percent": round(float(v), 1)}
                    for t, v in largest.items()
                ],
                "average_miss_by_month_percent": {
                    t: round(float(v), 1)
                    for t, v in zip(
                        [pd.Timestamp(2000, int(m), 1).strftime("%B") for m in by_month.index],
                        by_month,
                        strict=True,
                    )
                },
            },
        )

    def _untried(self, outcome: str) -> list[str]:
        """Columns that could explain the outcome and have not been in a model of it yet."""
        used = {d for f in self._models.values() if f.settings["outcome"] == outcome for d in f.settings["drivers"]}
        calculated = {i.result for i in self._data.identities()}
        return [c for c in self._data.metrics if c not in used | calculated | {outcome}]

    def _fit(self, frame: pd.DataFrame, settings: dict[str, Any]) -> DriverModel:
        try:
            return fit_driver_model(
                frame,
                outcome=settings["outcome"],
                drivers=settings["drivers"],
                time_column=self._data.time_column,
                season=settings["season"],
                trend=settings["trend"],
                delays={d: tuple(n) for d, n in settings["delays"].items()},
            )
        except SimulationError as exc:
            raise ToolError(str(exc)) from exc

    def check_columns(self, outcome: str, drivers: list[str], delays: dict[str, list[int]] | None = None) -> None:
        if not drivers:
            raise ToolError("Name at least one driver.")
        for column in (outcome, *drivers):
            if column not in self._data.metrics:
                raise ToolError(f"No numeric column {column!r}. Columns: {', '.join(self._data.metrics)}.")
        if outcome in drivers:
            raise ToolError("A column cannot explain itself.")
        for relation in self._data.identities():
            parts = {relation.result, relation.left, relation.right}
            if outcome in parts and relation.result in {outcome, *drivers} and parts & set(drivers):
                if outcome != relation.result:
                    raise ToolError(f"{relation.result} is calculated from {outcome}, so it cannot explain it.")
                rest = " or ".join(p for p in (relation.left, relation.right) if p not in drivers)
                raise ToolError(
                    f"{relation.result} = {relation.left} × {relation.right} exactly, so part of this "
                    f"is arithmetic. Model {rest or 'one of them'} instead; {relation.result} follows."
                )
        for driver, periods in (delays or {}).items():
            if driver not in drivers:
                raise ToolError(f"{driver!r} has a delay but is not a driver.")
            if any(not 0 <= n <= _MAX_DELAY for n in periods):
                raise ToolError(f"Delays run from 0 to {_MAX_DELAY} weeks.")

    @staticmethod
    def _delay_note(settings: dict[str, Any], driver: str) -> str:
        periods = settings["delays"].get(driver, [0])
        if periods == [0]:
            return ""
        return f" ({' and '.join('same week' if n == 0 else f'{n} weeks later' if n > 1 else '1 week later' for n in periods)})"

    # --- challenge --------------------------------------------------------

    def challenge(self, model: str, driver: str, test: str) -> Result:
        fitted = self._models.get(model)
        if fitted is None:
            raise ToolError(f"No model {model!r}. Fitted: {', '.join(self._models) or 'none'}.")
        if driver not in fitted.settings["drivers"]:
            raise ToolError(f"{model} does not use {driver!r}.")
        if test == "chance":
            return self._chance(model, fitted, driver)
        if test == "reverse":
            return self._reverse(model, fitted, driver)
        raise ToolError("The test must be 'chance' or 'reverse'.")

    def _chance(self, name: str, fitted: _Fitted, driver: str) -> Result:
        """Shuffle the driver, within calendar month if the model allows for season, and refit."""
        frame = self._data.explored
        real = abs(fitted.model.effect(driver).elasticity)
        months = pd.to_datetime(frame[self._data.time_column]).dt.month
        groups = months if fitted.settings["season"] else pd.Series(0, index=frame.index)
        rng = np.random.default_rng(0)
        beaten = 0
        for _ in range(_SHUFFLES):
            shuffled = frame.copy()
            shuffled[driver] = frame.groupby(groups)[driver].transform(
                lambda column: rng.permutation(column.to_numpy())
            )
            beaten += abs(self._fit(shuffled, fitted.settings).effect(driver).elasticity) >= real
        share = round(100 * (beaten + 1) / (_SHUFFLES + 1), 1)
        return Result(
            f"Shuffled {_label(driver)} {_SHUFFLES} times: an effect this big turned up "
            f"{'in under 1%' if share < 1 else f'in {share:g}%'} of them",
            {"model": name, "shuffles": _SHUFFLES, "as_big_by_chance_percent": share},
        )

    def _reverse(self, name: str, fitted: _Fitted, driver: str) -> Result:
        """
        Does last week's outcome predict this week's driver, beyond the driver's own past?

        Everything the model allows for is held fixed here too. Otherwise a price cut that lasts for
        weeks and comes with extra ads would look like sales driving the ads.
        """
        frame = self._data.explored
        outcome = fitted.settings["outcome"]
        others = [d for d in fitted.settings["drivers"] if d != driver]
        earlier = pd.DataFrame(
            {
                self._data.time_column: frame[self._data.time_column],
                **{column: frame[column] for column in (driver, *others)},
                "previous_outcome": frame[outcome].shift(1),
                "previous_driver": frame[driver].shift(1),
            }
        )
        reverse = self._fit(
            earlier,
            {
                "outcome": driver,
                "drivers": ["previous_driver", "previous_outcome", *others],
                "season": fitted.settings["season"],
                "trend": fitted.settings["trend"],
                "delays": {},
            },
        )
        effect = outcome_ratio(reverse, {"previous_outcome": 0.1})
        strict = outcome_ratio(reverse, {"previous_outcome": 0.1}, level=_BACKWARDS_LEVEL)
        clear = not strict.low <= 1 <= strict.high
        return Result(
            f"{'Some' if clear else 'No clear'} sign that last week's {_label(outcome)} "
            f"moves this week's {_label(driver)}",
            {
                "model": name,
                "driver_change_after_outcome_up_10_percent": _pct(effect.value),
                "likely": [_pct(effect.low), _pct(effect.high)],
                "clear_sign_of_reverse": clear,
            },
        )

    # --- the standard checks ----------------------------------------------

    def settings(self, name: str) -> dict[str, Any]:
        return self._models[name].settings

    def columns_to_allow_for(self, outcome: str, changed: list[str]) -> list[str]:
        """Every column that is not the outcome, a change being asked about, or arithmetic."""
        calculated = {i.result for i in self._data.identities()}
        return [c for c in self._data.metrics if c not in calculated | {outcome, *changed}]

    def depends_on(self, name: str, changes: dict[str, float]) -> Result:
        """How the answer moves when each thing the model allows for is left out in turn."""
        settings = self._models[name].settings
        without: dict[str, dict[str, Any]] = {
            d: {**settings, "drivers": [x for x in settings["drivers"] if x != d],
                "delays": {k: v for k, v in settings["delays"].items() if k != d}}
            for d in settings["drivers"] if d not in changes
        }
        without |= {
            label: {**settings, key: empty}
            for key, label, empty in (
                ("season", "time of year", False), ("trend", "trend", False), ("delays", "delays", {})
            )
            if settings[key]
        }
        base = self._estimate(settings, changes)
        table = {label: self._estimate(s, changes) for label, s in without.items()}
        most = max(table, key=lambda k: abs(table[k]["percent"] - base["percent"]), default=None)
        return Result(
            f"With everything allowed for: {signed(base['percent'])}."
            + (
                f" Leaving out {_label(most)} moves it most, to {signed(table[most]['percent'])}"
                if most else ""
            ),
            {"model": name, "with_everything": base, "if_left_out": table},
        )

    def _estimate(self, settings: dict[str, Any], changes: dict[str, float]) -> dict[str, Any]:
        ratio = outcome_ratio(self._fit(self._data.explored, settings), changes)
        return {"percent": _pct(ratio.value), "likely": [_pct(ratio.low), _pct(ratio.high)]}

    def leave_out(self, name: str, column: str, changes: dict[str, float]) -> tuple[str, Result]:
        """
        Refit without a column said to be a result of the change. Returns the new model's name.

        The data cannot show which of two linked columns causes the other, so that part rests on the
        reason given. It can show there is no link at all, and then the claim is refused.
        """
        settings = self._models[name].settings
        if column in changes:
            raise ToolError(f"{column!r} is what the question changes.")
        if column not in settings["drivers"]:
            raise ToolError(f"{name} does not allow for {column!r}.")
        rest = [d for d in settings["drivers"] if d != column]
        link = self._fit(self._data.explored, {**settings, "outcome": column, "drivers": rest})
        strict = outcome_ratio(link, changes, level=_CLEAR_LEVEL)
        moved = _pct(outcome_ratio(link, changes).value)
        if strict.low <= 1 <= strict.high:
            raise ToolError(f"The data shows no clear link from the change to {column!r}, so it stays in.")
        delays = {d: n for d, n in settings["delays"].items() if d != column}
        fitted = self.fit(settings["outcome"], rest, settings["season"], settings["trend"], delays)
        new = fitted.data["model"]
        before = self._estimate(settings, changes)
        after = self._estimate(self._models[new].settings, changes)
        return new, Result(
            f"{_label(column).capitalize()} moves {signed(moved)} with the change. Without it, the answer "
            f"goes from {signed(before['percent'])} to {signed(after['percent'])}",
            {"model": new, "left_out": column, "column_moves_percent": moved, "before": before, "after": after},
        )

    def test_unseen(self, name: str) -> Result:
        """Score one finished model on the held-back weeks. No model can be fitted afterwards."""
        if self._kept is not None:
            raise ToolError("The held-back weeks have already been used.")
        fitted = self._models[name]
        outcome = fitted.settings["outcome"]
        actual = self._data.frame[outcome].iloc[self._data.explored_rows :].to_numpy(dtype=float)
        predicted = fitted.model.predict(self._data.frame).iloc[self._data.explored_rows :].to_numpy()
        miss = float(np.mean(np.abs(predicted / actual - 1)))
        guess = float(np.mean(np.abs(self._data.explored[outcome].mean() / actual - 1)))
        self._kept, self.useful = [name], miss < guess
        return Result(
            f"On {len(actual)} unseen weeks it missed by {100 * miss:.1f}% on average. "
            f"Guessing the average misses by {100 * guess:.1f}%",
            {
                "model": name,
                "weeks": len(actual),
                "typical_miss_percent": round(100 * miss, 1),
                "always_guessing_the_average_misses_by_percent": round(100 * guess, 1),
                "better_than_guessing": self.useful,
            },
        )

    # --- compare ----------------------------------------------------------

    def compare(self, outcome: str) -> Result:
        if self._kept is not None:
            raise ToolError("The held-back weeks have already been used.")
        models = {n: f.model for n, f in self._models.items() if f.settings["outcome"] == outcome}
        if not models:
            raise ToolError(f"No fitted model explains {outcome!r}.")
        if len(models) < 2:
            raise ToolError("One model has nothing to be compared with. Fit a rival explanation first.")
        held_back = slice(self._data.explored_rows, None)
        actual = self._data.frame[outcome].iloc[held_back].to_numpy(dtype=float)

        def misses(predicted: np.ndarray) -> np.ndarray:
            return 100 * np.abs(predicted / actual - 1)

        scores = {
            name: misses(model.predict(self._data.frame).iloc[held_back].to_numpy())
            for name, model in models.items()
        }
        always_average = misses(np.full(len(actual), self._data.explored[outcome].mean()))
        best = min(scores, key=lambda name: scores[name].mean())
        self.useful = bool(scores[best].mean() < always_average.mean())

        # Keep every model whose extra error could be luck: within one standard error of the best.
        kept = []
        for name, score in scores.items():
            gap = score - scores[best]
            if gap.mean() <= gap.std(ddof=1) / math.sqrt(len(gap)):
                kept.append(name)
        # Predicting well does not make a model's effects right: ads and sales can rise together every
        # December. So between models that predict equally well, one that leaves something out goes if
        # adding it moves an effect.
        misled = {n: by for n in kept if (by := self._corrected_by(n, kept))}
        kept = [n for n in kept if n not in misled]
        self._kept = kept
        dropped = [n for n in scores if n not in kept]
        return Result(
            f"On {len(actual)} unseen weeks, kept {', '.join(kept)}"
            + (f" and dropped {', '.join(dropped)}" if dropped else "")
            + "".join(
                f". {n} predicts as well as {by}, but its effect changes once {by} allows for more"
                for n, by in misled.items()
            ),
            {
                "weeks": len(actual),
                "typical_miss_percent": {n: round(float(s.mean()), 1) for n, s in scores.items()},
                "always_guessing_the_average_misses_by_percent": round(float(always_average.mean()), 1),
                "kept": kept,
                "dropped": dropped,
                "dropped_because_a_fuller_model_changes_the_effect": misled,
                "better_than_guessing": self.useful,
            },
        )

    def _corrected_by(self, name: str, kept: list[str]) -> str | None:
        """A kept model that allows for everything this one does and more, and disagrees with it."""
        small = self._models[name]
        for other in kept:
            full = self._models[other]
            if not _terms(small.settings) < _terms(full.settings):
                continue
            for driver in small.settings["drivers"]:
                claimed = outcome_ratio(small.model, {driver: 0.1}).value
                allowed = outcome_ratio(full.model, {driver: 0.1}, level=_CLEAR_LEVEL)
                if not allowed.low <= claimed <= allowed.high:
                    return other
        return None

    # --- simulate ---------------------------------------------------------

    def simulate(self, changes_percent: dict[str, float]) -> Result:
        if self._kept is None:
            raise ToolError("Compare the models on the held-back weeks first.")
        changes = {d: p / 100 for d, p in changes_percent.items() if p}
        if not changes:
            raise ToolError("Give at least one change.")
        if any(change <= -1 for change in changes.values()):
            raise ToolError("Nothing can fall by 100% or more.")
        using = [n for n in self._kept if set(changes) <= set(self._models[n].settings["drivers"])]
        if not using:
            raise ToolError(f"No kept model includes {', '.join(changes)}.")
        return self.answer_from(using, changes)

    def answer_from(self, using: list[str], changes: dict[str, float]) -> Result:
        """Work out the answer from these models, refitted on every week."""
        # The held-back weeks have done their job, so the final numbers use all the data.
        outcome = self._models[using[0]].settings["outcome"]
        models = {n: self._fit(self._data.frame, self._models[n].settings) for n in using}
        ratios = {n: outcome_ratio(m, changes) for n, m in models.items()}
        strict = [outcome_ratio(m, changes, level=_CLEAR_LEVEL) for m in models.values()]
        strict_low, strict_high = min(r.low for r in strict), max(r.high for r in strict)

        def clear(factor: float) -> bool:
            return strict_low * factor > 1 or strict_high * factor < 1

        # Middle of the models, and a range wide enough to cover each of theirs.
        value = math.exp(float(np.mean([math.log(r.value) for r in ratios.values()])))
        low, high = min(r.low for r in ratios.values()), max(r.high for r in ratios.values())
        self.changes = changes
        self.disagree = max(r.low for r in ratios.values()) > min(r.high for r in ratios.values())
        self.outcomes = [
            OutcomeRange(name=outcome, value=value - 1, low=low - 1, high=high - 1, clear=clear(1), basis="estimated")
        ]
        for relation in self._data.identities():
            if outcome in (relation.left, relation.right):
                other = relation.right if outcome == relation.left else relation.left
                factor = 1 + changes.get(other, 0.0)
                self.outcomes.append(
                    OutcomeRange(
                        name=relation.result, value=value * factor - 1, low=low * factor - 1,
                        high=high * factor - 1, clear=clear(factor), basis="exact",
                    )
                )
        return Result(
            f"{_label(outcome).capitalize()} {signed(_pct(value))}, "
            f"likely {signed(_pct(low))} to {signed(_pct(high))}, from {len(using)} "
            f"model{'s' if len(using) > 1 else ''}",
            {
                "changes_percent": {d: round(100 * c, 1) for d, c in changes.items()},
                "by_model_percent": {
                    n: {"value": _pct(r.value), "likely": [_pct(r.low), _pct(r.high)]}
                    for n, r in ratios.items()
                },
                "combined": {
                    o.name: {
                        "value_percent": _pct(1 + o.value),
                        "likely_percent": [_pct(1 + o.low), _pct(1 + o.high)],
                    }
                    for o in self.outcomes
                },
            },
        )

    # --- wording ----------------------------------------------------------

    def headline(self) -> str:
        """The answer in one sentence, written from the numbers."""
        what = " and ".join(_describe_change(d, c) for d, c in self.changes.items())
        main = self.outcomes[0]
        name = _label(main.name)
        if not main.clear:
            return f"There’s no clear sign that {what} would change {name}."
        verb = "raise" if main.value > 0 else "cut"
        if self.disagree:
            near, far = sorted(round(abs(100 * v)) for v in (main.low, main.high))
            return (
                f"{what[0].upper()}{what[1:]} would probably {verb} {name}, but the data can’t say "
                f"whether by {near}% or {far}%."
            )
        size = round(abs(100 * main.value))
        amount = f"about {size}%" if size else "less than 1%"
        return f"{what[0].upper()}{what[1:]} would probably {verb} {name} by {amount}."


def _terms(settings: dict[str, Any]) -> set[tuple[str, Any]]:
    """Everything a model allows for, so one can be checked for containing another."""
    drivers = {(d, n) for d in settings["drivers"] for n in settings["delays"].get(d, [0])}
    return drivers | {(c, True) for c in ("season", "trend") if settings[c]}


def _describe_change(driver: str, change: float) -> str:
    if change == 1:
        return f"doubling {_label(driver)}"
    if change == -0.5:
        return f"halving {_label(driver)}"
    return f"{'raising' if change > 0 else 'cutting'} {_label(driver)} by {abs(100 * change):g}%"


