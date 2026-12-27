"""
What goes with one column?

Starts from a plain regression on every other column, then goes deeper one experiment at a time. Each
round, code shows where the regression misses, the agent picks one change, and code keeps it only if
it predicts time left out of the fit better. What is left is tested once on a later period that neither
the agent nor any earlier step has used.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Literal

import numpy as np
import pandas as pd

from .conversation import Conversation, text, tool
from .events import Claim, Event, Explanation
from .insights import Table, _span, _start
from .investigator import Budget, Model, ModelUnavailable
from .patterns import IdeaError, just_a_trend, swing
from .regression import HOUR_OF_DAY, LONGEST_DELAY, TIME, TIME_OF_YEAR, Change, Every, Regression, Spec
from .workbench import ToolError

#: Raise it when the instructions or what the tools report change.
PROMPT_VERSION = 4
MOST_EXPERIMENTS = 4
_ALLOWED = 0.05
_WORST_PERIODS = 3
_FEWEST_HOURS = 12
#: How the stretches left out of a fit, and what the time alone explains, are put into words.
_STRETCHES: dict[Every, str] = {"month": "years", "hour": "weeks"}
_ALONE: dict[Every, str] = {"month": "the time of year alone", "hour": "the hour and the month alone"}

_PROMPT = """\
You are explaining one column of a table with one row for every {every}. Code has fitted a regression on the other \
columns and does all the calculation. You do what code cannot: use what you know about the world to \
choose what to try next. Answer each question by calling the tool you are given.

Each experiment makes one change. Code keeps it only if it predicts {stretches} left out of the \
fit clearly better. You see an earlier period only. What is left is tested on a later one.

