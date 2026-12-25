"""The public what-if endpoint: right numbers, bounded input, no account."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import what_if
from scripts.build_demo_dataset import OUTPUT as OTHER_DATASET

URL = "/what-if/shop-sales/simulate"


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(what_if.router)
    return TestClient(app)


def _outcomes(body: dict) -> dict[str, dict]:
    return {o["name"]: o for o in body["outcomes"]}


def test_a_price_rise_lowers_units_and_keeps_revenue_exact(client: TestClient):
    body = client.post(URL, json={"changes": {"price": 0.1}}).json()
    out = _outcomes(body)
    units, revenue = out["units_sold"], out["revenue"]
    assert units["after"] / units["before"] == pytest.approx(0.85, abs=0.02)
    assert units["low"] < units["after"] < units["high"]
    assert revenue["after"] / revenue["before"] == pytest.approx(
        1.1 * units["after"] / units["before"]
    )
    # The headline is the average of the charted weeks, not a separate calculation.
    series = body["series"]
    assert len(series) == body["periods_replayed"] == 52
    assert sum(p["value"] for p in series) / 52 == pytest.approx(revenue["after"])


def test_an_assumption_is_labelled_and_has_no_range(client: TestClient):
    body = client.post(
        URL, json={"changes": {"price": 0.1}, "assumptions": {"price": -0.05}}
    ).json()
    price = body["drivers"][0]["effect"]
    assert price["source"] == "assumed"
    assert price["low"] is None and price["high"] is None
    assert price["estimated_value"] == pytest.approx(-0.15, abs=0.02)
    units = _outcomes(body)["units_sold"]
    assert units["after"] / units["before"] == pytest.approx(0.95)


@pytest.mark.parametrize(
    "payload",
    [
        {"changes": {"weather": 0.1}},
        {"changes": {"price": 5}},
        {"changes": {"price": -1}},
        {"assumptions": {"price": -1}},
        {"assumptions": {"weather": 0.1}},
        {"surprise": 1},
    ],
)
def test_bad_scenarios_are_refused(client: TestClient, payload: dict):
    assert client.post(URL, json=payload).status_code == 422


def test_only_catalogued_datasets_can_be_read(client: TestClient):
    assert OTHER_DATASET.exists()
    assert client.post("/what-if/operational_delivery/simulate", json={}).status_code == 404
