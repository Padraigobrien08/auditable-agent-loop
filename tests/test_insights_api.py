"""The public insights endpoint, on the real climate records with scripted agents."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import insights
from backend.config.settings import Settings
from backend.services import analyst_service
from tests.analyst.test_insights import Agents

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


def test_known_climate_patterns_hold_up_and_the_smooth_one_is_not_claimed(client, monkeypatch):
    # The expected answers were written down in demo/datasets/climate.md before any agent ran.
    monkeypatch.setattr(analyst_service, "openai_model", lambda settings: Agents(cost_usd=0.001))
    app = client(analyst_live_enabled=True, analyst_max_cost_usd=0.15, analyst_daily_cost_usd=0.16)
    events = [json.loads(line) for line in app.post(URL).text.splitlines()]
    report = events[-1]["report"]
    assert {i["headline"] for i in report["insights"] if i["status"] == "held_up"} == {
        "CO2 is highest around May.",
        "Air clarity is highest around January.",
        "Global temperature is rising.",
        "CO2 is rising.",
        "When the El Niño index is high, global temperature tends to be higher 4 months later.",
        "When the El Niño index is high, the Pacific pattern index tends to be higher too.",
    }
    assert (report["explored"], report["held_back"]) == ("1960 to 2003", "2004 to 2025")
    # 2 links at 3 questions and 4 others at 2, so 0.014 of the 0.16 is gone and 0.15 no longer fits.
    assert events[-1]["cost_usd"] == pytest.approx(0.014)
    assert app.post(URL).status_code == 429
