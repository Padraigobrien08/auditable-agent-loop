"""
Looks through a table with no question asked.

The model proposes ideas, using what it knows about the world. Code tests each one on the earlier
months. The model then puts its best forward, and code tests those once on later months nobody has
looked at. Every idea tried is counted, and the ones that fail are reported too.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal

import pandas as pd

from .events import Event, Insight, Report
from .investigator import Budget, Model, ModelTurn, ModelUnavailable, _assistant_message, _checked, _json, _parse
from .numbers import numbers_in
from .patterns import IdeaError, Test, link, season, swing, trend
from .workbench import ToolError

#: Raise it when the instructions or what the tools report change.
PROMPT_VERSION = 1
MOST_INSIGHTS = 5
_HELD_BACK_SHARE = 1 / 3
_LONGEST_DELAY = 24
#: Chance of a false alarm allowed across everything put forward together.
_ALLOWED = 0.05

_PROMPT = """\
You are looking for interesting patterns in a table of monthly data. Nobody has asked a question. \
Use what you know about the world to think of ideas worth testing. Code does all the calculation.

Test ideas with test_link, test_season and test_trend. You see results for the earlier months only. \
Let each result shape the next idea. When two columns move together, ask whether a third explains \
it, and test that with allowing_for. Prefer ideas that would teach the reader something over ones \
that are obvious.

Every extra idea makes it likelier that one looks real by luck, so do not test every combination. \
When you have what you need, call finish with the ideas most likely to hold in later months. Code \
then tests those once on months nobody has looked at. An idea that only worked by luck will fail \
there in public.