Write in one or two short, plain sentences for someone who is not a statistician. Name the real \
events or mechanisms you have in mind. Say when something is your guess. A regression shows what goes \
together, not what causes what. Do not state a number unless a tool gave it to you.
"""


def explain(table: Table, target: str, budget: Budget, model: Model) -> Iterator[Event]:
    """Yield each step as it finishes. The last event is an ``explanation``."""
    if target not in table.columns:
        raise IdeaError(f"There is no column called {target}.")
    for seq, event in enumerate(_Explainer(table, target, budget.max_cost_usd, model).run(), 1):
        yield event.model_copy(update={"seq": seq})


class _Explainer(Conversation):
    def __init__(self, table: Table, target: str, limit: float, model: Model) -> None:
        self._table, self._target = table, target
        self._regression = Regression(table.frame, target, len(table.explored), table.every)
        self._spec = Spec(tuple(c for c in table.columns if c != target))
        self._left_out: list[str] = []
        self._tried: list[Change] = []
        self._explanation: str | None = None
        self._would_disprove: str | None = None
        super().__init__("a1", _PROMPT.format(every=table.every, stretches=_STRETCHES[table.every]), {
            "period": _span(table.explored), "column_to_explain": target,
            "columns": {name: {"about": c.about, "unit": c.unit} for name, c in table.columns.items()},
        }, limit, model)

    def run(self) -> Iterator[Event]:
        yield self.step("start", by="code").model_copy(
            update={"kind": "started", "arguments": {"prompt_version": PROMPT_VERSION, "target": self._target}}
        )
        reached = True
        try:
            yield from self.require([_results_tool(self._target, self._spec.columns)], self._leave_out)
        except ModelUnavailable:
            reached = False
        yield self._start_event()
        try:
            for _ in range(MOST_EXPERIMENTS if reached and self._spec.columns else 0):
                before = len(self._tried)
                yield from self.require(_experiment_tools(self._spec.columns, self._table.every), self._experiment)
                if len(self._tried) == before:
                    break  # Out of money, or no usable answer.
                if self._tried[-1] in self._spec.changes:
                    yield self._look()
            if reached:
                yield from self.require([_conclude_tool()], self._conclude)
        except ModelUnavailable:
            reached = False
        if not reached:
            yield self.step("conclude", ok=False, summary="The model could not be reached, so it chose nothing more.")
        yield self.step("answer", by="code").model_copy(
            update={"kind": "explanation", "tool": None, "explanation": self._answer()}
        )

    # --- the agent's choices ------------------------------------------------------------

    def _leave_out(self, name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        columns = self._spec.columns
        if set(arguments) != set(columns):
            raise ToolError(f"Answer for exactly these columns: {', '.join(columns)}.")
        judged, reasons = {}, {}
        for column, answer in arguments.items():
            choices = _directions(column, self._target)
            choice = answer.get("direction") if isinstance(answer, dict) else None
            if choice not in choices:
                raise ToolError(f"For {column}, answer with one of: {'; '.join(choices)}.")
            judged[self._label(column)] = ("cause", "result", "neither", "cannot_tell")[choices.index(choice)]
            if reason := self.checked(answer.get("reason")):
                reasons[self._label(column)] = reason
            if choice == choices[1]:
                self._left_out.append(column)
        self._spec = Spec(tuple(c for c in columns if c not in self._left_out))
        names = " and ".join(self._label(c) for c in self._left_out)
        return (
            f"Leaves out {names}, as a result of {self._label(self._target)}." if names else "Leaves nothing out.",
            {"directions": judged, "reasons": reasons},
        )

    def _experiment(self, name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        count = f"{self._table.every}s"
        try:
            change = Change(
                name, str(arguments.get("column", "")), str(arguments.get("by", "")),  # type: ignore[arg-type]
                int(arguments.get(count, 0)),
            )
        except (TypeError, ValueError) as exc:
            raise ToolError(f"{count} must be a whole number.") from exc
        if self._target in (change.column, change.by):
            raise ToolError(f"{self._target} is what you are explaining. Choose from {', '.join(self._spec.columns)}.")
        if change.by in TIME.values() and change.by != TIME[self._table.every]:
            raise ToolError(f"by must be {TIME[self._table.every]} or a column.")
        if self._regression.standard(change) in map(self._regression.standard, self._tried):
            tried = "; ".join(self._describe(c) for c in self._tried)
            raise ToolError(f"You already tried that. Tried so far: {tried}. Choose something else.")
        changed = self._spec.plus(change)
        verdict = self._regression.compare(self._spec, changed)
        self._tried.append(change)
        if verdict.better:
            self._spec = changed
        result = "Kept" if verdict.better else "Not kept"
        if verdict.better:
            comment = f"clearly better on {_STRETCHES[self._table.every]} left out of the fit"
        elif verdict.after < verdict.before:
            comment = "a little better, but no more than luck could do"
        else:
            comment = f"no better on {_STRETCHES[self._table.every]} left out of the fit"
        return (
            f"{result}: {comment}. Typical miss {self._miss(verdict.before)} before, {self._miss(verdict.after)} after.",
            {"kept": verdict.better, "change": self._describe(change)},
        )

    def _conclude(self, name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        self._explanation = self.checked(arguments.get("explanation"))
        self._would_disprove = self.checked(arguments.get("would_disprove"))
        return "Gave its explanation.", {}

    # --- what code shows ----------------------------------------------------------------

    def _start_event(self) -> Event:
        misses, plain = self._regression.misses(self._spec), self._regression.misses(Spec(()))
        summary = (
            f"Typical miss {self._miss(_typical(misses))} on {_STRETCHES[self._table.every]} left out of the fit, "
            f"against {self._miss(_typical(plain))} from {_ALONE[self._table.every]}."
        )
        return self._show("regression", summary, "Start simple: a regression on every column that is left.")

    def _look(self) -> Event:
        misses = self._regression.misses(self._spec)
        return self._show("look", f"Typical miss {self._miss(_typical(misses))}.", "See where it still misses.")

    def _show(self, name: str, summary: str, why: str) -> Event:
        misses = self._regression.misses(self._spec)
        shown = {
            "says": [f"{self._headline(c)} {self._size(c)}" for c in self._spec.columns],
            "worst_periods": self._worst_periods(misses),
        }
        self.tell({"regression_now": summary, **shown})
        return self.step(name, by="code", why=why, summary=summary, result=shown)

    def _worst_periods(self, misses: pd.Series) -> list[str]:
        """The years, or days, with the largest average miss, leaving out any next to one already listed."""
        hourly = self._table.every == "hour"
        periods = misses.groupby(pd.PeriodIndex(misses.index, freq="D" if hourly else "Y"))
        average = periods.mean()[periods.count() >= (_FEWEST_HOURS if hourly else 1)]
        worst: list[pd.Period] = []
        for period in average.abs().sort_values(ascending=False).index:
            if all(abs((period - other).n) > 1 for other in worst) and len(worst) < _WORST_PERIODS:
                worst.append(period)
        return [
            f"{period.strftime('%A %-d %B %Y' if hourly else '%Y')}: {self._amount(average[period])} "
            f"{'higher' if average[period] > 0 else 'lower'} than the regression says"
            for period in worst
        ]

    # --- the later period ---------------------------------------------------------------

    def _answer(self) -> Explanation:
        regression, spec, table = self._regression, self._spec, self._table
        kept = [c for c in dict.fromkeys(spec.changes) if c.kind != "delay" or spec.delay(c.column) == c.delay]
        simpler: list[tuple[Literal["column", "change"], str, str, Spec, tuple[str, ...]]] = [
            ("column", self._headline(c), self._size(c), spec.without(c), (c,)) for c in spec.columns
        ] + [
            ("change", f"{_start(self._describe(c))}.", "", spec.minus(c), tuple(x for x in (c.column, c.by) if x in table.columns))
            for c in kept
        ]
        claims: list[Claim] = []
        tested = []
        for about, headline, detail, without, columns in simpler:
            still = [c for c in columns if swing(table.held_back, c) < swing(table.explored, c) / 2]
            if about == "column" and not regression.compare(without, spec).better:
                claims.append(Claim(status="no_clear_sign", about=about, headline=f"{_start(self._label(columns[0]))}.",
                                    detail="Leaving it out predicts about as well."))
            elif still:
                claims.append(Claim(status="could_not_check", about=about, headline=headline, detail=(
                    f"{detail} {_start(self._label(still[0]))} changed much less in the later period, so that can’t show it."
                ).strip()))
            else:
                tested.append((about, headline, detail, regression.compare(without, spec, held_back=True)))
        # Holm: the more claims there are, the stronger the best must be. The first failure ends it.
        standing = True
        for rank, (about, headline, detail, verdict) in enumerate(sorted(tested, key=lambda t: t[3].p)):
            standing = standing and verdict.p * (len(tested) - rank) < _ALLOWED
            claims.append(Claim(status="held_up" if standing else "did_not_hold", about=about, headline=headline, detail=(
                f"{detail} On {_span(table.held_back)} the typical miss is {self._miss(verdict.after)} with it, "
                f"{self._miss(verdict.before)} without."
            ).strip()))
        places = ["held_up", "could_not_check", "did_not_hold", "no_clear_sign"]
        claims.sort(key=lambda c: (places.index(c.status), c.about == "change"))
        held = {c.headline for c in claims if c.status == "held_up"}
        names = [self._label(c) for c in spec.columns if self._headline(c) in held]
        listed = " and ".join(filter(None, [", ".join(names[:-1]), *names[-1:]]))
        target = self._label(self._target)
        overall = regression.compare(Spec(()), spec, held_back=True)
        return Explanation(
            target=self._target,
            headline=f"{_start(listed)} {'goes' if len(names) == 1 else 'go'} with {target}."
            if names else f"Nothing here clearly goes with {target}.",
            detail=f"On {_span(table.held_back)}, which the agent never saw, the typical miss is {self._miss(overall.after)}, "
            f"against {self._miss(overall.before)} from {_ALONE[self._table.every]}.",
            claims=claims, left_out=[self._label(c) for c in self._left_out], experiments=len(self._tried), kept=len(kept),
            explored=_span(table.explored), held_back=_span(table.held_back),
            explanation=self._explanation, would_disprove=self._would_disprove,
        )

    # --- wording ------------------------------------------------------------------------

    def _label(self, column: str) -> str:
        return self._table.columns[column].label

    def _amount(self, size: float) -> str:
        return f"{_figures(abs(size), 2)} {self._table.columns[self._target].unit}".strip()

    def _miss(self, size: float) -> str:
        """One more figure than an effect, so a small improvement can be seen."""
        return f"{_figures(size, 3)} {self._table.columns[self._target].unit}".strip()

    def _headline(self, column: str) -> str:
        higher = "higher" if self._regression.effect(self._spec, column) > 0 else "lower"
        if any(c.by == HOUR_OF_DAY and c.column == column for c in self._spec.changes):
            hours = self._regression.by_hour(self._spec, column)
            if hours.min() < 0 < hours.max():
                higher = "higher at some hours and lower at others"
        delay = self._spec.delay(column)
        later = f" {self._later(delay)}" if delay else ""
        when = self._table.columns[column].yes or f"when {self._label(column)} is high"
        return f"{_start(when)}, {self._label(self._target)} tends to be {higher}{later}."

    def _size(self, column: str) -> str:
        """The change that goes with a typical swing, within each group if the two groups differ."""
        effect, spec = self._regression.effect, self._spec
        swings = "That" if self._table.columns[column].yes else "A typical swing"
        size = f"{swings} goes with {self._signed(effect(spec, column))}"
        for change in dict.fromkeys(spec.changes):
            if change.kind in ("split", "together") and column in (change.column, change.by):
                by = change.by if column == change.column else change.column
                if change.kind == "split" and column != change.column:
                    continue
                if by == HOUR_OF_DAY:
                    hours = self._regression.by_hour(spec, column)
                    size += " on average, " + " and ".join(
                        f"{self._signed(hours[h])} at {_clock(h)}" for h in (hours.idxmax(), hours.idxmin())
                    )
                    continue
                high = self._regression.high(spec, by)
                first, second = self._group_names(by)
                size += f"; {self._signed(effect(spec, column, high))} {first} and {self._signed(effect(spec, column, ~high))} {second}"
        note = ""
        if just_a_trend(self._table.explored, column):
            note = f" But {self._label(column)} is so close to a smooth trend that anything else with a trend would fit as well."
        return f"{size}, with the other columns held steady.{note}"

    def _signed(self, size: float) -> str:
        return f"{'+' if size > 0 else '−'}{self._amount(size)}"

    def _group_names(self, by: str) -> tuple[str, str]:
        if by == TIME_OF_YEAR:
            return "from November to April", "from May to October"
        if self._table.columns[by].yes:
            return self._table.columns[by].yes, self._table.columns[by].no
        return f"when {self._label(by)} is high", f"when {self._label(by)} is low"

    def _describe(self, change: Change) -> str:
        column = self._label(change.column)
        if change.kind == "delay":
            return f"{column} counts {self._later(change.delay) if change.delay else 'in the same ' + self._table.every}"
        if change.kind == "curve":
            return f"the effect of {column} is a curve, not a straight line"
        if change.kind == "together":
            return f"{column} and {self._label(change.by)} act together"
        if change.by in TIME.values():
            return f"the effect of {column} depends on the {change.by.replace('_', ' ')}"
        return f"the effect of {column} differs {' and '.join(self._group_names(change.by))}"

    def _later(self, delay: int) -> str:
        return f"{delay} {self._table.every}{'' if delay == 1 else 's'} later"


def _typical(misses: pd.Series) -> float:
    return float(np.sqrt((misses**2).mean()))


def _figures(size: float, count: int) -> str:
    """Rounded to ``count`` figures, and never written like 3.7e+02."""
    rounded = f"{size:.{count}g}"
    return f"{float(rounded):,.0f}" if "e+" in rounded else rounded


def _clock(hour: int) -> str:
    return {0: "midnight", 12: "noon"}.get(hour, f"{hour % 12} {'am' if hour < 12 else 'pm'}")


# --- what the agent is asked --------------------------------------------------------------


def _directions(column: str, target: str) -> tuple[str, str, str, str]:
    return f"{column} could affect {target}", f"{column} is a result of {target}", "neither", "cannot_tell"


def _results_tool(target: str, columns: tuple[str, ...]) -> dict[str, Any]:
    return tool(
        "leave_out",
        f"Is any column a result of {target}? A result would make the regression look good and mean nothing, so code "
        "leaves it out. If a column could affect it and also be affected by it, choose the stronger direction. Do not guess.",
        {column: {
            "type": "object", "additionalProperties": False, "required": ["reason", "direction"],
            "properties": {"reason": text("Why, from what you know."),
                           "direction": {"type": "string", "enum": list(_directions(column, target))}},
        } for column in columns},
    )


def _experiment_tools(columns: tuple[str, ...], every: Every) -> list[dict[str, Any]]:
    why = text("Which miss this could explain, and what you know about the world that makes it likely.")
    column = {"type": "string", "enum": list(columns)}
    tools = [
        tool("delay", f"The column acts later, not in the same {every}.", {
            "why": why, "column": column, f"{every}s": {"type": "integer", "minimum": 0, "maximum": LONGEST_DELAY}}),
        tool("curve", "The column's effect is a curve, for example much stronger at high values.", {
            "why": why, "column": column}),
        tool("split", f"The column's effect is not the same in every {every}. It differs by {TIME[every]}"
             f"{' (November to April, and May to October)' if every == 'month' else ''}, or where another column is high or low.",
             {"why": why, "column": column, "by": {"type": "string", "enum": [TIME[every], *columns]}}),
    ]
    if len(columns) > 1:
        tools.append(tool("together", "Two columns strengthen or weaken each other, the more so the higher both are.", {
            "why": why, "column": column, "by": column}))
    return tools


def _conclude_tool() -> dict[str, Any]:
    return tool("conclude", "Sum up what you learned, before the final test.", {
        "explanation": text("What probably explains the column, and what stayed unexplained."),
        "would_disprove": text("What we would see, in any data, if that explanation were wrong."),
    })
