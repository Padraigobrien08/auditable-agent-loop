"""
What goes with one column, when the agent chooses its own way.

The agent looks at any day it likes, makes new columns out of what it knows, tests changes, lets code
search, and stops when it wants. The rules of evidence are fixed in code: every try is counted and must
pass a bar that rises with the count, and what is left is tested once on a later period nobody has seen.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import pandas as pd

from .conversation import text, tool
from .events import Event
from .explain import _ALLOWED, _STRETCHES, MOST_EXPERIMENTS, _clock, _experiment_tools, _Explainer, _figures
from .insights import Column, Table, _span, _start
from .investigator import Budget, Model
from .patterns import IdeaError
from .regression import Every, Spec
from .workbench import ToolError

#: The agent's own ideas, and turns of any kind.
MOST_TRIES, MOST_TURNS = 12, 24
#: Half the chance of being fooled is for the agent's ideas, and half for code's searches.
_SHARE = _ALLOWED / 2
#: A new column must be yes, and no, on this many separate days or months, or there is nothing to learn from.
_FEWEST: dict[Every, int] = {"hour": 5, "month": 10}
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
#: What a new column can use besides other columns, with the first and last value of each.
_TIMES: dict[Every, dict[str, tuple[int, int]]] = {
    "hour": {"hour": (0, 23), "weekday": (1, 7), "day_of_month": (1, 31), "month": (1, 12)},
    "month": {"month": (1, 12)},
}

_PROMPT = """\
You are investigating one column of a table with one row for every {every}: what goes with it, and why it is \
sometimes far from what you would expect. Code has fitted a regression on the other columns and does all the \
calculation. You decide what to do next, one tool call at a time, from what you have just seen.

You can look closely at a {period}, make a new column out of what you know about the world, test a change to the \
regression, or let code search every simple change. The search cannot make new columns, so that is where you add \
most. Follow up what surprises you. If a miss reminds you of a real event or habit, ask what else it would show \
up in, make a column for that, and test it.

Code keeps a change only if it predicts {stretches} left out of the fit clearly better. You have {tries} tries of \
your own, and each one makes the bar higher for the next, so start with your best idea. Looking is free. {records}The search \
does not use up your tries. You see an earlier period only. What is left is tested on a later one.

