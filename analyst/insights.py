"""
Looks through a table with no question asked.

Code tests every simple pattern on the earlier months. One agent then investigates each pattern that
survives, all at the same time: what else could be behind it, what its explanation predicts, and
whether it is worth knowing. Code runs the tests they call for, and checks what is left once on later
months the agents never saw. In ``studies/`` a model was poor at choosing what to test and skipped
what was optional, so code does the choosing and every question must be answered.
"""

from __future__ import annotations

import calendar
import itertools
import queue
import threading
from collections.abc import Generator, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import pandas as pd

from .events import Event, Insight, Report
from .investigator import Budget, Model, ModelTurn, ModelUnavailable, _assistant_message, _checked, _json, _parse
from .numbers import numbers_in
from .patterns import IdeaError, Test, link, order, season, swing, trend
from .workbench import ToolError

#: Raise it when the instructions or what the tools report change.
PROMPT_VERSION = 4
MOST_PATTERNS = 8
_HELD_BACK_SHARE = 1 / 3
_LONGEST_DELAY = 12
#: Chance of a false alarm allowed, first across each kind of test and then across the final claims.
_ALLOWED = 0.05
_TRIES = 3

_PROMPT = """\
You are investigating one pattern that code found in a table of monthly data. Code does all the \
calculation. You do what code cannot: use what you know about the world to judge what the pattern \
means. Answer each question by calling the tool you are given.

You see results for the earlier months only. The pattern is tested later on months you \
have not seen.

Write in one or two short, plain sentences for someone who is not a statistician. Name the real \
events or mechanisms you have in mind. Say when something is your guess. Do not state a number \
unless a tool gave it to you.
"""

#: Whether another column is behind a link. Code allows only for a common cause: allowing for a step
#: in between would hide a real effect, and allowing for a result can create a false one.
Suspicion = Literal["common_cause", "step_in_between", "result", "neither", "cannot_tell"]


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
    #: For a link, whether ``column`` clearly comes first. If not, the two only move together.
    ordered: bool = False

    def test(self, frame: pd.DataFrame) -> Test:
        if self.kind == "link":
            return link(frame, self.column, self.second, self.delay, self.allowing_for)
        return season(frame, self.column, self.peak) if self.kind == "season" else trend(frame, self.column)

    @property
    def about(self) -> tuple[Any, ...]:
        """The same for two versions of one pattern, whatever the delay or order."""
        return (self.kind, *sorted((self.column, self.second)))


@dataclass
class _Case:
    """One pattern and what its investigation has made of it."""

    name: str
    idea: Idea
    before: Test
    explained_by: tuple[str, ...] = ()
    interest: Literal["obvious", "worth_knowing"] | None = None
    explanation: str | None = None
    would_disprove: str | None = None
    #: A passing test the agent called for that the scan had not kept.
    extra: tuple[Idea, Test] | None = None
    tried: int = 0
    spent: float = 0.0


def scan(frame: pd.DataFrame) -> tuple[int, list[tuple[Idea, Test]]]:
    """
    Test every simple pattern. Returns how many tests that took, and the strongest of each that is
    left after correcting for all the tests of its kind.
    """
    columns = list(frame.columns)
    ideas = {
        "link": [
            Idea("link", a, b, delay) for a, b in itertools.permutations(columns, 2) for delay in range(_LONGEST_DELAY + 1)
        ],
        "season": [Idea("season", column, peak=month) for column in columns for month in range(1, 13)],
        "trend": [Idea("trend", column) for column in columns],
    }
    best: dict[tuple[Any, ...], tuple[Idea, Test]] = {}
    for kind in ideas.values():
        for idea in kind:
            try:
                test = idea.test(frame)
            except IdeaError:
                continue
            if test.outcome != "yes" or test.p * len(kind) >= _ALLOWED:
                continue
            kept = best.get(idea.about)
            if kept is None or abs(test.size) / _scale(frame, idea) > abs(kept[1].size) / _scale(frame, kept[0]):
                best[idea.about] = (idea, test)
    found = [(_with_order(frame, idea, test)) if idea.kind == "link" else (idea, test) for idea, test in best.values()]
    found.sort(key=lambda f: f[1].p)
    return sum(map(len, ideas.values())), found[:MOST_PATTERNS]


