"""The public insights endpoint, on the real climate records with a scripted agent."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import insights
from backend.config.settings import Settings
from backend.services import analyst_service
from tests.analyst.scripted import Scripted, call

URL = "/insights/climate/search"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    app = FastAPI()
    app.include_router(insights.router)
    monkeypatch.setattr(analyst_service, "daily_spend", analyst_service.DailySpend())

    def configure(**settings):
        monkeypatch.setattr(insights, "get_settings", lambda: Settings(**settings))
        return TestClient(app)

    return configure


def test_off_by_default_and_only_bundled_data(client):
    assert client().post(URL).status_code == 503
    assert client(analyst_live_enabled=True).post("/insights/nope/search").status_code == 404


def test_known_climate_patterns_are_found_and_the_smooth_one_is_not_claimed(client, monkeypatch):
    # The expected answers are listed in demo/datasets/climate.md.
    rounds = [
        [
            call("test_link", first="el_nino", second="temperature", months_later=3),
            call("test_season", column="co2", highest_month=5),
            call("test_link", first="co2", second="temperature", months_later=0),
            call("test_link", first="pacific_pattern", second="temperature", months_later=3, allowing_for=["el_nino"]),
        ],
        [call("finish", best=[{"idea": "i1", "meaning": "A warm ocean heats the air."}, {"idea": "i2", "meaning": "Plants."}])],
    ]
    monkeypatch.setattr(analyst_service, "openai_model", lambda settings: Scripted(rounds, cost_usd=0.01))
    app = client(analyst_live_enabled=True, analyst_max_cost_usd=0.15, analyst_daily_cost_usd=0.16)
    events = [json.loads(line) for line in app.post(URL).text.splitlines()]
    assert [e["result"]["outcome"] for e in events if e["kind"] == "step"] == ["yes", "yes", "cannot_tell", "no"]
    report = events[-1]["report"]
    assert [i["status"] for i in report["insights"]] == ["held_up", "held_up"]
    assert (report["explored"], report["held_back"]) == ("1960 to 2003", "2004 to 2025")
    assert app.post(URL).status_code == 429