Write in one or two short, plain sentences for someone who is not a statistician. Say when something is your \
guess. A regression shows what goes together, not what causes what. Do not state a number in words unless a tool \
gave it to you.
"""


def explore(table: Table, target: str, budget: Budget, model: Model) -> Iterator[Event]:
    """Yield each step as it finishes. The last event is an ``explanation``."""
    if target not in table.columns:
        raise IdeaError(f"There is no column called {target}.")
    for seq, event in enumerate(_Explorer(table, target, budget.max_cost_usd, model).run(), 1):
        yield event.model_copy(update={"seq": seq})


@dataclass(frozen=True)
class Condition:
    """Rows where a column, or a time, is from ``low`` to ``high``, both included."""

    on: str
    low: float
    high: float


def with_column(table: Table, name: str, values: np.ndarray, definition: str) -> Table:
    """The table with a yes or no column that an agent made."""
    label = f"“{name.replace('_', ' ')}”"
    column = Column(label, "", definition, f"when it is {label}", f"when it is not {label}")
    return replace(table, frame=table.frame.assign(**{name: values}), columns={**table.columns, name: column})


class _Explorer(_Explainer):
    prompt_version = 2
    #: Its chance of being fooled by its own ideas, how many it gets, and turns of any kind.
    share, most_tries, most_turns = _SHARE, MOST_TRIES, MOST_TURNS

    def __init__(self, table: Table, target: str, limit: float, model: Model, chooser: str = "free", prompt: str = _PROMPT) -> None:
        super().__init__(table, target, limit, model, chooser, prompt.format(
            every=table.every, period="day" if table.every == "hour" else "year",
            stretches=_STRETCHES[table.every], tries=self.most_tries, records=self._about_records(table),
            hour_or_season="hour" if table.every == "hour" else "time of year",
        ))
        self._searched: list[Spec] = []
        self._tried_by_code = 0
        self._usable = self._stopped = False
        self._to_show: dict[str, Any] | None = None
        #: Why the agent tried each thing, said before it saw the result.
        self._reasons: dict[str, str] = {}

    def _about_records(self, table: Table) -> str:
        return f"You can also look up what {table.records.source} recorded on one day. " if table.records else ""

    # --- the loop -----------------------------------------------------------------------

    def _investigate(self, reached: bool) -> Iterator[Event]:
        if not reached:
            return
        yield from self._loop()
        self._explain_what_is_kept()
        yield from self._ask_what_happened()

    def _loop(self) -> Iterator[Event]:
        self.tell({"what_columns_look_like": self._ranges()})
        for _ in range(self.most_turns):
            if self._must_stop():
                return
            before, self._usable = self._spec, False
            for event in self.require(self._tools(), self._act):
                if event.ok and event.why and event.result.get("kept") and event.tool != "search":
                    self._reasons[event.result["change"]] = event.why
                yield event
            if self._stopped or not self._usable:
                break
            if self._to_show:
                self.tell(self._to_show)
                self._to_show = None
            if self._spec != before:
                yield self._look()

    def _must_stop(self) -> bool:
        return False

    def _may_stop(self) -> bool:
        return self._experiments > 0

    def _explain_what_is_kept(self) -> None:
        """What each result means is why the agent tried it, which it said before it saw the result."""
        for name in (c for c in self._made if c in self._spec.columns):
            self._meanings[self._headline(name)] = self._reasons.get(self._new_column(name), "")
        for change in self._spec.changes:
            self._meanings[f"{_start(self._describe(change))}."] = self._reasons.get(self._describe(change), "")

    def _tools(self) -> list[dict[str, Any]]:
        tools = [self._look_tool(), *([self._look_up_tool()] if self._table.records else [])]
        if self._own_tries < self.most_tries:
            tools.append(self._column_tool())
            if self._spec.columns:
                tools += _experiment_tools(self._spec.columns, self._table.every)
        if self._may_search():
            tools.append(tool(
                "search", "Code tries every delay, curve, split and pair on the columns now in the regression, and keeps "
                "the best if it clearly helps.", {"why": text("Why now.")}))
        tools.append(tool("stop", "Stop investigating, when you have no good idea left.", {"why": text("Why stop here.")}))
        return tools

    def _act(self, name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if name == "look_at":
            answer = self._look_at(arguments)
        elif name == "look_up":
            answer = self._look_up(arguments)
        elif name == "make_column":
            answer = self._make_column(arguments)
        elif name == "search":
            answer = self._search_once()
        elif name == "stop":
            if not self._may_stop():
                raise ToolError("Nothing has been tried yet. Try your best idea first, or let code search.")
            self._stopped, answer = True, ("Stopped looking.", {})
        else:
            answer = self._counted(*self._experiment(name, arguments))
        self._usable = True
        return answer

    # --- the bar ------------------------------------------------------------------------

    @property
    def _own_tries(self) -> int:
        return self._experiments - self._tried_by_code

    def _bar(self) -> float:
        """The k-th idea must pass a bar k times as strict as the first. All of them add up to the share."""
        return self.share / ((self._own_tries + 1) * sum(1 / k for k in range(1, self.most_tries + 1)))

    def _counted(self, summary: str, result: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return f"{summary} That was try {self._own_tries} of {self.most_tries}.", result

    # --- what the agent can do -----------------------------------------------------------

    def _may_search(self) -> bool:
        return bool(self._spec.columns) and self._spec not in self._searched and len(self._searched) < MOST_EXPERIMENTS

    def _search_once(self) -> tuple[str, dict[str, Any]]:
        self._searched.append(self._spec)
        before = self._experiments
        summary, result = self._search_round(_SHARE / MOST_EXPERIMENTS)
        self._tried_by_code += self._experiments - before
        return summary, result

    def _look_at(self, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        hourly, early = self._table.every == "hour", self._table.explored
        when = str(arguments.get("when", ""))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}" if hourly else r"\d{4}", when):
            raise ToolError(f"when must look like {'2011-02-28' if hourly else '1975'}.")
        rows = early[early.index.str.startswith(when)]
        if rows.empty:
            raise ToolError(f"You can look at {_span(early)} only.")
        columns = [c for c in self._table.columns if c not in self._left_out and c != self._target]
        shown = pd.DataFrame({"actual": rows[self._target], "expected": rows[self._target] - self._regression.misses(self._spec).reindex(rows.index)})
        lines = []
        for row, (index, both) in zip(rows.to_dict("records"), shown.iterrows(), strict=True):
            at = _clock(int(str(index)[11:13])) if hourly else _MONTHS[int(str(index)[5:7]) - 1]
            values = ", ".join(self._value(c, row[c]) for c in columns if not np.isnan(row[c]))
            actual, expected = (("unknown" if np.isnan(v) else _figures(v, 3)) for v in (both["actual"], both["expected"]))
            lines.append(f"{at}: {actual}, expected {expected}. {_start(values)}." if values else f"{at}: {actual}, expected {expected}.")
        known = shown.dropna()
        if known.empty:
            raise ToolError("Nothing was recorded then.")
        name = pd.Period(when, freq="D").strftime("%A %-d %B %Y") if hourly else when
        gap = known["actual"].mean() - known["expected"].mean()
        self._to_show = {"looked_at": name, "rows": lines}
        return (
            f"{name}: {self._miss(known['actual'].mean())} on average, "
            f"{self._amount(gap)} {'more' if gap > 0 else 'less'} than expected.",
            {"rows": lines},
        )

    def _look_up(self, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        when, records = str(arguments.get("when", "")), self._table.records
        if records is None or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):
            raise ToolError("when must look like 2011-02-28.")
        if (record := self._record_of(when)) is None:
            raise ToolError(f"There is no record of that day. You can look up {_span(self._table.explored)} only.")
        name = pd.Period(when, freq="D").strftime("%A %-d %B %Y")
        self._to_show = {"looked_up": name, "source": records.source, "record": record.lines}
        return f"{name}: {record.lines[0]}", {"rows": list(record.lines), "source": records.source, "unusual": record.unusual}

    def _value(self, column: str, value: float) -> str:
        about = self._table.columns[column]
        return (about.yes if value else about.no) if about.yes else f"{about.label} {_figures(value, 3)} {about.unit}".strip()

    def _make_column(self, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        name = str(arguments.get("name", "")).strip().lower().replace(" ", "_")
        if not re.fullmatch(r"[a-z][a-z_]{1,30}", name) or name in self._table.columns or name in _TIMES["hour"]:
            raise ToolError("Give the column a new, short name, in letters only.")
        conditions, any_of = self._conditions(arguments.get("conditions")), arguments.get("match") == "any"
        parts = [self._rows_where(c) for c in conditions]
        values = np.max(parts, axis=0) if any_of else np.min(parts, axis=0)
        frame, early = self._table.frame, len(self._table.explored)
        periods = frame.index[:early].str[:10]
        fewest, what = _FEWEST[self._table.every], "days" if self._table.every == "hour" else "months"
        for answer, wanted in (("yes", 1.0), ("no", 0.0)):
            if (count := periods[values[:early] == wanted].nunique()) < fewest:
                raise ToolError(f"That is {answer} on only {count} {what}. It must be on at least {fewest}. Use wider limits.")
        for other in self._table.columns:
            if np.array_equal(values[:early], frame[other].to_numpy(float)[:early], equal_nan=True):
                raise ToolError(f"That is the same as {other}.")

        definition = (" or " if any_of else " and ").join(self._in_words(c) for c in conditions)
        self._table = with_column(self._table, name, values, definition)
        self._regression = self._regression.on(self._table.frame)
        self._made[name] = definition
        changed = replace(self._spec, columns=(*self._spec.columns, name))
        misses = self._regression.misses(self._spec).reindex(self._table.explored.index)
        average = misses[values[:early] == 1].mean()
        verdict = self._regression.compare(self._spec, changed)
        kept = verdict.p < self._bar()
        outcome = self._outcome(kept, verdict)
        self._experiments += 1
        if kept:
            self._spec = changed
        where = "" if np.isnan(average) else (
            f" Until now those rows were {self._amount(average)} {'higher' if average > 0 else 'lower'} than expected, on average."
        )
        summary, result = self._counted(
            f"{outcome}{where}", {"kept": kept, "change": self._new_column(name), "p": verdict.p},
        )
        if not kept:
            self._to_show = {"note": f"{name} is not in the regression, but you can still use it to make another column."}
        return summary, result

    def _new_column(self, name: str) -> str:
        return f"a new column, {self._label(name)}: {self._made[name]}"

    def _conditions(self, given: Any) -> list[Condition]:
        allowed = [*_TIMES[self._table.every], *self._usable_columns()]
        if not isinstance(given, list) or not 1 <= len(given) <= 4:
            raise ToolError("Give one to four conditions.")
        conditions = []
        for item in given:
            on = item.get("on") if isinstance(item, dict) else None
            if on not in allowed:
                raise ToolError(f"on must be one of {', '.join(allowed)}.")
            try:
                low, high = float(item["from"]), float(item["to"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ToolError("from and to must be numbers.") from exc
            if on in _TIMES[self._table.every]:
                first, last = _TIMES[self._table.every][on]
                if not all(first <= v <= last and v == int(v) for v in (low, high)):
                    raise ToolError(f"{on} goes from {first} to {last}, in whole numbers.")
            elif not low <= high:
                raise ToolError("from must not be above to.")
            conditions.append(Condition(on, low, high))
        return conditions

    def _rows_where(self, condition: Condition) -> np.ndarray:
        """1 where it is true, 0 where not, and nothing where the column is blank."""
        times = _TIMES[self._table.every]
        if condition.on in times:
            index = pd.PeriodIndex(self._table.frame.index, freq="h" if self._table.every == "hour" else "M")
            values = {"hour": "hour", "weekday": "dayofweek", "day_of_month": "day", "month": "month"}[condition.on]
            x = np.asarray(getattr(index, values), float) + (condition.on == "weekday")
            if condition.low > condition.high:  # Over midnight, or over New Year.
                return ((x >= condition.low) | (x <= condition.high)).astype(float)
        else:
            x = self._table.frame[condition.on].to_numpy(float)
        return np.where(np.isnan(x), np.nan, (x >= condition.low) & (x <= condition.high))

    def _in_words(self, condition: Condition) -> str:
        on, low, high = condition.on, condition.low, condition.high
        if on in _TIMES[self._table.every]:
            name = {
                "hour": lambda v: _clock(int(v)), "weekday": lambda v: _DAYS[int(v) - 1],
                "month": lambda v: _MONTHS[int(v) - 1], "day_of_month": lambda v: f"day {int(v)} of the month",
            }[on]
            return name(low) if low == high else f"{name(low)} to {name(high)}"
        column = self._table.columns[on]
        if on in self._made and low == high:
            return f"({self._made[on]})" if low == 1 else f"not ({self._made[on]})"
        if column.yes and low == high:
            return column.yes if low == 1 else column.no
        return f"{column.label} from {low:g} to {high:g} {column.unit}".strip()

    # --- what it is told ------------------------------------------------------------------

    def _usable_columns(self) -> list[str]:
        return [c for c in self._table.columns if c != self._target and c not in self._left_out]

    def _ranges(self) -> dict[str, str]:
        early, shown = self._table.explored, {}
        for name in self._usable_columns():
            column = self._table.columns[name]
            if column.yes:
                shown[name] = f"1 {column.yes}, 0 {column.no}. 1 in {early[name].mean():.0%} of rows"
            else:
                low, usual, often, high = (_figures(v, 3) for v in early[name].quantile([0, 0.5, 0.95, 1]))
                shown[name] = f"from {low} to {high} {column.unit}. Half are below {usual}, and 95% below {often}"
        return shown

    def _size(self, column: str) -> str:
        made = f" The agent made this column: {self._made[column]}." if column in self._made else ""
        return f"{super()._size(column)}{made}"

    def _look_tool(self) -> dict[str, Any]:
        hourly = self._table.every == "hour"
        return tool("look_at", f"See one {'day hour by hour' if hourly else 'year month by month'}: what happened, what the "
                    "regression expected, and every other column.", {
                        "why": text("What you want to find out."),
                        "when": text("The date, like 2011-02-28." if hourly else "The year, like 1975.")})

    def _look_up_tool(self) -> dict[str, Any]:
        source = self._table.records.source if self._table.records else ""
        return tool("look_up", f"See what {source} recorded on one day, and how unusual it was. It is not in the table. It "
                    "shows what else happened that day, not why the regression was wrong.", {
                        "why": text("What you want to find out."), "when": text("The date, like 2011-02-28.")})

    def _conditions_schema(self) -> dict[str, Any]:
        return {"type": "array", "minItems": 1, "maxItems": 4, "items": {
            "type": "object", "additionalProperties": False, "required": ["on", "from", "to"],
            "properties": {
                "on": {"type": "string", "enum": [*_TIMES[self._table.every], *self._usable_columns()]},
                "from": {"type": "number"}, "to": {"type": "number"},
            }}}

    def _column_tool(self) -> dict[str, Any]:
        times = "month is 1 to 12" + (
            ", hour is 0 to 23, weekday is 1 (Monday) to 7 (Sunday)" if self._table.every == "hour" else "")
        return tool(
            "make_column", "Make a yes or no column out of what you know, and test it. It is yes where all the conditions "
            f"hold, or any of them. {times[0].upper()}{times[1:]}. For a yes or no column, use 1 to 1 for yes and 0 to 0 for no. "
            "You can use columns you made before.", {
                "why": text("What in the real world this stands for, and what you expect it to do."),
                "name": text("A short name for it, in letters only, that reads well after “when it is”."),
                "conditions": self._conditions_schema(),
                "match": {"type": "string", "enum": ["all", "any"]},
            })

