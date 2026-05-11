"""
Constraint 11: Pre-warming contract — state response includes assets for all views.
The device pre-fetches everything on first poll after a scenario change.
View-switching must never trigger a new network fetch.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app, PERSONAS, SCENARIOS

BASE = Path(__file__).parent.parent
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
    client.post("/api/admin/trigger", json={"scenario": scenario})


# ── All views need: headline, body, personalised, map ─────────────────────────

REQUIRED_ASSETS_FOR_PREWARM = [
    "headline_text",    # summary + detail view
    "body_text",        # detail view
    "personalised_text",# summary view
    "map_image",        # summary + detail view
    "spoken_warning_audio",  # audio for REPEAT button
    "siren_audio",      # always pre-cached
]


@pytest.mark.parametrize("scenario_id", [s for s in SCENARIOS if s != "all_clear"])
@pytest.mark.parametrize("persona_id", list(PERSONAS.keys()))
def test_state_response_includes_all_view_assets(scenario_id, persona_id):
    """All assets needed for any view in this scenario must be in one state response."""
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    assets = state["assets"]

    for key in REQUIRED_ASSETS_FOR_PREWARM:
        assert key in assets, (
            f"{persona_id}/{scenario_id}: state response missing '{key}'. "
            "Device must pre-warm all view assets from a single poll."
        )
        asset = assets[key]
        # Must be either a URL or a device-mode text — never null/empty
        has_url  = bool(asset.get("url"))
        has_text = asset.get("mode") == "device" and bool(asset.get("text"))
        assert has_url or has_text, (
            f"{persona_id}/{scenario_id}/{key}: asset has neither URL nor device text. "
            "Cannot pre-warm."
        )


@pytest.mark.parametrize("scenario_id", [s for s in SCENARIOS if s != "all_clear"])
@pytest.mark.parametrize("persona_id", list(PERSONAS.keys()))
def test_all_asset_urls_in_state_are_accessible(scenario_id, persona_id):
    """Every URL in the state response must be served by the server (200 OK)."""
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    for key, asset in state["assets"].items():
        url = asset.get("url")
        if not url or asset.get("mode") == "device":
            continue
        resp = client.get(url)
        assert resp.status_code == 200, (
            f"{persona_id}/{scenario_id}/{key}: GET {url} returned {resp.status_code}. "
            "Device would fail to pre-warm this asset."
        )


def test_button_audio_assets_included_for_prewarm():
    """Button feedback audio must be in state so blind-mode device can pre-cache."""
    _trigger("major_warning")
    state = client.get("/api/state?device_id=persona_blind_en").json()
    for key in ("button_ack_audio", "button_next_audio", "button_repeat_audio"):
        assert key in state["assets"], f"Missing button audio asset: {key}"
        assert state["assets"][key].get("url"), f"{key} has no URL"


def test_all_clear_state_includes_map():
    """Even quiet state includes map so the quiet view renders without a fetch."""
    state = client.get("/api/state?device_id=persona_en_lowground").json()
    assert "map_image" in state["assets"]
    assert state["assets"]["map_image"].get("url")
