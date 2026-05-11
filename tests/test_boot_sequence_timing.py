"""
Constraint 12: Cold boot under 5 seconds.
ESP32 wake + Wi-Fi reconnect + first state fetch + first render must be fast.
We test the server-side portion: state endpoint response time.
The 5s budget is dominated by Wi-Fi reconnect (~2s) + this test's measured time.
"""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app, PERSONAS

client = TestClient(app)

# On real hardware: ~2s for Wi-Fi reconnect + TLS, ~150ms for state fetch + parse.
# We measure the server's share only; total must still be under 5s.
SERVER_RESPONSE_BUDGET_MS = 500   # server must respond in under 500ms
ASSET_FETCH_BUDGET_MS     = 3000  # all referenced assets fetched in under 3s
TOTAL_BOOT_BUDGET_MS      = 5000  # (informational; hardware adds ~2s Wi-Fi)


@pytest.fixture(autouse=True)
def reset():
    srv.state["scenario"] = "all_clear"
    srv.state["change_id"] = 1
    srv.state["acked"] = set()
    yield
    srv.state["scenario"] = "all_clear"
    srv.state["acked"] = set()


def _trigger(scenario):
    client.post("/api/admin/trigger", json={"scenario": scenario})


@pytest.mark.parametrize("persona_id", list(PERSONAS.keys()))
def test_state_endpoint_responds_fast(persona_id):
    """State endpoint must respond within SERVER_RESPONSE_BUDGET_MS."""
    start = time.perf_counter()
    resp = client.get(f"/api/state?device_id={persona_id}")
    elapsed_ms = (time.perf_counter() - start) * 1000

    assert resp.status_code == 200
    assert elapsed_ms < SERVER_RESPONSE_BUDGET_MS, (
        f"{persona_id}: state endpoint took {elapsed_ms:.1f}ms "
        f"(budget {SERVER_RESPONSE_BUDGET_MS}ms)"
    )


def test_all_asset_fetches_complete_within_budget():
    """
    Simulate cold boot: fetch state then fetch all referenced asset URLs.
    Total fetch time (server-side, no real network) must be under ASSET_FETCH_BUDGET_MS.
    On real hardware add ~2s for Wi-Fi; still under 5s total.
    """
    _trigger("major_warning")
    persona_id = "persona_zh_lowground"  # worst case: server_png mode = most fetches

    boot_start = time.perf_counter()

    # Step 1: fetch state
    state = client.get(f"/api/state?device_id={persona_id}").json()

    # Step 2: fetch all asset URLs referenced in state
    for key, asset in state["assets"].items():
        url = asset.get("url")
        if url and asset.get("mode") != "device":
            client.get(url)

    elapsed_ms = (time.perf_counter() - boot_start) * 1000
    assert elapsed_ms < ASSET_FETCH_BUDGET_MS, (
        f"Cold boot asset fetch took {elapsed_ms:.1f}ms "
        f"(budget {ASSET_FETCH_BUDGET_MS}ms, excluding ~2s hardware Wi-Fi reconnect)"
    )


def test_state_endpoint_consistent_response_time():
    """Response time must not degrade on repeated calls (no memory leak / slow rebuild)."""
    times = []
    for _ in range(10):
        start = time.perf_counter()
        client.get("/api/state?device_id=persona_en_lowground")
        times.append((time.perf_counter() - start) * 1000)

    worst = max(times)
    assert worst < SERVER_RESPONSE_BUDGET_MS, (
        f"Worst of 10 calls: {worst:.1f}ms — state endpoint degrades under repeated calls"
    )


def test_admin_trigger_responds_fast():
    """Admin trigger must be fast — it blocks all devices until they next poll."""
    start = time.perf_counter()
    resp = client.post("/api/admin/trigger", json={"scenario": "major_warning"})
    elapsed_ms = (time.perf_counter() - start) * 1000

    assert resp.status_code == 200
    assert elapsed_ms < SERVER_RESPONSE_BUDGET_MS, (
        f"Admin trigger took {elapsed_ms:.1f}ms (budget {SERVER_RESPONSE_BUDGET_MS}ms)"
    )
