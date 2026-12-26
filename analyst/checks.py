"""
Everything code does to answer a what-if, given a judgement on each column that moves with the change.

No model is involved, so the same function answers when a person corrects a judgement on the page.
"""

from __future__ import annotations

from typing import Any

from .data import Dataset
from .events import Assumption, Finding, Verdict
from .workbench import Result, ToolError, Workbench

#: Weeks after which a change may act. The main model allows for all of them.
_DELAYS = [0, 1, 2]


class StandardChecks:
    def __init__(self, bench: Workbench, outcome: str, changes: dict[str, float]) -> None:
        changed = list(changes)
        bench.check_columns(outcome, changed)
        self.bench, self.outcome, self.changes = bench, outcome, changes
        self._others = bench.columns_to_allow_for(outcome, changed)
        #: The model the answer will come from, and whether its cause may run backwards.
        self.main = ""
        self.backwards = False

    def simple_model(self) -> Result:
        return self.bench.fit(self.outcome, list(self.changes))

    def main_model(self, leave_out: list[str] | None = None) -> Result:
        """Allow for everything, except columns the change itself causes."""
        changed = list(self.changes)
        others = [c for c in self._others if c not in (leave_out or [])]
        result = self.bench.fit(
            self.outcome, [*changed, *others], True, True, {c: _DELAYS for c in changed}
        )
        self.main = result.data["model"]
        return result

    def check_backwards(self) -> Result:
        checks = [self.bench.challenge(self.main, column, "reverse") for column in self.changes]
        self.backwards = any(c.data["clear_sign_of_reverse"] for c in checks)
        return next((c for c in checks if c.data["clear_sign_of_reverse"]), checks[0])

    def depends_on(self) -> Result:
        return self.bench.depends_on(self.main, self.changes)

    def linked(self) -> Result:
        return self.bench.linked(self._others, self.changes, _DELAYS)

    # --- the answer ---------------------------------------------------------

    def unseen(self) -> Result:
        return self.bench.test_unseen(self.main)

    def answer(self) -> Result:
        return self.bench.answer_from([self.main], self.changes)

    def declined_because(self) -> str | None:
        """Why there is no answer, once ``unseen`` has run or the effect looks backwards."""
        cause = " and ".join(self.changes).replace("_", " ")
        if self.backwards:
            outcome = self.outcome.replace("_", " ")
            return f"This data can’t answer that. It looks as if {outcome} drives {cause}, not the reverse."
        if not self.bench.useful:
            return "This data can’t answer that. The model did no better than guessing on unseen weeks."
        return None

    def finding(self, **extra: Any) -> Finding:
        because = self.declined_because()
        shared = {"outcome": self.outcome, "changes": self.changes, "models_tried": self.bench.models_tried, **extra}
        if because:
            return Finding(status="declined", headline=because, **shared)
        return Finding(
            status="answered", headline=self.bench.headline(), outcomes=self.bench.outcomes, models_kept=1, **shared
        )


def answer_with(data: Dataset, outcome: str, changes: dict[str, float], verdicts: dict[str, Verdict]) -> Finding:
    """The answer under these judgements, and how it would change if each one were the other way round."""
    linked = StandardChecks(Workbench(data), outcome, changes).linked().data["columns"]
    unknown = set(verdicts) - set(linked)
    if unknown:
        raise ToolError(f"Not a column that moves with the change: {', '.join(sorted(unknown))}.")
    full: dict[str, Verdict] = {column: verdicts.get(column, "cannot_tell") for column in linked}
    finding = _answer(data, outcome, changes, full)
    return finding.model_copy(update={"assumptions": assumptions(data, outcome, changes, full, {})})


def assumptions(
    data: Dataset, outcome: str, changes: dict[str, float], verdicts: dict[str, Verdict], reasons: dict[str, str]
) -> list[Assumption]:
    """What each judgement is, and the answer without it. The ones that move the answer most come first."""
    if not verdicts:
        return []
    listed = []
    now = _size(_answer(data, outcome, changes, verdicts))
    for column, verdict in verdicts.items():
        other: Verdict = "separate_cause" if verdict == "caused_by_change" else "caused_by_change"
        switched = _answer(data, outcome, changes, {**verdicts, column: other})
        assumed = Assumption(column=column, verdict=verdict, reason=reasons.get(column), if_switched=switched.headline)
        listed.append((abs(_size(switched) - now), assumed))
    return [assumed for _, assumed in sorted(listed, key=lambda pair: -pair[0])]


def _size(finding: Finding) -> float:
    return finding.outcomes[0].value if finding.outcomes else 0.0


def _answer(data: Dataset, outcome: str, changes: dict[str, float], verdicts: dict[str, Verdict]) -> Finding:
    checks = StandardChecks(Workbench(data), outcome, changes)
    checks.main_model(leave_out=[c for c, verdict in verdicts.items() if verdict == "caused_by_change"])
    checks.check_backwards()
    if not checks.backwards:
        checks.unseen()
        if checks.bench.useful:
            checks.answer()
    return checks.finding()
