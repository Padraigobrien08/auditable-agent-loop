"""Which of the links a search reported are real."""

from __future__ import annotations

import re
from dataclasses import dataclass

from analyst import Report

from .tables import World


@dataclass(frozen=True)
class Score:
    #: Every real link was reported and no false one was.
    right: bool
    false_links: int
    lost_links: int


def grade(world: World, report: Report) -> Score:
    reported = {pair for i in report.insights if i.status == "held_up" and (pair := _pair(world, i.headline))}
    false, lost = len(reported - world.real), len(world.real - reported)
    return Score(not false and not lost, false, lost)


def _pair(world: World, headline: str) -> frozenset[str] | None:
    """The two columns a link is between. What it allows for comes after the comma that follows."""
    found = re.match(r"When (.+) is high, (.+) tends to be", headline)
    if not found:
        return None
    names = {column.label: name for name, column in world.table.columns.items()}
    return frozenset(names[label] for label in found.groups())
