"""
Checks on numbers that pass through the model.

The model may repeat a number it was shown, but not produce one. Anything it writes that
contains another number is withheld, and a scenario must be one the question actually states.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
#: Dates carry no measurement, and are matched as text.
_DATE = re.compile(r"\d{4}-\d{2}(?:-\d{2})?")

_STATED_IN_WORDS = {"doubl": 100.0, "twice": 100.0, "tripl": 200.0, "halv": -50.0, "half": -50.0}
_FALLING = ("cut", "lower", "reduc", "drop", "decreas", "less", "fall", "fell", "down", "halv", "half")


def numbers_in(value: Any) -> set[float]:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return {float(n.replace(",", "")) for n in _NUMBER.findall(_DATE.sub(" ", text))}


def is_supported(text: str, seen: Iterable[float]) -> bool:
    """Whether every number in ``text`` is one already seen, allowing it to be rounded."""
    known = list(seen)
    for token in _NUMBER.findall(_DATE.sub(" ", text)):
        token = token.replace(",", "")
        places = len(token.partition(".")[2])
        if not any(round(k, places) == float(token) for k in known):
            return False
    return True


def is_stated(question: str, percent: float) -> bool:
    """Whether the question asks for this percentage change, in digits or in words."""
    text = question.lower()
    if any(word in text and percent == value for word, value in _STATED_IN_WORDS.items()):
        return True
    if abs(percent) not in numbers_in(text):
        return False
    return (percent < 0) == any(word in text for word in _FALLING)
