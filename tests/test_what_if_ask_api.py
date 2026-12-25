"""The public ask endpoint: off by default, capped, and streamed one event per line."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import what_if
from backend.config.settings import Settings
from backend.services import analyst_service
from tests.analyst.scripted import GOOD_RUN, QUESTION, Scripted

URL = "/what-if/shop-sales/ask"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    app = FastAPI()
    app.include_router(what_if.router)
    monkeypatch.setattr(analyst_service, "daily_spend", analyst_service.DailySpend())

    def configure(**settings):
        monkeypatch.setattr(what_if, "get_settings", lambda: Settings(**settings))
        return TestClient(app)

    return configure


def test_live_runs_are_off_by_default(client):
    assert client().post(URL, json={"question": QUESTION}).status_code == 503


@pytest.mark.parametrize("prices", [{}, {"another-model": {"input_per_1m": 1.0}}])
def test_an_unpriced_model_is_refused(client, prices):
    app = client(
        analyst_live_enabled=True, llm_provider="openai", openai_api_key="sk-test", llm_model_prices=prices
    )
    assert app.post(URL, json={"question": QUESTION}).status_code == 503


def test_a_run_is_streamed_and_charged_to_the_day(client, monkeypatch):
    monkeypatch.setattr(analyst_service, "openai_model", lambda settings: Scripted(GOOD_RUN, cost_usd=0.01))
    app = client(analyst_live_enabled=True, analyst_max_cost_usd=0.15, analyst_daily_cost_usd=0.21)
    response = app.post(URL, json={"question": QUESTION})
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[0]["kind"] == "started"
    assert events[-1]["finding"]["status"] == "answered"
    # The first run really cost 0.07, so 0.07 + 0.15 is over the limit.
    assert app.post(URL, json={"question": QUESTION}).status_code == 429


def test_unknown_data_and_bad_questions_are_refused(client):
    app = client(analyst_live_enabled=True)
    assert app.post("/what-if/nope/ask", json={"question": QUESTION}).status_code == 404
    assert app.post(URL, json={"question": "x" * 301}).status_code == 422


def test_openai_replies_become_turns_with_a_cost(monkeypatch):
    import openai

    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        tool = SimpleNamespace(id="c1", type="function", function=SimpleNamespace(name="look", arguments="{}"))
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=100_000),
            choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tool]))],
        )

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: fake)
    model = analyst_service.openai_model(
        Settings(
            llm_provider="openai", openai_api_key="sk-test",
            llm_model_prices={"gpt-5.4-mini": {"input_per_1m": 0.75, "output_per_1m": 4.5}},
        )
    )
    turn = model([], [])
    assert turn.tool_calls[0].name == "look"
    assert turn.cost_usd == pytest.approx(0.75 + 0.45)
    assert sent["tool_choice"] == "required"
