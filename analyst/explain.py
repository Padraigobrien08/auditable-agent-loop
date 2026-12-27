"""
What goes with one column?

Starts from a plain regression on every other column, then goes deeper one experiment at a time. Each
round, code shows where the regression misses, the agent picks one change, and code keeps it only if
it predicts years left out of the fit better. What is left is tested once on later months that neither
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
from .regression import LONGEST_DELAY, TIME_OF_YEAR, Change, Regression, Spec
from .workbench import ToolError

#: Raise it when the instructions or what the tools report change.
PROMPT_VERSION = 1
MOST_EXPERIMENTS = 4
_ALLOWED = 0.05
_WORST_PERIODS = 3

_PROMPT = """\
You are explaining one column of a table of monthly data. Code has fitted a regression on the other \
columns and does all the calculation. You do what code cannot: use what you know about the world to \
choose what to try next. Answer each question by calling the tool you are given.

Each experiment makes one change. Code keeps it only if it predicts years left out of the fit \
clearly better. You see earlier months only. What is left is tested later on months you have not seen.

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
        self._regression = Regression(table.frame, target, len(table.explored))
        self._spec = Spec(tuple(c for c in table.columns if c != target))
        self._left_out: list[str] = []
        self._tried: list[Change] = []
        self._explanation: str | None = None
        self._would_disprove: str | None = None
        super().__init__("a1", _PROMPT, {
            "months": _span(table.explored), "column_to_explain": target,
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
                yield from self.require(_experiment_tools(self._spec.columns), self._experiment)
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
        try:
            change = Change(
                name, str(arguments.get("column", "")), str(arguments.get("by", "")),  # type: ignore[arg-type]
                int(arguments.get("months", 0)),
            )
        except (TypeError, ValueError) as exc:
            raise ToolError("months must be a whole number.") from exc
        if change in self._tried:
            raise ToolError("You already tried that. Choose something else.")
        changed = self._spec.plus(change)
        verdict = self._regression.compare(self._spec, changed)
        self._tried.append(change)
        if verdict.better:
            self._spec = changed
        result = "Kept" if verdict.better else "Not kept"
        if verdict.better:
            comment = "clearly better on years left out of the fit"
        elif verdict.after < verdict.before:
            comment = "a little better, but no more than luck could do"
        else:
            comment = "no better on years left out of the fit"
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
            f"Typical miss {self._miss(_typical(misses))} on years left out of the fit, against "
            f"{self._miss(_typical(plain))} from the time of year alone."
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
            "typical_miss_when": self._by_group(misses),
        }
        self.tell({"regression_now": summary, **shown})
        return self.step(name, by="code", why=why, summary=summary, result=shown)

    def _worst_periods(self, misses: pd.Series) -> list[str]:
        """The years with the largest average miss, leaving out any next to one already listed."""
        yearly = misses.groupby(misses.index.str[:4].astype(int)).mean()
        worst: list[int] = []
        for year in yearly.abs().sort_values(ascending=False).index:
            if all(abs(year - other) > 1 for other in worst) and len(worst) < _WORST_PERIODS:
                worst.append(year)
        return [
            f"{year}: {self._amount(abs(yearly[year]))} {'higher' if yearly[year] > 0 else 'lower'} than the regression says"
            for year in worst
        ]

    def _by_group(self, misses: pd.Series) -> dict[str, str]:
        groups = {}
        known = self._table.explored.index.isin(misses.index)
        for by in (TIME_OF_YEAR, *self._spec.columns):
            high = self._regression.high(self._spec, by)[: len(known)][known]
            first, second = self._group_names(by)
            groups[first] = self._miss(_typical(misses[high]))
            groups[second] = self._miss(_typical(misses[~high]))
        return groups

    # --- the later months ---------------------------------------------------------------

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
                    f"{detail} {_start(self._label(still[0]))} changed much less in the later months, so they can’t show it."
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
            f"against {self._miss(overall.before)} from the time of year alone.",
            claims=claims, left_out=[self._label(c) for c in self._left_out], experiments=len(self._tried), kept=len(kept),
            explored=_span(table.explored), held_back=_span(table.held_back),
            explanation=self._explanation, would_disprove=self._would_disprove,
        )

    # --- wording ------------------------------------------------------------------------

    def _label(self, column: str) -> str:
        return self._table.columns[column].label

    def _amount(self, size: float) -> str:
        return f"{abs(size):.2g} {self._table.columns[self._target].unit}".strip()

    def _miss(self, size: float) -> str:
        """One more figure than an effect, so a small improvement can be seen."""
        return f"{size:.3g} {self._table.columns[self._target].unit}".strip()

    def _headline(self, column: str) -> str:
        higher = "higher" if self._regression.effect(self._spec, column) > 0 else "lower"
        delay = self._spec.delay(column)
        later = f" {_months(delay)} later" if delay else ""
        return f"When {self._label(column)} is high, {self._label(self._target)} tends to be {higher}{later}."

    def _size(self, column: str) -> str:
        """The change that goes with a typical swing, within each group if the two groups differ."""
        effect, spec = self._regression.effect, self._spec
        size = f"A typical swing goes with {self._signed(effect(spec, column))}"
        for change in dict.fromkeys(spec.changes):
            if change.kind in ("split", "together") and column in (change.column, change.by):
                by = change.by if column == change.column else change.column
                if change.kind == "split" and column != change.column:
                    continue
                high = self._regression.high(spec, by)
                first, second = self._group_names(by)
                size += f"; {self._signed(effect(spec, column, high))} {first} and {self._signed(effect(spec, column, ~high))} {second}"
        note = ""
        if just_a_trend(self._table.explored, column):
            note = f" But {self._label(column)} is so close to a smooth trend that anything else with a trend would fit as well."
        return f"{size}, with the other columns held steady.{note}"

    def _signed(self, size: float) -> str:
        return f"{self._amount(size)} {'more' if size > 0 else 'less'}"

    def _group_names(self, by: str) -> tuple[str, str]:
        if by == TIME_OF_YEAR:
            return "from November to April", "from May to October"
        return f"when {self._label(by)} is high", f"when {self._label(by)} is low"

    def _describe(self, change: Change) -> str:
        column = self._label(change.column)
        if change.kind == "delay":
            return f"{column} counts {_months(change.delay)} later" if change.delay else f"{column} counts in the same month"
        if change.kind == "curve":
            return f"the effect of {column} is a curve, not a straight line"
        if change.kind == "together":
            return f"{column} and {self._label(change.by)} act together"
        other = "the time of year" if change.by == TIME_OF_YEAR else f"whether {self._label(change.by)} is high or low"
        return f"the effect of {column} depends on {other}"


def _typical(misses: pd.Series) -> float:
    return float(np.sqrt((misses**2).mean()))


def _months(count: int) -> str:
    return "1 month" if count == 1 else f"{count} months"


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


def _experiment_tools(columns: tuple[str, ...]) -> list[dict[str, Any]]:
    why = text("Which miss this could explain, and what you know about the world that makes it likely.")
    column = {"type": "string", "enum": list(columns)}
    tools = [
        tool("delay", "The column acts later, not in the same month.", {
            "why": why, "column": column, "months": {"type": "integer", "minimum": 0, "maximum": LONGEST_DELAY}}),
        tool("curve", "The column's effect is a curve, for example much stronger at high values.", {
            "why": why, "column": column}),
        tool("split", "The column's effect differs between two groups of months: where another column is high or low, or "
             "November to April and May to October.", {
                 "why": why, "column": column, "by": {"type": "string", "enum": [TIME_OF_YEAR, *columns]}}),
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
