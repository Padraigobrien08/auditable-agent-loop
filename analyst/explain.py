"""
What goes with one column?

Starts from a plain regression on every other column, then goes deeper one experiment at a time, keeping
a change only if it predicts time left out of the fit better. Either code tries every experiment each
round, or the agent picks one. When code does, the agent is asked for what code cannot know: what the
results mean, and what happened in the periods the regression gets most wrong. What is left is tested
once on a later period that neither the agent nor any earlier step has used.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any, Literal

import numpy as np
import pandas as pd

from .conversation import Conversation, text, tool
from .events import Claim, Event, Explanation, OddPeriod
from .insights import Table, _span, _start
from .investigator import Budget, Model, ModelUnavailable
from .patterns import IdeaError, just_a_trend, swing
from .records import DayRecord
from .regression import HOUR_OF_DAY, LONGEST_DELAY, TIME, TIME_OF_YEAR, Change, Every, Regression, Spec, Verdict
from .workbench import ToolError

#: Raise it when the instructions or what the tools report change.
PROMPT_VERSION = 8
MOST_EXPERIMENTS = 4
_ALLOWED = 0.05
_WORST_PERIODS = 3
#: How many the agent is asked about. More than are shown, so that two alike do not look like a pattern.
_ASKED_ABOUT = 6
_FEWEST_HOURS, _FEWEST_MATCHING = 12, 3
#: How the stretches left out of a fit, and what the time alone explains, are put into words.
_STRETCHES: dict[Every, str] = {"month": "years", "hour": "weeks"}
_ALONE: dict[Every, str] = {"month": "the time of year alone", "hour": "the hour and the month alone"}

_PROMPT = """\
You are explaining one column of a table with one row for every {every}. Code has fitted a regression on the other \
columns and does all the calculation. You do what code cannot: use what you know about the world. Answer \
each question by calling the tool you are given.

Each experiment makes one change to the regression. Code keeps it only if it predicts {stretches} left out \
of the fit clearly better. {who} You see an earlier period only. What is left is tested on a later one.

