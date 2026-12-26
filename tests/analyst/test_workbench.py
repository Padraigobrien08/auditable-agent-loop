"""Comparing models on the held-back weeks, as the study's scripts do."""

from __future__ import annotations

import pytest

from analyst.workbench import ToolError, Workbench

from .scripted import BOTH, shop


def _bench(*fits):
    bench = Workbench(shop())
    for drivers, season in fits:
        bench.fit("units_sold", drivers, season)
    return bench


def test_a_model_that_predicts_well_for_the_wrong_reason_is_dropped():
    # Without price, both models miss the unseen weeks about equally. Only one allows for December.
    bench = _bench((["ad_spend"], False), (["ad_spend"], True))
    compared = bench.compare("units_sold")
    assert compared.data["dropped_because_a_fuller_model_changes_the_effect"] == {"m1": "m2"}
    bench.simulate({"ad_spend": 100})
    assert bench.outcomes[0].low < 0.08 < bench.outcomes[0].high < 0.2


def test_the_held_back_weeks_are_opened_once():
    bench = _bench((BOTH, True), (BOTH, False))
    bench.compare("units_sold")
    with pytest.raises(ToolError, match="already been used"):
        bench.compare("units_sold")
    with pytest.raises(ToolError, match="already been used"):
        bench.test_unseen("m1")
    with pytest.raises(ToolError, match="no new models"):
        bench.fit("units_sold", ["price"])


def test_one_model_cannot_be_compared_with_nothing():
    with pytest.raises(ToolError, match="nothing to be compared with"):
        _bench((BOTH, True)).compare("units_sold")


def test_what_the_answer_rests_on():
    bench = _bench((BOTH, True))
    table = bench.depends_on("m1", {"ad_spend": 1.0}).data
    assert set(table["if_left_out"]) == {"price", "time of year"}
    assert table["if_left_out"]["time of year"]["percent"] > 20 > table["with_everything"]["percent"]
