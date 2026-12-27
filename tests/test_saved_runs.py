"""Saved runs: every step is kept, and a broken database never breaks the run it was saving."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from analyst import Event
from backend.api.routes import insights
from backend.config.settings import Settings
from backend.db.base import Base
from backend.db.session import get_db
from backend.models.analyst_run import AnalystRun
from backend.repositories.analyst_run_repository import AnalystRunRepository
from backend.services import analyst_run_service as service
from backend.services import analyst_service
from tests.analyst.scripted import call
from tests.analyst.test_explain import Agent

EXPLAIN = "/insights/climate/explain/temperature"


@pytest.fixture
def sessions(monkeypatch: pytest.MonkeyPatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    made = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(service, "SessionLocal", made)
    yield made
    engine.dispose()


@pytest.fixture
def client(sessions, monkeypatch: pytest.MonkeyPatch):
    app = FastAPI()
    app.include_router(insights.router)

    def db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = db
    monkeypatch.setattr(analyst_service, "daily_spend", analyst_service.DailySpend())
    monkeypatch.setattr(analyst_service, "openai_model", lambda settings: Agent([call("stop")] * 40, results=(), cost_usd=0.001))
    monkeypatch.setattr(insights, "get_settings", lambda: Settings(analyst_live_enabled=True))
    return TestClient(app)


def _step(seq: int) -> Event:
    return Event(investigator="lead", round=1, seq=seq, kind="step", tool="look_at", cost_usd=seq / 100)


def _status(sessions, run_id: UUID) -> str:
    with sessions() as db:
        return service.load(db, run_id).status


def _break(monkeypatch, method: str, after: int = 0) -> None:
    real, calls = getattr(AnalystRunRepository, method), []

    def broken(self, *args):
        calls.append(1)
        if len(calls) > after:
            raise OperationalError("insert", {}, Exception("the database is gone"))
        return real(self, *args)

    monkeypatch.setattr(AnalystRunRepository, method, broken)


def test_a_run_reads_back_exactly_as_it_was_sent(client):
    response = client.post(f"{EXPLAIN}?mode=team")
    sent = [json.loads(line) for line in response.text.splitlines()]
    run = client.get(f"/insights/runs/{response.headers['X-Run-Id']}").json()
    assert run["events"] == sent
    assert (run["status"], run["mode"]) == ("finished", "team")
    assert run["headline"] == sent[-1]["explanation"]["headline"]
    assert run["cost_usd"] == pytest.approx(sent[-1]["cost_usd"])

    listed = client.get(f"{EXPLAIN}/runs").json()
    assert listed["live"] is True and [r["id"] for r in listed["runs"]] == [run["id"]]
    assert "events" not in listed["runs"][0]
    assert client.get("/insights/climate/explain/co2/runs").json()["runs"] == []


def test_saved_runs_can_be_read_with_live_runs_off(client, monkeypatch):
    run_id = client.post(f"{EXPLAIN}?mode=team").headers["X-Run-Id"]
    monkeypatch.setattr(insights, "get_settings", lambda: Settings(analyst_live_enabled=False))
    listed = client.get(f"{EXPLAIN}/runs").json()
    assert listed["live"] is False and len(listed["runs"]) == 1
    assert client.get(f"/insights/runs/{run_id}").status_code == 200
    # A refused run leaves nothing behind.
    assert client.post(EXPLAIN).status_code == 503


def test_what_is_not_there_is_a_404(client):
    assert client.get(f"/insights/runs/{uuid4()}").status_code == 404
    assert client.get("/insights/climate/explain/nope/runs").status_code == 404
    assert client.get("/insights/nope/explain/temperature/runs").status_code == 404


def test_a_run_that_cannot_be_opened_still_runs(client, monkeypatch):
    _break(monkeypatch, "add")
    response = client.post(f"{EXPLAIN}?mode=team")
    assert "X-Run-Id" not in response.headers
    assert json.loads(response.text.splitlines()[-1])["kind"] == "explanation"


def test_a_database_lost_halfway_does_not_stop_the_run(client, sessions, monkeypatch):
    _break(monkeypatch, "add_event", after=2)
    response = client.post(f"{EXPLAIN}?mode=team")
    assert json.loads(response.text.splitlines()[-1])["kind"] == "explanation"
    # The saved copy has no hole in it, and is not offered as a finished run.
    with sessions() as db:
        kept = service.load(db, UUID(response.headers["X-Run-Id"]))
    assert len(kept.events) == 2 and kept.status == "running"
    assert client.get(f"{EXPLAIN}/runs").json()["runs"] == []


def test_a_visitor_who_leaves_ends_the_run_too(sessions):
    closed = []

    def steps():
        try:
            yield from (_step(n) for n in range(9))
        finally:
            closed.append(True)

    run_id = service.begin("bikes", "rides", "team")
    events = service.saved(run_id, steps())
    next(events)
    next(events)
    events.close()
    assert closed == [True] and _status(sessions, run_id) == "stopped"


def test_a_run_that_breaks_is_saved_as_failed(sessions):
    def steps():
        yield _step(0)
        raise RuntimeError("no")

    run_id = service.begin("bikes", "rides", "team")
    with pytest.raises(RuntimeError):
        list(service.saved(run_id, steps()))
    assert _status(sessions, run_id) == "failed"


def test_a_restart_keeps_the_steps_so_far_and_says_it_was_cut_off(sessions):
    run_id = service.begin("bikes", "rides", "team")
    events = service.saved(run_id, iter(_step(n) for n in range(9)))
    next(events)
    # Nothing else runs when a server dies, so the steps must be there already.
    with sessions() as db:
        assert len(service.load(db, run_id).events) == 1
    assert _status(sessions, run_id) == "running"
    with sessions.begin() as db:
        db.get(AnalystRun, run_id).updated_at = datetime.now(UTC) - timedelta(hours=1)
    assert _status(sessions, run_id) == "interrupted"