def _scale(frame: pd.DataFrame, idea: Idea) -> float:
    return swing(frame, idea.second or idea.column)


def _with_order(frame: pd.DataFrame, idea: Idea, test: Test) -> tuple[Idea, Test]:
    """Put the column that comes first in front, or compare the same month if neither clearly does."""
    came_first = order(frame, idea.column, idea.second)
    if came_first.p >= _ALLOWED:
        together = replace(idea, delay=0)
        return together, together.test(frame)
    if came_first.size > 0:
        return replace(idea, ordered=True), test
    delays = [Idea("link", idea.second, idea.column, d, ordered=True) for d in range(1, _LONGEST_DELAY + 1)]
    return max(((i, i.test(frame)) for i in delays), key=lambda f: abs(f[1].size))


def find_insights(table: Table, budget: Budget, model: Model) -> Iterator[Event]:
    """Yield each step as it finishes, from every agent. The last event is a ``report``."""
    yield from _Search(table, budget, model).run()


@dataclass
class _Search:
    table: Table
    budget: Budget
    model: Model
    _seq: int = 0
    _spent: dict[str, float] = field(default_factory=dict)

    def run(self) -> Iterator[Event]:
        words = _Words(self.table)
        yield self._numbered(Event(
            investigator="code", seq=0, round=0, kind="started", by="code", arguments={"prompt_version": PROMPT_VERSION},
        ))
        tests, found = scan(self.table.explored)
        cases = [_Case(f"p{n}", idea, test) for n, (idea, test) in enumerate(found, 1)]
        count = "nothing" if not cases else f"{len(cases)} pattern{'s' if len(cases) > 1 else ''}"
        yield self._numbered(Event(
            investigator="code", seq=0, round=1, kind="step", by="code", tool="scan",
            why="Test every simple pattern first, so nothing obvious is missed.",
            summary=f"{tests} tests on {_span(self.table.explored)} left {count}, after correcting for luck.",
            result={"tests": tests, "patterns": {c.name: words.headline(c.idea, c.before) for c in cases}},
        ))
        yield from self._investigate(cases)
        report = _final_test(self.table, cases, tests + sum(c.tried for c in cases))
        yield self._numbered(Event(investigator="code", seq=0, round=2, kind="report", by="code", report=report))

    def _investigate(self, cases: list[_Case]) -> Iterator[Event]:
        """One agent a pattern, side by side. Their events come out in the order they happen."""
        if not cases:
            return
        share = self.budget.max_cost_usd / len(cases)
        events: queue.Queue[Event | None | BaseException] = queue.Queue()
        stop = threading.Event()

        def work(case: _Case) -> None:
            try:
                for event in _Agent(self.table, case, share, self.model).run():
                    events.put(event)
                    if stop.is_set():
                        break
            except BaseException as exc:  # noqa: BLE001 - handed to the caller's thread below
                events.put(exc)
            finally:
                events.put(None)

        pool = ThreadPoolExecutor(max_workers=len(cases))
        try:
            for case in cases:
                pool.submit(work, case)
            running = len(cases)
            while running:
                item = events.get()
                if item is None:
                    running -= 1
                elif isinstance(item, BaseException):
                    raise item
                else:
                    yield self._numbered(item)
        finally:
            # Also reached when the visitor leaves: each agent stops after the call it is making.
            stop.set()
            pool.shutdown(wait=True)

    def _numbered(self, event: Event) -> Event:
        """Agents count only their own spending, so the stream's running total is added up here."""
        self._seq += 1
        self._spent[event.investigator] = max(event.cost_usd, self._spent.get(event.investigator, 0.0))
        return event.model_copy(update={"seq": self._seq, "cost_usd": round(sum(self._spent.values()), 6)})


