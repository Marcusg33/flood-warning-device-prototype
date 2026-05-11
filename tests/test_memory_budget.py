"""
Constraint 3: Concurrent asset working set ≤ 2MB.
ESP32-S3 has 8MB PSRAM but must reserve ~300KB for framebuffer + heap.
The assets resident at any one time must stay under 2,000,000 bytes.

For each (scenario × persona × view), enumerate simultaneously-resident assets
and sum their on-disk sizes.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app, PERSONAS, SCENARIOS

BASE = Path(__file__).parent.parent
ASSETS = BASE / "assets"
MAX_BYTES = 2_000_000

client = TestClient(app)

VIEWS = ["summary", "detail", "floodplan"]  # views available during a warning
QUIET_VIEWS = ["quiet"]


def asset_bytes(url: str) -> int:
    """Return on-disk size for an asset URL, 0 if file missing."""
    if not url:
        return 0
    rel = url.lstrip("/")
    path = BASE / rel
    return path.stat().st_size if path.exists() else 0


def resident_assets_for(state: dict, view: str) -> dict[str, int]:
    """
    Return {label: bytes} for all assets simultaneously resident
    for a given state response and view.
    """
    assets = state["assets"]
    resident = {}

    # Siren is always cached if it was ever played (persists in PSRAM)
    if state["warning"]["siren_active"] or state["scenario"] == "major_warning":
        resident["siren"] = asset_bytes(assets["siren_audio"]["url"])

    # Map is always shown
    resident["map"] = asset_bytes(assets["map_image"]["url"])

    if view in ("summary", "quiet"):
        # Headline + personalised text
        hl = assets["headline_text"]
        if hl.get("mode") == "server_png":
            resident["headline_png"] = asset_bytes(hl["url"])
        pt = assets["personalised_text"]
        if pt.get("mode") == "server_png":
            resident["personalised_png"] = asset_bytes(pt["url"])

    if view == "detail":
        hl = assets["headline_text"]
        if hl.get("mode") == "server_png":
            resident["headline_png"] = asset_bytes(hl["url"])
        bt = assets["body_text"]
        if bt.get("mode") == "server_png":
            resident["body_png"] = asset_bytes(bt["url"])

    # During a warning, the spoken audio is fetched once and stays resident
    if state["scenario"] != "all_clear":
        resident["spoken_audio"] = asset_bytes(
            assets["spoken_warning_audio"]["url"]
        )

    return resident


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
def test_concurrent_memory_under_2mb(scenario_id, persona_id):
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    views = QUIET_VIEWS if scenario_id == "all_clear" else VIEWS

    for view in views:
        resident = resident_assets_for(state, view)
        total = sum(resident.values())
        assert total <= MAX_BYTES, (
            f"{persona_id} / {scenario_id} / {view}: "
            f"resident assets = {total:,} bytes > {MAX_BYTES:,} byte limit. "
            f"Breakdown: {resident}"
        )


def test_peak_memory_across_all_combinations():
    """Single test reporting the worst-case peak across all combinations."""
    peak = 0
    peak_label = ""
    for scenario_id in SCENARIOS:
        _trigger(scenario_id)
        for persona_id in PERSONAS:
            state = client.get(f"/api/state?device_id={persona_id}").json()
            views = QUIET_VIEWS if scenario_id == "all_clear" else VIEWS
            for view in views:
                resident = resident_assets_for(state, view)
                total = sum(resident.values())
                if total > peak:
                    peak = total
                    peak_label = f"{persona_id}/{scenario_id}/{view}"

    print(f"\nPeak working set: {peak:,} bytes ({peak/1024:.1f} KB) at {peak_label}")
    assert peak <= MAX_BYTES, f"Peak {peak:,} bytes exceeds {MAX_BYTES:,} limit"
