"""
Constraint 6: Sustained network bandwidth.
Simulate a realistic device session and verify:
- Quiet polling (5s interval) stays under 100 KB/min
- First 60s after major warning escalation stays under 500 KB total
"""

from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app, PERSONAS, SCENARIOS
from fastapi.testclient import TestClient

BASE = Path(__file__).parent.parent
client = TestClient(app)

POLL_QUIET_S = 5
POLL_ACTIVE_S = 2
QUIET_BUDGET_KB_PER_MIN = 100
ESCALATION_BUDGET_KB = 500


def asset_size(url: str) -> int:
    if not url:
        return 0
    path = BASE / url.lstrip("/")
    return path.stat().st_size if path.exists() else 0


def fetch_state_bytes(persona_id: str) -> int:
    return len(client.get(f"/api/state?device_id={persona_id}").content)


def fetch_new_assets(state: dict, seen_urls: set) -> int:
    """Sum sizes of asset URLs in state not yet fetched."""
    total = 0
    for asset in state["assets"].values():
        url = asset.get("url")
        if url and url not in seen_urls and asset.get("mode") != "device":
            total += asset_size(url)
            seen_urls.add(url)
    return total


def _reset():
    from datetime import datetime, timezone
    srv.state["scenario"] = "all_clear"
    srv.state["change_id"] = 1
    srv.state["acked"] = set()


def _trigger(scenario):
    client.post("/api/admin/trigger", json={"scenario": scenario})


def test_quiet_polling_bandwidth_under_100kb_per_minute():
    """60 seconds / 5s interval = 12 polls. Only state JSON, no new assets."""
    _reset()
    persona_id = "persona_en_lowground"
    seen_urls: set = set()

    # First poll fetches all assets
    state = client.get(f"/api/state?device_id={persona_id}").json()
    fetch_new_assets(state, seen_urls)  # prime the cache

    # 12 subsequent quiet polls — only JSON bytes
    total_bytes = 0
    for _ in range(12):
        total_bytes += fetch_state_bytes(persona_id)

    total_kb = total_bytes / 1024
    assert total_kb <= QUIET_BUDGET_KB_PER_MIN, (
        f"Quiet polling: {total_kb:.1f} KB in 60s "
        f"(12 × 5s polls) exceeds {QUIET_BUDGET_KB_PER_MIN} KB/min limit"
    )


def test_major_warning_escalation_under_500kb_first_60s():
    """
    First 60s after major warning: 30 polls × 2s interval.
    New assets fetched on first poll after escalation, then only state JSON.
    """
    _reset()
    persona_id = "persona_zh_lowground"  # zh uses server PNGs — worst case for asset fetches
    seen_urls: set = set()

    # Prime quiet state
    state = client.get(f"/api/state?device_id={persona_id}").json()
    fetch_new_assets(state, seen_urls)

    # Escalate to major
    _trigger("major_warning")
    total_bytes = 0

    # 30 active polls (60s / 2s)
    for i in range(30):
        json_bytes = fetch_state_bytes(persona_id)
        total_bytes += json_bytes
        if i == 0:
            # First poll after escalation fetches new assets
            state = client.get(f"/api/state?device_id={persona_id}").json()
            total_bytes += fetch_new_assets(state, seen_urls)

    total_kb = total_bytes / 1024
    assert total_kb <= ESCALATION_BUDGET_KB, (
        f"Post-escalation 60s: {total_kb:.1f} KB "
        f"exceeds {ESCALATION_BUDGET_KB} KB limit"
    )


def test_per_poll_json_size_is_small():
    """Each poll transfers a bounded JSON response."""
    for scenario_id in SCENARIOS:
        _trigger(scenario_id)
        for persona_id in PERSONAS:
            size = fetch_state_bytes(persona_id)
            assert size <= 2048, (
                f"{persona_id}/{scenario_id}: poll response {size} bytes > 2048"
            )


def test_total_unique_asset_bytes_per_persona_reasonable():
    """
    Total unique bytes a device ever fetches across all scenarios must be reasonable.
    A device only fetches each URL once (cached). Max unique asset bytes < 2MB.
    """
    for persona_id in PERSONAS:
        seen_urls: set = set()
        total = 0
        for scenario_id in SCENARIOS:
            _trigger(scenario_id)
            state = client.get(f"/api/state?device_id={persona_id}").json()
            total += fetch_new_assets(state, seen_urls)
        assert total < 2_000_000, (
            f"{persona_id}: total unique asset bytes across all scenarios = "
            f"{total:,} bytes (>2MB)"
        )