class _Agent:
    """Investigates one pattern. Fills in its case, and yields each step."""

    def __init__(self, table: Table, case: _Case, limit: float, model: Model) -> None:
        self._table, self._case, self._limit, self._model = table, case, limit, model
        self._words = _Words(table)
        self._round = 0
        about = {
            "months": _span(table.explored),
            "columns": {name: {"about": c.about, "unit": c.unit} for name, c in table.columns.items()},
            "pattern": self._words.headline(case.idea, case.before),
            "size": self._words.size(case.idea, case.before),
            "columns_in_it": [c for c in (case.idea.column, case.idea.second) if c],
        }
        self._seen = numbers_in(about)
        self._messages: list[dict[str, Any]] = [
            {"role": "system", "content": _PROMPT}, {"role": "user", "content": _json(about)},
        ]

    def run(self) -> Iterator[Event]:
        try:
            if self._case.idea.kind == "link":
                yield from self._suspects()
            if self._case.explained_by:
                yield from self._required(_conclude_tool(), self._conclude)
                return
            yield from self._required(_prediction_tools(list(self._table.columns)), self._predict)
            yield from self._required(_conclude_tool(), self._conclude)
        except ModelUnavailable:
            # The pattern itself does not depend on the model, so it is still reported.
            yield self._step("conclude", ok=False, summary="The model could not be reached, so this has no explanation.")

    def _suspects(self) -> Iterator[Event]:
        idea = self._case.idea
        pair = [c for c in (idea.column, idea.second) if c]
        others = [c for c in self._table.columns if c not in pair]
        if not others:
            return
        judged: dict[str, Suspicion] = {}

        def judge(tool: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            if set(arguments) != set(others):
                raise ToolError(f"Answer for exactly these columns: {', '.join(others)}.")
            reasons = {}
            for column, answer in arguments.items():
                said = []
                for member in pair:
                    choices = _directions(column, member)
                    choice = answer.get(member) if isinstance(answer, dict) else None
                    if choice not in choices:
                        raise ToolError(f"For {column} and {member}, answer with one of: {'; '.join(choices)}.")
                    said.append(choices.index(choice))
                judged[column] = _suspicion(said)
                reasons[column] = _checked(answer.get("reason"), self._seen)
            blamed = [self._words.label(c) for c, v in judged.items() if v == "common_cause"]
            return (
                f"Suspects {' and '.join(blamed)}." if blamed else "Suspects nothing else in the table.",
                {
                    "verdicts": {self._words.label(c): v for c, v in judged.items()},
                    "reasons": {self._words.label(c): r for c, r in reasons.items() if r},
                },
            )

        yield from self._required(_suspects_tool(others, pair), judge)
        causes = tuple(sorted(c for c, v in judged.items() if v == "common_cause"))
        if not causes:
            return
        allowed = replace(idea, allowing_for=causes)
        self._case.tried += 1
        try:
            test = allowed.test(self._table.explored)
        except IdeaError as exc:
            yield self._step("allow_for", by="code", ok=False, summary=str(exc))
            return
        if test.outcome == "yes" and (test.size > 0) == (self._case.before.size > 0):
            self._case.idea, self._case.before = allowed, test
            summary = f"Still there. {self._words.size(allowed, test)}"
        else:
            self._case.explained_by = causes
            summary = "It goes away."
        self._tell({"after_allowing_for": list(causes), "result": summary})
        yield self._step(
            "allow_for", by="code", why=f"Allow for {self._words.names(causes)}, and see if the pattern is still there.",
            summary=summary, result={"outcome": test.outcome},
        )

    def _predict(self, tool: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if tool == "no_test":
            return "Nothing in this table can test that.", {}
        idea = _idea(self._table, tool, arguments)
        if idea.about == self._case.idea.about:
            raise ToolError(
                "That is the pattern itself, so passing says nothing new. Test something else that must be true if your "
                "explanation is right, or call no_test."
            )
        test = idea.test(self._table.explored)
        self._case.tried += 1
        if test.outcome == "yes" and idea.kind == "link":
            # The agent's delay is a claim about order, so it has to pass the same check.
            idea = replace(idea, ordered=idea.delay > 0 and order(self._table.explored, idea.column, idea.second).outcome == "yes")
        if test.outcome == "yes":
            self._case.extra = (idea, test)
        words = {
            "yes": f"{self._words.headline(idea, test)} {self._words.size(idea, test)}",
            "no": "No clear sign of that.",
            "cannot_tell": f"This data can’t show that: {self._words.reason(test)}.",
        }
        return words[test.outcome], {"outcome": test.outcome}

    def _conclude(self, tool: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        interest = arguments.get("interest")
        if interest not in ("obvious", "worth_knowing"):
            raise ToolError("interest must be obvious or worth_knowing.")
        self._case.interest = interest
        self._case.explanation = _checked(arguments.get("explanation"), self._seen)
        self._case.would_disprove = _checked(arguments.get("would_disprove"), self._seen)
        return "Obvious." if interest == "obvious" else "Worth knowing.", {}

    # --- plumbing -----------------------------------------------------------------

    def _required(self, tools: list[dict[str, Any]], use: Any) -> Generator[Event, None, None]:
        """Ask until one answer is usable. Any further calls in the same turn are refused."""
        names = {t["function"]["name"] for t in tools}
        for _ in range(_TRIES):
            if self._case.spent >= self._limit:
                return
            turn: ModelTurn = self._model(self._messages, tools)
            self._case.spent += turn.cost_usd
            self._round += 1
            self._messages.append(_assistant_message(turn))
            if not turn.tool_calls:
                self._messages.append({"role": "user", "content": "Answer by calling the tool."})
            done = False
            for call in turn.tool_calls:
                why, arguments, summary, result, error = None, {}, None, {}, None
                try:
                    if done or call.name not in names:
                        raise ToolError("Give one answer, with the tool you were given.")
                    arguments = _parse(call.arguments)
                    why = _checked(arguments.pop("why", None), self._seen)
                    summary, result = use(call.name, arguments)
                    done = True
                except (ToolError, IdeaError) as exc:
                    error = str(exc)
                reply = {"error": error} if error else {"result": summary}
                self._seen |= numbers_in(reply)
                self._messages.append({"role": "tool", "tool_call_id": call.id, "content": _json(reply)})
                yield self._step(
                    call.name, why=why, arguments={} if error else arguments, ok=error is None,
                    summary=error or summary, result=result,
                )
            if done:
                return

    def _tell(self, content: dict[str, Any]) -> None:
        self._seen |= numbers_in(content)
        self._messages.append({"role": "user", "content": _json(content)})

    def _step(self, tool: str, **fields: Any) -> Event:
        return Event(
            investigator=self._case.name, seq=0, round=self._round, kind="step", tool=tool,
            cost_usd=round(self._case.spent, 6), **fields,
        )


# --- the later months ---------------------------------------------------------------


def _final_test(table: Table, cases: list[_Case], tried: int) -> Report:
    words, later = _Words(table), table.held_back
    done: list[Insight] = []
    checked: list[tuple[_Case, Test]] = []

    def insight(case: _Case, status: Any, detail: str) -> Insight:
        return Insight(
            investigator=case.name, status=status, headline=words.headline(case.idea, case.before), detail=detail,
            interest=case.interest, explanation=case.explanation, would_disprove=case.would_disprove,
        )

    # What an agent turned up on the way is a claim like any other, unless the scan already had it.
    claimed = {case.idea.about for case in cases}
    extras = []
    for case in cases:
        if case.extra and case.extra[0].about not in claimed:
            claimed.add(case.extra[0].about)
            extras.append(_Case(case.name, *case.extra))
    for case in [*cases, *extras]:
        if case.explained_by:
            done.append(insight(case, "explained_away", f"It goes away once {words.names(case.explained_by)} "
                                f"{'is' if len(case.explained_by) == 1 else 'are'} allowed for."))
            continue
        blocked = _cannot_check(table, case.idea)
        if blocked is None:
            try:
                after = case.idea.test(later)
                if after.outcome != "cannot_tell":
                    checked.append((case, after))
                    continue
                blocked = f"The later months can’t show it: {words.reason(after)}."
            except IdeaError as exc:
                blocked = str(exc)
        done.append(insight(case, "could_not_check", blocked))

    # Holm: the more claims there are, the stronger the best must be. The first failure ends it.
    standing = True
    for rank, (case, after) in enumerate(sorted(checked, key=lambda c: c[1].p)):
        standing = standing and after.p * (len(checked) - rank) < _ALLOWED
        held = standing and (case.before.size > 0) == (after.size > 0)
        if held and case.idea.ordered and order(later, case.idea.column, case.idea.second).size <= 0:
            # Which comes first did not repeat, so it is no longer claimed.
            case.idea = replace(case.idea, ordered=False)
        done.append(insight(
            case, "held_up" if held else "did_not_hold",
            f"{_span(table.explored)}: {words.size(case.idea, case.before)} "
            f"{_span(later)}: {words.size(case.idea, after)}",
        ))
    places = ["held_up", "could_not_check", "did_not_hold", "explained_away"]
    done.sort(key=lambda i: (places.index(i.status), i.interest == "obvious"))
    return Report(insights=done, ideas_tried=tried, explored=_span(table.explored), held_back=_span(later))


def _cannot_check(table: Table, idea: Idea) -> str | None:
    """A column that hardly moved in the later months cannot have shown its effect there."""
    if idea.kind != "link":
        return None
    if swing(table.held_back, idea.column) >= swing(table.explored, idea.column) / 2:
        return None
    label = _Words(table).label(idea.column)
    return f"{_start(label)} changed much less in the later months, so they can’t show it."


# --- wording --------------------------------------------------------------------------


class _Words:
    def __init__(self, table: Table) -> None:
        self._columns = table.columns

    def label(self, column: str) -> str:
        return self._columns[column].label

    def names(self, columns: tuple[str, ...]) -> str:
        return " and ".join(self.label(c) for c in columns)

    def reason(self, test: Test) -> str:
        note = test.note or "there is too little to go on"
        for name, column in self._columns.items():
            note = note.replace(name, column.label)
        return note

    def headline(self, idea: Idea, test: Test) -> str:
        label = self.label(idea.column)
        if idea.kind == "trend":
            return f"{_start(label)} is {'rising' if test.size > 0 else 'falling'}."
        if idea.kind == "season":
            return f"{_start(label)} is highest around {calendar.month_name[idea.peak]}."
        others = f", even allowing for {self.names(idea.allowing_for)}" if idea.allowing_for else ""
        higher = "higher" if test.size > 0 else "lower"
        if idea.ordered:
            months = "1 month" if idea.delay == 1 else f"{idea.delay} months"
            when = f"{months} later" if idea.delay else "soon after"
            return f"When {label} is high, {self.label(idea.second)} tends to be {higher} {when}{others}."
        too = " too" if test.size > 0 else ""
        return f"When {label} is high, {self.label(idea.second)} tends to be {higher}{too}{others}."

    def size(self, idea: Idea, test: Test) -> str:
        amount = f"{abs(test.size):.2g} {self._columns[idea.second or idea.column].unit}".strip()
        if idea.kind == "trend":
            return f"{'up' if test.size > 0 else 'down'} {amount} every ten years."
        if idea.kind == "season":
            return f"{amount} {'above' if test.size > 0 else 'below'} the rest of the year, higher {test.note}."
        return f"a typical swing goes with {amount} {'more' if test.size > 0 else 'less'}."


def _start(label: str) -> str:
    return label[0].upper() + label[1:]


def _span(frame: pd.DataFrame) -> str:
    return f"{str(frame.index[0])[:4]} to {str(frame.index[-1])[:4]}"


# --- what the agents are asked ----------------------------------------------------------


def _tool(name: str, description: str, properties: dict[str, Any], optional: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "additionalProperties": False,
        "required": [p for p in properties if p not in optional],
    }}}


def _text(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


def _directions(column: str, member: str) -> tuple[str, str, str, str]:
    return f"{column} causes {member}", f"{member} causes {column}", "neither", "cannot_tell"


def _suspicion(said: list[int]) -> Suspicion:
    """
    What a column is to the pair, from its direction with each of them, as places in ``_directions``.

    Asked for this in one word, the agent often said "common cause" of a column when it meant that the
    pattern had one.
    """
    causes, caused, _, unsure = range(4)
    if set(said) == {causes}:
        return "common_cause"
    if set(said) == {causes, caused}:
        return "step_in_between"
    if unsure in said:
        return "cannot_tell"
    return "result" if caused in said else "neither"


def _suspects_tool(others: list[str], pair: list[str]) -> list[dict[str, Any]]:
    return [_tool(
        "suspects",
        "Is another column really behind this pattern? For each one, say which way cause runs between it and each "
        "column in the pattern, directly or through something else. If the two only share a cause, that is neither. "
        "Do not guess.",
        {column: {
            "type": "object", "additionalProperties": False, "required": ["reason", *pair],
            "properties": {"reason": _text("Why, from what you know.")} | {
                member: {"type": "string", "enum": list(_directions(column, member))} for member in pair
            },
        } for column in others},
    )]


def _prediction_tools(columns: list[str]) -> list[dict[str, Any]]:
    column = {"type": "string", "enum": columns}
    why = _text("What you think explains the pattern, and what else must then be true in this table, besides the pattern itself.")
    return [
        _tool(
            "test_link",
            "If your explanation is right, what else should this table show? Test that the second column moves with what "
            "the first did some months earlier. The time of year and any smooth trend are taken out of both.",
            {
                "why": why, "first": column, "second": column,
                "months_later": {"type": "integer", "minimum": 0, "maximum": _LONGEST_DELAY},
                "allowing_for": {"type": "array", "items": column, "description": "Columns that would hide it otherwise."},
            },
            ("allowing_for",),
        ),
        _tool(
            "test_season", "If your explanation is right, should a column be highest around a certain month?",
            {"why": why, "column": column, "highest_month": {"type": "integer", "minimum": 1, "maximum": 12}},
        ),
        _tool("test_trend", "If your explanation is right, should a column rise or fall?", {"why": why, "column": column}),
        _tool("no_test", "Nothing in this table could test your explanation.", {"why": why}),
    ]


def _conclude_tool() -> list[dict[str, Any]]:
    return [_tool(
        "conclude", "Say what you make of the pattern now.",
        {
            "explanation": _text("What probably explains it. If a test went against you, say so."),
            "would_disprove": _text("What we would see, in any data, if that explanation were wrong."),
            "interest": {
                "type": "string", "enum": ["obvious", "worth_knowing"],
                "description": "obvious if most people would already expect it.",
            },
        },
    )]


def _idea(table: Table, tool: str, a: dict[str, Any]) -> Idea:
    def column(name: Any) -> str:
        if not isinstance(name, str) or name not in table.columns:
            raise ToolError(f"There is no column named {name!r}.")
        return name

    if tool == "test_trend":
        return Idea("trend", column(a.get("column")))
    if tool == "test_season":
        return Idea("season", column(a.get("column")), peak=_whole(a.get("highest_month"), 1, 12))
    first, second = column(a.get("first")), column(a.get("second"))
    others = a.get("allowing_for") or []
    if not isinstance(others, list):
        raise ToolError("allowing_for must be a list of columns.")
    held = tuple(sorted({column(c) for c in others}))
    if first == second or {first, second} & set(held):
        raise ToolError("Every column in a link must be different.")
    return Idea("link", first, second, _whole(a.get("months_later"), 0, _LONGEST_DELAY), held)


def _whole(value: Any, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise ToolError(f"Give a whole number from {low} to {high}.")
    return value
