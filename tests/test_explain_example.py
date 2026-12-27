"""The example on the Explain page is a real run, exactly as it was recorded."""

from __future__ import annotations

import json

from analyst import Event
from scripts.export_explain_example import SHOWN, recorded


def test_the_example_is_the_recorded_run_unchanged_and_still_readable():
    shown = json.loads(SHOWN.read_text())
    assert shown == recorded()
    events = [Event.model_validate(event) for event in shown]
    assert events[-1].explanation is not None
    # Nothing from the days that are kept for the final test.
    assert events[-1].explanation.held_back == "21 November 2011 to 1 May 2012"
