"""
Constraint 15: Scenario-trigger propagation latency.
All devices must see a new scenario within one poll interval.
Verified by simulating two virtual devices polling the state endpoint.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app, PERSONAS, SCENARIOS

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset():
    srv.state["scenario"] = "all_clear"
    srv.state["change_id"] = 1
    srv.state["acked"] = set()
    yield
    srv.state["scenario"] = "all_clear"
    srv.state["acked"] = set()


def _trigger(scenario):
    return client.post("/api/admin/trigger", json={"scenario": scenario}).json()


def _poll(persona_id: str) -> dict:
    return client.get(f"/api/state?device_id={persona_id}").json()


def test_all_devices_see_change_immediately():
    """
    After admin trigger, the VERY NEXT poll from any device returns the new scenario.
    No multi-poll delay — the state is globally consistent.
    """
    # Pre-poll to establish baseline
    before = {pid: _poll(pid)["last_state_change_id"] for pid in PERSONAS}

    result = _trigger("major_warning")
    new_change_id = result["change_id"]

    for persona_id in PERSONAS:
        after = _poll(persona_id)
        assert after["scenario"] == "major_warning", (
            f"{persona_id}: scenario still '{after['scenario']}' after trigger"
        )
        assert after["last_state_change_id"] == new_change_id, (
            f"{persona_id}: change_id is {after['last_state_change_id']}, "
            f"expected {new_change_id}"
        )
        assert after["last_state_change_id"] > before[persona_id], (
            f"{persona_id}: change_id did not increment"
        )


def test_change_id_is_globally_consistent():
    """All personas see the same change_id for the same trigger."""
    _trigger("minor_warning")
    ids = {pid: _poll(pid)["last_state_change_id"] for pid in PERSONAS}
    unique = set(ids.values())
    assert len(unique) == 1, (
        f"Devices see different change_ids after same trigger: {ids}"
    )


def test_rapid_scenario_transitions_all_visible():
    """
    Rapidly trigger all four scenarios. Each device's next poll sees the latest.
    """
    for scenario_id in ("all_clear", "minor_warning", "moderate_warning", "major_warning"):
        result = _trigger(scenario_id)
        expected_id = result["change_id"]
        for persona_id in PERSONAS:
            state = _poll(persona_id)
            assert state["scenario"] == scenario_id, (
                f"{persona_id}: expected '{scenario_id}', got '{state['scenario']}'"
            )
            assert state["last_state_change_id"] == expected_id


def test_ack_does_not_affect_other_devices_change_id():
    """ACK is per-device; it must not increment the global change_id."""
    _trigger("major_warning")
    before_id = _poll("persona_en_lowground")["last_state_change_id"]
    client.post("/api/device/ack?device_id=persona_en_lowground")
    after_id = _poll("persona_en_lowground")["last_state_change_id"]
    assert after_id == before_id, (
        "ACK should not change the last_state_change_id — "
        "that would cause other devices to re-fetch assets unnecessarily"
    )


def test_two_virtual_devices_sync_simultaneously():
    """
    Two devices at different poll points both see the update on their next poll.
    Simulates five laptops in the demo all updating within one poll cycle.
    """
    device_a = "persona_en_lowground"
    device_b = "persona_zh_lowground"

    # Both poll before trigger
    id_a_before = _poll(device_a)["last_state_change_id"]
    id_b_before = _poll(device_b)["last_state_change_id"]

    # Trigger
    new_id = _trigger("moderate_warning")["change_id"]

    # Both poll after trigger (simulating their next scheduled poll)
    state_a = _poll(device_a)
    state_b = _poll(device_b)

    assert state_a["last_state_change_id"] == new_id
    assert state_b["last_state_change_id"] == new_id
    assert state_a["scenario"] == "moderate_warning"
    assert state_b["scenario"] == "moderate_warning"
