"""
Constraint 5: JSON state payload ≤ 2KB.
ESP32 JSON parsers work best with bounded payloads. Every (scenario × persona) must fit.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app, PERSONAS, SCENARIOS

client = TestClient(app)
MAX_BYTES = 2_048


@pytest.fixture(autouse=True)
def reset():
    from datetime import datetime, timezone
    srv.state["scenario"] = "all_clear"
    srv.state["change_id"] = 1
    srv.state["acked"] = set()
    yield
    srv.state["scenario"] = "all_clear"
    srv.state["acked"] = set()


def _trigger(scenario):
    client.post("/api/admin/trigger", json={"scenario": scenario})


@pytest.mark.parametrize("scenario_id", list(SCENARIOS.keys()))
@pytest.mark.parametrize("persona_id", list(PERSONAS.keys()))
def test_state_payload_under_2kb(scenario_id, persona_id):
    _trigger(scenario_id)
    resp = client.get(f"/api/state?device_id={persona_id}")
    assert resp.status_code == 200
    body = resp.content
    assert len(body) <= MAX_BYTES, (
        f"{persona_id}/{scenario_id}: response body is {len(body)} bytes "
        f"(limit {MAX_BYTES}). Trim asset URLs or text strings."
    )


def test_payload_is_valid_json_for_all_combinations():
    for scenario_id in SCENARIOS:
        _trigger(scenario_id)
        for persona_id in PERSONAS:
            resp = client.get(f"/api/state?device_id={persona_id}")
            try:
                json.loads(resp.content)
            except json.JSONDecodeError as e:
                pytest.fail(f"{persona_id}/{scenario_id}: invalid JSON — {e}")


def test_worst_case_payload_size():
    """Report worst-case payload size across all combinations."""
    worst = 0
    worst_label = ""
    for scenario_id in SCENARIOS:
        _trigger(scenario_id)
        for persona_id in PERSONAS:
            size = len(client.get(f"/api/state?device_id={persona_id}").content)
            if size > worst:
                worst = size
                worst_label = f"{persona_id}/{scenario_id}"
    print(f"\nWorst-case payload: {worst} bytes at {worst_label}")
    assert worst <= MAX_BYTES
