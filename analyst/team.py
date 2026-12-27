"""
Several agents on one column: a lead hands out different jobs, and investigators do them side by side.

Investigators share nothing. Each has its own conversation, copy of the table, and share of the money and
of the chance of being fooled, all fixed before anyone starts, so who finishes first changes nothing. Each
sends what it has proven as soon as it is proven. Code then tests the findings again together, since two
agents may have found the same thing. One that crashes, stalls or talks nonsense costs only its own work,
and the answer says what is missing.
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from .conversation import text, tool
from .events import Event
from .explain import MOST_EXPERIMENTS
from .explore import _SHARE, _TIMES, _Explorer, with_column
from .insights import Table
from .investigator import Budget, Model, ModelUnavailable
from .patterns import IdeaError
from .regression import Change
from .workbench import ToolError

MOST_INVESTIGATORS, MOST_ROUNDS = 3, 2
#: How long one round of investigators may take before the lead goes on without the late ones.
ROUND_SECONDS = 120.0
#: The share of the money kept back for the lead's own answers.
_LEAD_KEEPS = 0.2
#: An investigator stops looking while it can still pay for one more turn and its report. Each costs a little
#: more than the one before, because the conversation grows.
_TURNS_KEPT = 2.5

_LEAD_PROMPT = """\
You lead a small team investigating one column of a table with one row for every {every}: what goes with it, and why \
it is sometimes far from what you would expect. Code has fitted a regression on the other columns, tried every simple \
change to it, and does all the calculation. Your investigators can look closely at any {period}, make new columns out \
of what they know about the world, and test them. {records}Answer each question by calling the tool you are given.

Give each investigator a different job, so they do not repeat each other, and none that code has already done: how one \
column, or two together, change the answer, or how a column's effect changes by {hour_or_season}. A good job is a question about people or \
habits in the real world that new columns could answer. It is about something that happens again and again, not about \
one {period}. You see an earlier \
period only. What is left is tested on a later one.

Write in one or two short, plain sentences for someone who is not a statistician. Say when something is your guess. A \
regression shows what goes together, not what causes what. Do not state a number in words unless a tool gave it to you.
"""

_PROMPT = """\
You are one of several investigators of one column of a table with one row for every {every}. Your lead has given you \
one question. The others have different ones, so stay with yours. Code has fitted a regression, already tried \
every simple change to it, and does all the calculation. You decide what to do next, one tool call at a time.

You can ask for the worst misses among rows of any kind, look closely at a {period}, make a new column out of what you \
know about the world, or test a change. Do not fit a column to one bad {period}. Think of what people would \
do again and again, and make a column for that.

Code keeps a change only if it predicts {stretches} left out of the fit clearly better. You have {tries} tries, and each \
one makes the bar higher for the next, so start with your best idea. Looking is free. {records}You see an earlier period only.

Write in one or two short, plain sentences for someone who is not a statistician. Say when something is your guess. A \
regression shows what goes together, not what causes what. Do not state a number in words unless a tool gave it to you.
"""


def explore_as_team(table: Table, target: str, budget: Budget, model: Model, seconds: float = ROUND_SECONDS) -> Iterator[Event]:
    """Yield every agent's steps as they finish. The last event is an ``explanation``."""
    if target not in table.columns:
        raise IdeaError(f"There is no column called {target}.")
    for seq, event in enumerate(_Lead(table, target, budget.max_cost_usd, model, seconds).run(), 1):
        yield event.model_copy(update={"seq": seq})


@dataclass(frozen=True)
class Job:
    question: str
    about: tuple[str, ...]


@dataclass(frozen=True)
class Found:
    """One thing an investigator has proven: a column it made, or a change that may use such columns."""

    p: float
    why: str
    column: str = ""
    values: np.ndarray | None = None
    definition: str = ""
    change: Change | None = None


@dataclass(frozen=True)
class Finished:
    """The last message from an investigator. ``problem`` is set if it did not end as it should."""

    problem: str = ""
    #: The kind of error, for whoever has to fix it.
    error: str = ""


Message = Event | Found | Finished