Write "why" and "meaning" in one or two short, plain sentences for someone who is not a \
statistician. Say when something is your guess. Do not state a number unless a tool gave it to you.
"""


@dataclass(frozen=True)
class Column:
    #: As it reads in the middle of a sentence, so a name such as El Niño keeps its capitals.
    label: str
    unit: str
    about: str


@dataclass(frozen=True)
class Table:
    """One row a month, indexed by month."""

    frame: pd.DataFrame
    columns: Mapping[str, Column]

    @property
    def _explored_rows(self) -> int:
        return len(self.frame) - round(len(self.frame) * _HELD_BACK_SHARE)

    @property
    def explored(self) -> pd.DataFrame:
        return self.frame.iloc[: self._explored_rows]

    @property
    def held_back(self) -> pd.DataFrame:
        return self.frame.iloc[self._explored_rows :]


@dataclass(frozen=True)
class Idea:
    kind: Literal["link", "season", "trend"]
    column: str
    second: str = ""
    delay: int = 0
    allowing_for: tuple[str, ...] = ()
    peak: int = 0

    def test(self, frame: pd.DataFrame) -> Test:
        if self.kind == "link":
            return link(frame, self.column, self.second, self.delay, self.allowing_for)
        return season(frame, self.column, self.peak) if self.kind == "season" else trend(frame, self.column)


def _tools(columns: list[str]) -> list[dict[str, Any]]:
    column = {"type": "string", "enum": columns}
    why = {"type": "string", "description": "Why this is worth testing, given what you know and have seen."}

    def tool(name: str, description: str, properties: dict[str, Any], optional: tuple[str, ...] = ()) -> dict[str, Any]:
        return {"type": "function", "function": {"name": name, "description": description, "parameters": {
            "type": "object", "properties": properties, "additionalProperties": False,
            "required": [p for p in properties if p not in optional],
        }}}

    return [
        tool(
            "test_link",
            "Does the second column move with what the first did some months earlier? The time of year and any "
            "smooth trend are taken out of both.",
            {
                "why": why, "first": column, "second": column,
                "months_later": {"type": "integer", "minimum": 0, "maximum": _LONGEST_DELAY},
                "allowing_for": {"type": "array", "items": column, "description": "Columns that might explain it instead."},
            },
            ("allowing_for",),
        ),
        tool(
            "test_season", "Is the column highest around this month in most years?",
            {"why": why, "column": column, "highest_month": {"type": "integer", "minimum": 1, "maximum": 12}},
        ),
        tool("test_trend", "Is the column rising or falling over the years?", {"why": why, "column": column}),
        tool(
            "finish", f"Put forward up to {MOST_INSIGHTS} ideas that passed, for the final test.",
            {"best": {"type": "array", "maxItems": MOST_INSIGHTS, "items": {
                "type": "object", "additionalProperties": False, "required": ["idea", "meaning"],
                "properties": {
                    "idea": {"type": "string", "description": "Its id, such as i3."},
                    "meaning": {"type": "string", "description": "What probably explains it, and why it matters."},
                },
            }}},
        ),
    ]


def find_insights(table: Table, budget: Budget, model: Model, *, investigator: str = "a1") -> Iterator[Event]:
    """Yield each step as it finishes. The last event is a ``report`` or ``failed``."""
    yield from _Search(table, budget, model, investigator).run()


class _Search:
    def __init__(self, table: Table, budget: Budget, model: Model, name: str) -> None:
        self._table, self._budget, self._model, self._name = table, budget, model, name
        self._tried: dict[str, tuple[Idea, Test]] = {}
        self._tools = _tools(list(table.columns))
        self._seq = self._round = 0
        self._spent = 0.0
        about = {
            "months": _span(table.explored),
            "columns": {name: {"about": c.about, "unit": c.unit} for name, c in table.columns.items()},
        }
        self._seen = numbers_in(about)
        self._messages: list[dict[str, Any]] = [
            {"role": "system", "content": _PROMPT}, {"role": "user", "content": f"The table:\n{_json(about)}"},
        ]

    def run(self) -> Iterator[Event]:
        yield self._event("started", arguments={"prompt_version": PROMPT_VERSION})
        best: dict[str, str | None] | None = None
        for turn_number in range(self._budget.max_rounds):
            if self._spent >= self._budget.max_cost_usd:
                break
            if turn_number == self._budget.max_rounds - 1:
                self._messages.append({"role": "user", "content": "This is the last round. Call finish."})
            try:
                turn: ModelTurn = self._model(self._messages, self._tools)
            except ModelUnavailable:
                if not self._tried:
                    yield self._event("failed", ok=False, summary="The model could not be reached")
                    return
                break
            self._spent += turn.cost_usd
            self._round += 1
            self._messages.append(_assistant_message(turn))
            if not turn.tool_calls:
                self._messages.append({"role": "user", "content": "Use a tool. Call finish when you are done."})
            for call in turn.tool_calls:
                why, arguments, reply, error = None, {}, {}, None
                try:
                    arguments = _parse(call.arguments)
                    why = _checked(arguments.pop("why", None), self._seen)
                    if call.name == "finish":
                        best = self._chosen(arguments)
                        break
                    reply = self._try(call.name, arguments)
                except (ToolError, IdeaError) as exc:
                    error = str(exc)
                self._seen |= numbers_in(reply)
                self._messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": _json({"error": error} if error else reply)}
                )
                yield self._event(
                    "step", tool=call.name, why=why, arguments=arguments, ok=error is None,
                    summary=error or reply["result"], result=reply,
                )
            if best is not None:
                break
        if best is None:
            # Out of rounds, money or model: code puts forward the strongest itself.
            passed = sorted((t.p, i) for i, (_, t) in self._tried.items() if t.outcome == "yes")
            best = dict.fromkeys(i for _, i in passed[:MOST_INSIGHTS])
        self._round += 1
        yield self._event("report", by="code", report=self._final_test(best))

    # --- the earlier months ---------------------------------------------------

    def _try(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        idea = self._idea(tool, arguments)
        if any(idea == earlier for earlier, _ in self._tried.values()):
            raise ToolError("You have already tested that.")
        if len(self._tried) >= self._budget.max_experiments:
            raise ToolError("No tests left. Call finish.")
        test = idea.test(self._table.explored)
        name = f"i{len(self._tried) + 1}"
        self._tried[name] = (idea, test)
        words = {
            "yes": f"{self._headline(idea, test)} {self._size(idea, test)}",
            "no": "No clear sign of that.",
            "cannot_tell": f"This data can’t show that: {self._reason(test)}.",
        }
        return {"idea": name, "outcome": test.outcome, "result": words[test.outcome]}

    def _idea(self, tool: str, a: dict[str, Any]) -> Idea:
        if tool == "test_link":
            first, second = self._column(a.get("first")), self._column(a.get("second"))
            others = a.get("allowing_for") or []
            if not isinstance(others, list):
                raise ToolError("allowing_for must be a list of columns.")
            held = tuple(sorted({self._column(c) for c in others}))
            if first == second or {first, second} & set(held):
                raise ToolError("Every column in a link must be different.")
            return Idea("link", first, second, _whole(a.get("months_later"), 0, _LONGEST_DELAY), held)
        if tool == "test_season":
            return Idea("season", self._column(a.get("column")), peak=_whole(a.get("highest_month"), 1, 12))
        if tool == "test_trend":
            return Idea("trend", self._column(a.get("column")))
        raise ToolError(f"No tool named {tool!r}.")

    def _column(self, name: Any) -> str:
        if not isinstance(name, str) or name not in self._table.columns:
            raise ToolError(f"There is no column named {name!r}.")
        return name

    def _chosen(self, arguments: dict[str, Any]) -> dict[str, str | None]:
        raw = arguments.get("best")
        if not isinstance(raw, list) or len(raw) > MOST_INSIGHTS:
            raise ToolError(f"Give a list of up to {MOST_INSIGHTS} ideas.")
        chosen: dict[str, str | None] = {}
        for item in raw:
            idea = item.get("idea") if isinstance(item, dict) else None
            if idea not in self._tried or self._tried[idea][1].outcome != "yes":
                raise ToolError(f"{idea!r} is not an idea that passed.")
            chosen[idea] = _checked(item.get("meaning"), self._seen)
        return chosen

    # --- the later months -------------------------------------------------------

    def _final_test(self, best: dict[str, str | None]) -> Report:
        later = self._table.held_back
        found: dict[str, Insight] = {}
        checked: list[tuple[float, str, Idea, Test, Test]] = []
        for name, meaning in best.items():
            idea, before = self._tried[name]
            headline = self._headline(idea, before)
            blocked = self._cannot_check(idea)
            after = None
            if blocked is None:
                try:
                    after = idea.test(later)
                except IdeaError as exc:
                    blocked = str(exc)
            if after is not None and after.outcome != "cannot_tell":
                checked.append((after.p, name, idea, before, after))
            else:
                found[name] = Insight(
                    idea=name, status="could_not_check", headline=headline, meaning=meaning,
                    detail=blocked or f"The later months can’t show it: {self._reason(after)}.",
                )
        # Holm: the more ideas put forward, the stronger the best must be. The first failure ends it.
        standing = True
        for rank, (p, name, idea, before, after) in enumerate(sorted(checked, key=lambda c: c[:2])):
            standing = standing and p * (len(checked) - rank) < _ALLOWED
            held = standing and (before.size > 0) == (after.size > 0)
            found[name] = Insight(
                idea=name, status="held_up" if held else "did_not_hold", headline=self._headline(idea, before),
                detail=f"Earlier months: {self._size(idea, before)} Later months: {self._size(idea, after)}",
                meaning=best[name],
            )
        order = ["held_up", "could_not_check", "did_not_hold"]
        return Report(
            insights=sorted(found.values(), key=lambda i: order.index(i.status)), ideas_tried=len(self._tried),
            explored=_span(self._table.explored), held_back=_span(later),
        )

    def _cannot_check(self, idea: Idea) -> str | None:
        """A cause that hardly moved in the later months cannot have shown its effect there."""
        if idea.kind != "link":
            return None
        before, after = (swing(f, idea.column) for f in (self._table.explored, self._table.held_back))
        if after >= before / 2:
            return None
        return f"{_start(self._label(idea.column))} changed much less in the later months, so they can’t show it."

    # --- wording ------------------------------------------------------------------

    def _label(self, column: str) -> str:
        return self._table.columns[column].label

    def _reason(self, test: Test | None) -> str:
        note = (test.note if test else None) or "there is too little to go on"
        for name, column in self._table.columns.items():
            note = note.replace(name, column.label)
        return note

    def _headline(self, idea: Idea, test: Test) -> str:
        label = self._label(idea.column)
        if idea.kind == "trend":
            return f"{_start(label)} is {'rising' if test.size > 0 else 'falling'}."
        if idea.kind == "season":
            return f"{_start(label)} is highest around {calendar.month_name[idea.peak]}."
        when = {0: "in the same month", 1: "1 month later"}.get(idea.delay, f"{idea.delay} months later")
        others = " and ".join(self._label(c) for c in idea.allowing_for)
        return (
            f"When {label} is high, {self._label(idea.second)} tends to be "
            f"{'higher' if test.size > 0 else 'lower'} {when}{f', even allowing for {others}' if others else ''}."
        )

    def _size(self, idea: Idea, test: Test) -> str:
        unit = self._table.columns[idea.second or idea.column].unit
        amount = f"{abs(test.size):.2g} {unit}".strip()
        if idea.kind == "trend":
            return f"{'Up' if test.size > 0 else 'Down'} {amount} every ten years."
        if idea.kind == "season":
            return f"{amount} {'above' if test.size > 0 else 'below'} the rest of the year, higher {test.note}."
        return f"A typical swing goes with {amount} {'more' if test.size > 0 else 'less'}."

    def _event(self, kind: Literal["started", "step", "report", "failed"], **fields: Any) -> Event:
        self._seq += 1
        return Event(
            investigator=self._name, seq=self._seq, round=self._round, kind=kind,
            cost_usd=round(self._spent, 6), **fields,
        )


def _whole(value: Any, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise ToolError(f"Give a whole number from {low} to {high}.")
    return value


def _start(label: str) -> str:
    return label[0].upper() + label[1:]


def _span(frame: pd.DataFrame) -> str:
    return f"{str(frame.index[0])[:4]} to {str(frame.index[-1])[:4]}"