Write in one or two short, plain sentences for someone who is not a statistician. Name the real \
events or mechanisms you have in mind. Say when something is your guess. A regression shows what goes \
together, not what causes what. Do not state a number unless a tool gave it to you.
"""


Chooser = Literal["code", "agent"]
_WHO: dict[str, str] = {
    "code": "Code tries every experiment. You say what the results mean and what happened in odd periods.",
    "agent": "You choose what to try next.",
}


def explain(table: Table, target: str, budget: Budget, model: Model, chooser: Chooser = "code") -> Iterator[Event]:
    """Yield each step as it finishes. The last event is an ``explanation``."""
    if target not in table.columns:
        raise IdeaError(f"There is no column called {target}.")
    for seq, event in enumerate(_Explainer(
        table, target, budget.max_cost_usd, model, chooser, _PROMPT.format(every=table.every, stretches=_STRETCHES[table.every], who=_WHO[chooser]),
    ).run(), 1):
        yield event.model_copy(update={"seq": seq})


class _Explainer(Conversation):
    prompt_version = PROMPT_VERSION
    #: Whether it is shown the worst periods after each change.
    shows_worst = True

    def __init__(self, table: Table, target: str, limit: float, model: Model, chooser: str, prompt: str) -> None:
        self._table, self._target, self._chooser = table, target, chooser
        self._regression = Regression(table.frame, target, len(table.explored), table.every)
        self._spec = Spec(tuple(c for c in table.columns if c != target))
        self._left_out: list[str] = []
        self._tried: list[Change] = []
        self._experiments = 0
        self._odd: list[OddPeriod] = []
        self._meanings: dict[str, str] = {}
        #: Columns the agent has made, and what each is in words.
        self._made: dict[str, str] = {}
        self._gaps: list[str] = []
        self._explanation: str | None = None
        self._would_disprove: str | None = None
        super().__init__("a1", prompt, {
            "period": _span(table.explored), "column_to_explain": target,
            "columns": {name: {"about": c.about, "unit": c.unit} for name, c in table.columns.items()},
        }, limit, model)

    def run(self) -> Iterator[Event]:
        yield self.step("start", by="code").model_copy(
            update={"kind": "started", "arguments": {"prompt_version": self.prompt_version, "target": self._target, "chooser": self._chooser}}
        )
        reached = True
        try:
            yield from self.require([_results_tool(self._target, self._spec.columns)], self._leave_out)
        except ModelUnavailable:
            reached = False
        yield self._start_event()
        try:
            yield from self._investigate(reached)
            if reached:
                self.tell({"before_you_sum_up": self._what_counts()})
                yield from self.require([_conclude_tool()], self._conclude)
        except ModelUnavailable:
            reached = False
        if not reached:
            yield self.step("conclude", ok=False, summary="The model could not be reached, so it said nothing more.")
        yield self.step("answer", by="code").model_copy(
            update={"kind": "explanation", "tool": None, "explanation": self._answer()}
        )

    def _what_counts(self) -> dict[str, list[str]]:
        """So that the summing up does not credit columns the evidence does not. Earlier period only."""
        helps = {c: self._regression.compare(self._spec.without(c), self._spec).better for c in self._spec.columns}
        return {
            "clearly_helps": [self._label(c) for c, yes in helps.items() if yes],
            "no_clear_sign_it_matters": [self._label(c) for c, yes in helps.items() if not yes],
        }

    def _investigate(self, reached: bool) -> Iterator[Event]:
        if self._chooser == "code":
            if self._spec.columns:
                yield from self._search()
            if reached:
                yield from self._ask_what_it_means()
        elif reached and self._spec.columns:
            yield from self._let_agent_choose()

    def _let_agent_choose(self) -> Iterator[Event]:
        for _ in range(MOST_EXPERIMENTS):
            before = len(self._tried)
            yield from self.require(_experiment_tools(self._spec.columns, self._table.every), self._experiment)
            if len(self._tried) == before:
                return  # Out of money, or no usable answer.
            if self._tried[-1] in self._spec.changes:
                yield self._look()

    def _search(self, allowed: float = _ALLOWED) -> Iterator[Event]:
        """Code tries every experiment, keeps the one that predicts best, and looks again."""
        for _ in range(MOST_EXPERIMENTS):
            summary, result = self._search_round(allowed)
            yield self.step("search", by="code", summary=summary, result=result)
            if not result["kept"]:
                return

    def _search_round(self, allowed: float = _ALLOWED) -> tuple[str, dict[str, Any]]:
        tried, clear = self._regression.best(self._spec, allowed)
        self._experiments += tried
        if not clear:
            return f"Tried {tried} experiments. None clearly helps, allowing for how many were tried.", {"tried": tried, "kept": False}
        change, verdict = clear[0]
        self._spec = self._spec.plus(change)
        return (
            f"Tried {tried} experiments. {len(clear)} clearly {'helps' if len(clear) == 1 else 'help'}, allowing for how many "
            f"were tried. Kept the best: {self._describe(change)}. Typical miss {self._miss(verdict.before)} before, {self._miss(verdict.after)} after.",
            {"tried": tried, "kept": True, "change": self._describe(change)},
        )

    def _ask_what_it_means(self) -> Iterator[Event]:
        if self._spec.changes:
            yield self._look()
            kept = {f"result_{n}": change for n, change in enumerate(dict.fromkeys(self._spec.changes), 1)}
            told = {name: f"{_start(self._describe(c))}. {self._size(c.column)}" for name, c in kept.items()}
            self.tell({"kept": told})

            def explain_results(_: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
                if set(arguments) != set(kept):
                    raise ToolError(f"Answer for exactly these: {', '.join(kept)}.")
                for name, answer in arguments.items():
                    if words := self.checked(answer):
                        self._meanings[f"{_start(self._describe(kept[name]))}."] = words
                return "Said what each result means.", {"meanings": dict(self._meanings)}

            yield from self.require([_meaning_tool(list(kept))], explain_results)
        yield from self._ask_what_happened()

    def _ask_what_happened(self) -> Iterator[Event]:
        self._odd = self._odd_periods(_ASKED_ABOUT)
        days = {f"period_{n}": period for n, period in enumerate(self._odd, 1)}
        self.tell({"worst_misses": {
            name: f"{p.when}: {p.miss}. {p.seen}{f' {p.source} recorded: {p.record}' if p.record else ''}".strip()
            for name, p in days.items()
        }})
        levels = _SURE if any(p.record for p in self._odd) else _SURE[1:]

        def name_events(_: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            if set(arguments) != set(days):
                raise ToolError(f"Answer for exactly these: {', '.join(days)}.")
            for name, answer in arguments.items():
                sure = answer.get("sure") if isinstance(answer, dict) else None
                if sure not in levels:
                    raise ToolError(f"For {name}, sure must be one of {', '.join(levels)}.")
                event = None if sure == "no_idea" else self.checked(answer.get("event"))
                if sure == "recorded":
                    # Not refused, since asking again costs money. Agents say this of every day, even an ordinary one.
                    sure = self._how_sure(days[name], event)
                    event = None if sure == "no_idea" else event
                days[name].sure = sure  # type: ignore[assignment]
                days[name].event = event
            recorded = sum(p.sure == "recorded" and p.event is not None for p in self._odd)
            known = sum(p.sure == "know" and p.event is not None for p in self._odd)
            guessed = sum(p.sure == "guess" and p.event is not None for p in self._odd)
            found = f"Found something in the records for {recorded} of {len(days)}. " if len(levels) == len(_SURE) else ""
            return f"{found}Says it knows what happened in {known} of {len(days)}, and guesses {guessed}.", {
                "odd_periods": [p.model_dump() for p in self._odd]
            }

        yield from self.require([_events_tool(list(days), levels)], name_events)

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
        kept = verdict.p < self._bar() and self._regression.needed(self._spec, change)
        outcome = self._outcome(kept, verdict)
        self._tried.append(change)
        self._experiments += 1
        if kept:
            self._spec = changed
        return outcome, {"kept": kept, "change": self._describe(change), "p": verdict.p}

    def _bar(self) -> float:
        """How unlikely luck must be before the next change is kept."""
        return _ALLOWED

    def _outcome(self, kept: bool, verdict: Verdict) -> str:
        result = "Kept" if kept else "Not kept"
        if kept:
            comment = f"clearly better on {_STRETCHES[self._table.every]} left out of the fit"
        elif verdict.p < self._bar():
            comment = "it helps, but leaving the column out altogether predicts about as well"
        elif verdict.after < verdict.before:
            comment = "a little better, but no more than luck could do"
        else:
            comment = f"no better on {_STRETCHES[self._table.every]} left out of the fit"
        return f"{result}: {comment}. Typical miss {self._miss(verdict.before)} before, {self._miss(verdict.after)} after."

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
        shown = {
            "says": [f"{self._headline(c)} {self._size(c)}" for c in self._spec.columns],
        }
        if self.shows_worst:
            shown["worst_periods"] = [f"{p.when}: {p.miss}" for p in self._odd_periods(_WORST_PERIODS)]
        self.tell({"regression_now": summary, **shown})
        return self.step(name, by="code", why=why, summary=summary, result=shown)

    def _odd_periods(self, count: int, where: np.ndarray | None = None) -> list[OddPeriod]:
        """
        The years, or days, with the largest average miss, leaving out any next to one already listed. With
        ``where``, only those rows count.
        """
        hourly, misses = self._table.every == "hour", self._regression.misses(self._spec)
        if where is not None:
            misses = misses[pd.Series(where, index=self._table.frame.index).reindex(misses.index).to_numpy(bool)]
        periods = misses.groupby(pd.PeriodIndex(misses.index, freq="D" if hourly else "Y"))
        average = periods.mean()[periods.count() >= (1 if not hourly else _FEWEST_HOURS if where is None else _FEWEST_MATCHING)]
        worst: list[pd.Period] = []
        for period in average.abs().sort_values(ascending=False).index:
            if all(abs((period - other).n) > 1 for other in worst) and len(worst) < count:
                worst.append(period)
        records = [self._record_of(str(period)) for period in worst]
        return [
            OddPeriod(
                when=period.strftime("%A %-d %B %Y" if hourly else "%Y"), seen=self._seen_in(str(period)),
                record=record.words if record else None, source=self._table.records.source if record and self._table.records else None,
                miss=f"{self._amount(average[period])} {'higher' if average[period] > 0 else 'lower'} than the regression says",
            )
            for period, record in zip(worst, records, strict=True)
        ]

    def _record_of(self, day: str) -> DayRecord | None:
        """What was recorded on a day in the earlier period. Later days are never read."""
        early, records = self._table.explored.index, self._table.records
        return records.on(day, str(early[0])[:10], str(early[-1])[:10]) if records else None

    def _how_sure(self, period: OddPeriod, event: str | None) -> str:
        """
        What an event that the agent calls recorded should be called. If nothing stands out that day, its only
        ground is gone. If it has a name the record does not, that came from somewhere else, so it is a guess.
        """
        record = self._record_of(f"{pd.Timestamp(period.when):%Y-%m-%d}") if period.record else None
        if record is None or not record.unusual or event is None:
            return "no_idea"
        about = self._table.columns[self._target].about
        known = set(re.findall(r"[a-z]+", f"{record.words} {period.when} {period.source} {about}".lower()))
        # A capital at the start of a sentence need not be a name.
        names = re.findall(r"(?<![.!?] )(?<!^)\b[A-Z][A-Za-z]+", event)
        return "recorded" if all(name.lower() in known for name in names) else "guess"

    def _seen_in(self, period: str) -> str:
        """The other columns in that day or year, as the table has them."""
        rows = self._table.explored[self._table.explored.index.str.startswith(period)]
        parts = []
        for name in self._spec.columns:
            column, share = self._table.columns[name], float(rows[name].mean())
            if np.isnan(share):
                continue
            if column.yes:
                part = column.yes if share == 1 else column.no if share == 0 else f"{column.yes} for {share:.0%} of the time"
            else:
                part = f"{column.label} {_figures(share, 3)} {column.unit}".strip()
            parts.append(part)
        return f"{_start(', '.join(parts))}." if parts else ""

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
        for claim in claims:
            # A result that did not hold up means nothing, whatever the agent made of it.
            claim.meaning = (self._meanings.get(claim.headline) or None) if claim.status == "held_up" else None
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
            claims=claims, left_out=[self._label(c) for c in self._left_out], experiments=self._experiments, odd_periods=self._odd, gaps=self._gaps,
            kept=len(kept) + sum(c in self._made for c in spec.columns),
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


_SURE = ("recorded", "know", "guess", "no_idea")


def _meaning_tool(names: list[str]) -> dict[str, Any]:
    return tool("explain_results", "Say what each result means: who or what in the real world probably behaves like this, and why.", {
        name: text("One or two plain sentences. Do not repeat the numbers.") for name in names
    })


def _events_tool(names: list[str], levels: tuple[str, ...]) -> dict[str, Any]:
    from_records = (
        "recorded: something stands out in the records shown for that day, and it could change what people did. Use only "
        "what they say. If nothing stands out, choose one of the others. "
        if "recorded" in levels else ""
    )
    return tool(
        "name_events",
        "What happened in each of these periods? Think of real events there and then: storms, holidays, closures, "
        "eruptions, strikes, celebrations. Give the event's name if you have one. " + from_records + "know: you remember the event and "
        "its date. guess: it fits, but you do not remember it. no_idea: nothing comes to mind. Do not make one up.",
        {name: {
            "type": "object", "additionalProperties": False, "required": ["event", "sure"],
            "properties": {"event": text("What happened, in one sentence. Empty if you have no idea."),
                           "sure": {"type": "string", "enum": list(levels)}},
        } for name in names},
    )


def _conclude_tool() -> dict[str, Any]:
    return tool("conclude", "Sum up what you learned, before the final test. Go by what clearly helps. Do not credit "
                "anything with no clear sign that it matters.", {
        "explanation": text("What probably explains the column, and what stayed unexplained."),
        "would_disprove": text("What we would see, in any data, if that explanation were wrong."),
    })
