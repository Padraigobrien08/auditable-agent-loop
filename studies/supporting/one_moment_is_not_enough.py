"""
Does the answer key work when a common cause reaches two columns at different times?

Compares allowing for the cause at one moment, as the app first did, with allowing for its previous
six months as well. Practice tables with delays, where the pair's link is false.

    python3 -m studies.supporting.one_moment_is_not_enough
"""

from __future__ import annotations

from analyst import Budget, find_insights, patterns
from studies.agents_on_patterns.policies import POLICIES, as_model
from studies.agents_on_patterns.score import grade
from studies.agents_on_patterns.tables import build


def caught() -> tuple[int, int]:
    """How many false links a judge who knows the answer keeps out, of how many tables."""
    worlds = [w for w in (build("common_cause", seed) for seed in range(16)) if w.delayed]
    kept_out = 0
    for world in worlds:
        report = list(find_insights(world.table, Budget(), as_model(world, POLICIES["ideal"])))[-1].report
        assert report is not None
        kept_out += grade(world, report).false_links == 0
    return kept_out, len(worlds)


def main() -> None:
    print("previous six months as well: caught %d of %d" % caught())
    patterns._REACH = 0
    print("one moment only: caught %d of %d" % caught())


if __name__ == "__main__":
    main()
