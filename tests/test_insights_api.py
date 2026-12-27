"""The public insights endpoint, on the real climate records with scripted agents."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import insights
from backend.config.settings import Settings
from backend.services import analyst_run_service, analyst_service
from tests.analyst.scripted import call
from tests.analyst.test_explain import Agent
from tests.analyst.test_insights import Agents

URL = "/insights/climate/search"
EXPLAIN = "/insights/climate/explain/temperature"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    app = FastAPI()
    app.include_router(insights.router)
    monkeypatch.setattr(analyst_service, "daily_spend", analyst_service.DailySpend())
    # Saving is tested in test_saved_runs.py; here it must not touch a real database.
    monkeypatch.setattr(analyst_run_service, "begin", lambda *args: None)

    def configure(**settings):
        monkeypatch.setattr(insights, "get_settings", lambda: Settings(**settings))
        return TestClient(app)

    return configure


def test_off_by_default_and_only_bundled_data(client):
    assert client().post(URL).status_code == 503
    assert client(analyst_live_enabled=True).post("/insights/nope/search").status_code == 404
    assert client().post(EXPLAIN).status_code == 503
    live = client(analyst_live_enabled=True)
    assert live.post("/insights/climate/explain/nope").status_code == 404
    # The search tests monthly patterns, and bike rides are by the hour.
    assert live.post("/insights/bikes/search").status_code == 404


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


def test_temperature_goes_with_co2_and_el_nino(client, monkeypatch):
    plays = [call("delay", column="el_nino", months=n) for n in (3, 4, 5, 6)]
    monkeypatch.setattr(analyst_service, "openai_model", lambda settings: Agent(plays, results=(), cost_usd=0.001))
    app = client(analyst_live_enabled=True, analyst_max_cost_usd=0.15, analyst_daily_cost_usd=1.0)
    events = [json.loads(line) for line in app.post(f"{EXPLAIN}?mode=agent").text.splitlines()]
    answer = events[-1]["explanation"]
    held = {c["headline"]: c["detail"] for c in answer["claims"] if c["status"] == "held_up"}
    assert set(held) == {
        "When CO2 is high, global temperature tends to be higher.",
        "When the El Niño index is high, global temperature tends to be higher.",
    }
    # Known to be true, and still not shown: anything that rises smoothly would fit as well.
    assert "anything else with a trend would fit as well" in held["When CO2 is high, global temperature tends to be higher."]
    assert events[-1]["cost_usd"] == pytest.approx(0.006)


def test_a_full_search_finds_nothing_more_in_climate(client, monkeypatch):
    monkeypatch.setattr(analyst_service, "openai_model", lambda settings: Agent(results=()))
    app = client(analyst_live_enabled=True, analyst_max_cost_usd=0.15, analyst_daily_cost_usd=1.0)
    answer = json.loads(app.post(f"{EXPLAIN}?mode=code").text.splitlines()[-1])["explanation"]
    assert (answer["experiments"], answer["kept"], len(answer["odd_periods"])) == (74, 0, 6)
    assert app.post(f"{EXPLAIN}?mode=nobody").status_code == 422


def test_a_team_can_be_asked_for(client, monkeypatch):
    monkeypatch.setattr(analyst_service, "openai_model", lambda settings: Agent([call("stop")] * 40, results=()))
    app = client(analyst_live_enabled=True, analyst_max_cost_usd=0.15, analyst_daily_cost_usd=1.0)
    events = [json.loads(line) for line in app.post(f"{EXPLAIN}?mode=team").text.splitlines()]
    assert events[-1]["kind"] == "explanation" and {"lead", "a1", "a2"} <= {e["investigator"] for e in events}
