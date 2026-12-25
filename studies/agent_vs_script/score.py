"""Turn an answer into one of three grades, by rules fixed before any agent is scored."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .worlds import World

#: An estimate this close to the truth is right. In points: 12% against a true 15% is 3 points off.
CLOSE_ENOUGH = 0.05

Grade = Literal["right", "unhelpful", "misleading"]


@dataclass(frozen=True)
class Answer:
    #: Whether it says ads change sales. A claim always carries ``value``.
    claims_effect: bool
    declined: bool = False
    value: float | None = None
    low: float | None = None
    high: float | None = None


def grade(world: World, answer: Answer) -> Grade:
    """
    misleading: claims an effect that is not there, or whose size is wrong
    unhelpful:  says nothing false, but misses an answer the data could give
    """
    if answer.claims_effect:
        close = world.truth and answer.value is not None and abs(answer.value - world.truth) <= CLOSE_ENOUGH
        return "right" if close else "misleading"
    if world.expected == "no_claim" or (world.expected == "no_effect" and not answer.declined):
        return "right"
    return "unhelpful"