class _Investigator(_Explorer):
    most_tries, most_turns = 6, 12
    share = _SHARE / (MOST_INVESTIGATORS * MOST_ROUNDS)
    shows_worst = False  # In practice runs it drew every agent to the same day.

    def __init__(self, lead: _Lead, name: str, job: Job, others: list[str], money: float, stop: threading.Event) -> None:
        super().__init__(lead._table, lead._target, money, lead._model, "team", _PROMPT)
        self._name, self._stop = name, stop
        # Its own copy, which no other thread can see.
        self._regression = lead._regression.on(lead._table.frame)
        self._spec, self._left_out, self._made = lead._spec, list(lead._left_out), dict(lead._made)
        self.report: dict[str, str] = {}
        self._looked, self._spent_before = False, 0.0
        self.tell({"your_question": job.question, "it_is_about": job.about, "others_are_asking": others})

    def work(self) -> Iterator[Event | Found]:
        yield self._look()
        for event in self._loop():
            yield event
            if event.tool != "look" and event.result.get("kept"):
                yield self._found(event)
        if not self._stop.is_set():
            yield from self.require([_report_tool()], self._report)

    def _must_stop(self) -> bool:
        last_turn, self._spent_before = self.spent - self._spent_before, self.spent
        return self._stop.is_set() or self.spent + _TURNS_KEPT * last_turn > self._limit

    def _may_stop(self) -> bool:
        """One look is enough: "there is nothing here" can be the right answer to its question."""
        return self._looked or self._experiments > 0

    def _found(self, event: Event) -> Found:
        p, why = float(event.result["p"]), event.why or ""
        if event.tool != "make_column":
            return Found(p, why, change=self._spec.changes[-1])
        name = self._spec.columns[-1]
        return Found(p, why, name, self._table.frame[name].to_numpy(float), self._made[name])

    def _may_search(self) -> bool:
        return False  # Code has already done it, once for everyone.

    def _tools(self) -> list[dict[str, Any]]:
        period = "day" if self._table.every == "hour" else "year"
        return [tool("worst_misses", f"The {period}s the regression gets most wrong, counting only rows where all the "
                     f"conditions hold.", {"why": text("What you want to find out."), "conditions": self._conditions_schema()}),
                *super()._tools()]

    def _act(self, name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if name != "worst_misses":
            try:
                answer = super()._act(name, arguments)
            except IdeaError:
                self._looked = True  # Hearing that the regression already has it can also be the answer.
                raise
            self._looked = self._looked or name in ("look_at", "look_up")
            return answer
        conditions = self._conditions(arguments.get("conditions"))
        if len({c.on for c in conditions}) < len(conditions):
            raise ToolError("All conditions must hold at once, so give each thing one range. Ask about one range at a time.")
        rows = np.min([self._rows_where(c) for c in conditions], axis=0) == 1
        lines = [f"{p.when}: {p.miss}" for p in self._odd_periods(5, rows)]
        if not lines:
            raise ToolError("There are too few rows like that. Use wider limits.")
        self._usable = self._looked = True
        where = " and ".join(self._in_words(c) for c in conditions)
        self._to_show = {"worst_misses": lines}
        return f"{where[0].upper()}{where[1:]}, the worst is {lines[0]}.", {"rows": lines}

    def _report(self, _: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        self.report = {k: words for k in ("answer", "unexplained") if (words := self.checked(arguments.get(k)))}
        return "Reported back.", dict(self.report)


class _Lead(_Explorer):
    prompt_version = 4
    shows_worst = False  # It made the lead ask about single days.

    def __init__(self, table: Table, target: str, limit: float, model: Model, seconds: float) -> None:
        super().__init__(table, target, limit, model, "team", _LEAD_PROMPT)
        self._name, self._seconds = "lead", seconds
        self._jobs: list[Job] = []
        self._asked: list[Job] = []
        self._count = 0

    def _about_records(self, table: Table) -> str:
        if table.records is None:
            return "They have only this table: they cannot look up news or records. "
        return f"They can look up what {table.records.source} recorded on one day. They cannot look up news. "

    def _investigate(self, reached: bool) -> Iterator[Event]:
        if self._spec.columns:
            yield from self._search(_SHARE / MOST_EXPERIMENTS)
        if not reached:
            return
        self.tell({"what_columns_look_like": self._ranges()})
        yield self._look()
        for number in range(MOST_ROUNDS):
            self._jobs = []
            tools = [self._assign_tool()] + ([_enough_tool()] if number else [])
            yield from self.require(tools, self._assign)
            if not self._jobs and number == 0:
                self._jobs = self._usual_jobs()
                yield self.step("assign", by="code", summary="The lead gave no usable jobs, so code gave its usual ones.",
                                result={"jobs": [j.question for j in self._jobs]})
            if not self._jobs or (money := self._money_each(number)) <= 0:
                break
            before = self._spec
            yield from self._run_team(money)
            if self._spec != before:
                yield self._look()
        yield from self._ask_what_happened()

    # --- handing out jobs -----------------------------------------------------------------

    def _assign(self, name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if name == "enough":
            return "Has what it needs.", {}
        given, allowed = arguments.get("jobs"), {*_TIMES[self._table.every], *self._usable_columns()}
        if not isinstance(given, list) or not 1 <= len(given) <= MOST_INVESTIGATORS:
            raise ToolError(f"Give one to {MOST_INVESTIGATORS} jobs.")
        jobs: list[Job] = []
        for item in given:
            question = self.checked(item.get("question")) if isinstance(item, dict) else None
            about = item.get("about") if isinstance(item, dict) else None
            if not question:
                raise ToolError("Each job needs a question, with no number that a tool did not give you.")
            if not isinstance(about, list) or not about or not set(about) <= allowed:
                raise ToolError(f"about must list some of {', '.join(sorted(allowed))}.")
            job = Job(question, tuple(sorted(set(about))))
            if self._settled(job):
                raise ToolError(f"Code has already tested how the effect of each column changes by hour, so {question!r} is "
                                "settled. Ask about something it could not try: weekdays, months, or several things at once.")
            if any(job.about == other.about or job.question == other.question for other in jobs):
                raise ToolError("Two of those jobs are about the same things. Make them different.")
            if any(job.question == other.question for other in self._asked):
                raise ToolError("That question has been asked. Ask a new one, or say you have enough.")
            jobs.append(job)
        self._jobs = jobs
        return f"Gave out {len(jobs)} {'job' if len(jobs) == 1 else 'jobs'}.", {"jobs": [j.question for j in jobs]}

    def _settled(self, job: Job) -> bool:
        """Whether code's search has answered it: the hour, alone or with one column."""
        return "hour" in job.about and len(job.about) <= 2 and set(job.about) <= {"hour", *self._spec.columns}

    def _usual_jobs(self) -> list[Job]:
        times, columns = tuple(_TIMES[self._table.every]), tuple(self._usable_columns())
        target = self._label(self._target)
        return [
            Job(f"At which times do people change their habits, so that {target} is higher or lower?", times),
            Job(f"Which conditions together change {target} more than each does alone?", columns),
        ]

    def _money_each(self, rounds_done: int) -> float:
        left = self._limit * (1 - _LEAD_KEEPS) - self.spent
        return left / (MOST_ROUNDS - rounds_done) / len(self._jobs)

    # --- a round ----------------------------------------------------------------------------

    def _run_team(self, money: float) -> Iterator[Event]:
        """Run the investigators at once, pass on their steps as they come, then combine what they found."""
        inbox: queue.SimpleQueue[tuple[str, Message]] = queue.SimpleQueue()
        stop, team = threading.Event(), {}
        for job in self._jobs:
            self._count += 1
            name = f"a{self._count}"
            others = [other.question for other in self._jobs if other != job]
            team[name] = _Investigator(self, name, job, others, money, stop)
        self._asked += self._jobs
        questions = dict(zip(team, self._jobs, strict=True))
        found: dict[str, list[Found]] = {name: [] for name in team}
        spent, problems = dict.fromkeys(team, 0.0), dict.fromkeys(team, "")
        errors = dict.fromkeys(team, "")
        waiting, deadline = set(team), time.monotonic() + self._seconds
        for name, investigator in team.items():
            # A daemon, because a thread that hangs cannot be ended, only left behind.
            threading.Thread(target=_work, args=(name, investigator, inbox), name=name, daemon=True).start()
        try:
            while waiting and (left := deadline - time.monotonic()) > 0:
                try:
                    name, message = inbox.get(timeout=left)
                except queue.Empty:
                    break
                if isinstance(message, Found):
                    found[name].append(message)
                elif isinstance(message, Event):
                    self.spent += message.cost_usd - spent[name]
                    spent[name] = message.cost_usd
                    self._experiments += message.ok and message.by == "agent" and "kept" in message.result
                    yield message.model_copy(update={
                        "cost_usd": round(self.spent, 6), "arguments": {**message.arguments, "job": questions[name].question},
                    })
                else:
                    waiting.discard(name)
                    problems[name], errors[name] = message.problem, message.error
        finally:
            stop.set()  # Also when the visitor leaves, which closes this generator.
        for name in sorted(waiting):
            problems[name] = "ran out of time"
            # What a stalled one has spent is not known, so count all it was given.
            self.spent += max(0.0, money - spent[name])
        for name, problem in problems.items():
            if problem:
                self._gaps.append(f"One investigator {problem}. It was asked: {questions[name].question}")
                yield self.step("report", ok=False, summary=f"This investigator {problem}. The others carried on.",
                                result={"gone": True, **({"error": errors[name]} if errors[name] else {})}).model_copy(
                    update={"investigator": name, "arguments": {"job": questions[name].question}})
        yield self._combine(found)
        self.tell({"reports": [
            {"question": questions[name].question, "problem": problems[name],
             **({} if name in waiting else investigator.report)}
            for name, investigator in team.items()
        ]})

    # --- putting it together ----------------------------------------------------------------

    def _combine(self, found: dict[str, list[Found]]) -> Event:
        """Test everything again on one regression, strongest first, but each agent's own in the order it found them."""
        names: dict[tuple[str, str], str] = {}
        kept: list[str] = []
        dropped: list[str] = []
        ahead = {name: list(things) for name, things in found.items() if things}
        while ahead:
            agent = min(ahead, key=lambda name: (ahead[name][0].p, name))
            thing = ahead[agent].pop(0)
            if not ahead[agent]:
                del ahead[agent]
            what, stays = self._take_column(agent, thing, names) if thing.change is None else self._take_change(agent, thing, names)
            (kept if stays else dropped).append(what)
        total = len(kept) + len(dropped)
        self._explain_what_is_kept()
        summary = (
            "The investigators found nothing that clearly helps." if not total
            else f"Tested what the investigators found again, together. {len(kept)} of {total} still {'helps' if len(kept) == 1 else 'help'}."
        )
        self.tell({"combined": summary, "kept": kept, "dropped": dropped})
        return self.step("combine", by="code", summary=summary, result={"changes": kept, "dropped": dropped})

    def _take_column(self, agent: str, thing: Found, names: dict[tuple[str, str], str]) -> tuple[str, bool]:
        assert thing.values is not None
        for other in self._spec.columns:
            if np.array_equal(thing.values, self._table.frame[other].to_numpy(float), equal_nan=True):
                names[agent, thing.column] = other
                return f"{self._label(other)}, found twice", False
        name = thing.column
        while name in self._table.columns:  # Someone else's column, with the same name and another meaning.
            name = f"{name}_too"
        table = with_column(self._table, name, thing.values, thing.definition)
        regression = self._regression.on(table.frame)
        changed = replace(self._spec, columns=(*self._spec.columns, name))
        what = f"a new column, {table.columns[name].label}: {thing.definition}"
        if not regression.compare(self._spec, changed).better:
            return what, False
        self._table, self._regression, self._spec = table, regression, changed
        self._made[name], names[agent, thing.column] = thing.definition, name
        self._reasons[what] = thing.why
        return what, True

    def _take_change(self, agent: str, thing: Found, names: dict[tuple[str, str], str]) -> tuple[str, bool]:
        assert thing.change is not None
        change = replace(thing.change, column=names.get((agent, thing.change.column), thing.change.column),
                         by=names.get((agent, thing.change.by), thing.change.by))
        missing = [c for c in (change.column, change.by) if c and c not in self._spec.columns and c not in ("hour_of_day", "time_of_year")]
        if missing:
            return f"a change to “{missing[0].replace('_', ' ')}”, which was itself dropped", False
        what = self._describe(change)
        if self._regression.standard(change) in map(self._regression.standard, self._spec.changes):
            return f"{what}, found twice", False
        try:
            changed = self._spec.plus(change)
        except IdeaError:
            return what, False
        if not self._regression.compare(self._spec, changed).better or not self._regression.needed(self._spec, change):
            return what, False
        self._spec = changed
        self._reasons[what] = thing.why
        return what, True

    def _assign_tool(self) -> dict[str, Any]:
        return tool("assign", f"Give up to {MOST_INVESTIGATORS} investigators a job each. They work at the same time and cannot "
                    "see each other's work.", {
                        "why": text("Why these jobs, given what you have seen."),
                        "jobs": {"type": "array", "minItems": 1, "maxItems": MOST_INVESTIGATORS, "items": {
                            "type": "object", "additionalProperties": False, "required": ["question", "about"],
                            "properties": {
                                "question": text("One question about the real world, in a sentence."),
                                "about": {"type": "array", "minItems": 1, "items": {
                                    "type": "string", "enum": [*_TIMES[self._table.every], *self._usable_columns()]}},
                            }}}})


def _work(name: str, investigator: _Investigator, inbox: queue.SimpleQueue[tuple[str, Message]]) -> None:
    """One investigator's thread. Whatever happens, its last message says that it has finished."""
    problem, error = "could not finish", ""
    try:
        for message in investigator.work():
            inbox.put((name, message))
        problem = "" if investigator.report else "gave no usable report"
    except ModelUnavailable:
        problem = "could not reach the model"
    except Exception as exc:  # noqa: BLE001 - one agent's fault, of any kind, must not end the others' work.
        problem, error = "broke off", type(exc).__name__
    finally:
        inbox.put((name, Finished(problem, error)))


def _report_tool() -> dict[str, Any]:
    return tool("report", "Tell your lead what you found. If there is nothing there, say so.", {
        "answer": text("Your answer to the question, going by what code kept and did not keep."),
        "unexplained": text("What you still cannot explain, and what you would look at next."),
    })


def _enough_tool() -> dict[str, Any]:
    return tool("enough", "Ask nothing more, when no new question is likely to help.", {"why": text("Why this is enough.")})
