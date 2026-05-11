"""
Constraint 9: Text rendering mode consistency.
Latin scripts (en, vi) → mode="device" + literal string (no Chinese in device strings).
Non-Latin (zh) → mode="server_png" + URL pointing to a real PNG on disk.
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

LATIN_PERSONAS   = [pid for pid, p in PERSONAS.items() if p["language"] in ("en", "vi")]
NONLATIN_PERSONAS = [pid for pid, p in PERSONAS.items() if p["language"] == "zh"]
TEXT_ASSET_KEYS  = ("headline_text", "body_text", "personalised_text")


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


# ── Latin personas must use device rendering ──────────────────────────────────

@pytest.mark.parametrize("persona_id", LATIN_PERSONAS)
@pytest.mark.parametrize("scenario_id", list(SCENARIOS.keys()))
def test_latin_persona_uses_device_mode(persona_id, scenario_id):
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    for key in TEXT_ASSET_KEYS:
        asset = state["assets"][key]
        assert asset["mode"] == "device", (
            f"{persona_id}/{scenario_id}/{key}: mode is '{asset['mode']}', "
            "expected 'device' for Latin-script persona"
        )


@pytest.mark.parametrize("persona_id", LATIN_PERSONAS)
@pytest.mark.parametrize("scenario_id", list(SCENARIOS.keys()))
def test_latin_device_mode_contains_text_string(persona_id, scenario_id):
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    for key in TEXT_ASSET_KEYS:
        asset = state["assets"][key]
        assert "text" in asset, (
            f"{persona_id}/{scenario_id}/{key}: device-mode asset missing 'text' field"
        )
        assert isinstance(asset["text"], str) and len(asset["text"]) > 0, (
            f"{persona_id}/{scenario_id}/{key}: 'text' field is empty or not a string"
        )


@pytest.mark.parametrize("persona_id", LATIN_PERSONAS)
@pytest.mark.parametrize("scenario_id", list(SCENARIOS.keys()))
def test_latin_device_text_contains_only_latin_codepoints(persona_id, scenario_id):
    """
    On-device font must cover all codepoints in device-mode text.
    English: Latin-1 (≤ U+00FF).
    Vietnamese: Latin Extended Additional (≤ U+1EFF) — diacritics like ắ, ộ are valid.
    Chinese (non-Latin) uses server_png — this test does not apply to zh personas.
    Any CJK, Cyrillic, Arabic, etc. in a device-mode string would be un-renderable.
    """
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    lang = state["device"]["language"]
    # Upper limit per language: en = Latin-1, vi = Latin Extended Additional
    max_cp = 0x00FF if lang == "en" else 0x1EFF
    for key in TEXT_ASSET_KEYS:
        text = state["assets"][key].get("text", "")
        for i, ch in enumerate(text):
            assert ord(ch) <= max_cp, (
                f"{persona_id}/{scenario_id}/{key}: character '{ch}' (U+{ord(ch):04X}) "
                f"at position {i} exceeds Latin range for lang='{lang}' "
                f"(max U+{max_cp:04X}). On-device font cannot render it."
            )


# ── Non-Latin personas must use server_png rendering ─────────────────────────

@pytest.mark.parametrize("persona_id", NONLATIN_PERSONAS)
@pytest.mark.parametrize("scenario_id", list(SCENARIOS.keys()))
def test_nonlatin_persona_uses_server_png_mode(persona_id, scenario_id):
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    for key in TEXT_ASSET_KEYS:
        asset = state["assets"][key]
        assert asset["mode"] == "server_png", (
            f"{persona_id}/{scenario_id}/{key}: mode is '{asset['mode']}', "
            "expected 'server_png' for non-Latin (zh) persona"
        )


@pytest.mark.parametrize("persona_id", NONLATIN_PERSONAS)
@pytest.mark.parametrize("scenario_id", list(SCENARIOS.keys()))
def test_nonlatin_server_png_url_points_to_real_file(persona_id, scenario_id):
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    for key in TEXT_ASSET_KEYS:
        asset = state["assets"][key]
        url = asset.get("url", "")
        assert url.endswith(".png"), (
            f"{persona_id}/{scenario_id}/{key}: URL '{url}' does not end in .png"
        )
        path = BASE / url.lstrip("/")
        assert path.exists(), (
            f"{persona_id}/{scenario_id}/{key}: PNG file not found at {path}"
        )
        assert path.stat().st_size > 0, f"{path} is empty"


@pytest.mark.parametrize("persona_id", NONLATIN_PERSONAS)
@pytest.mark.parametrize("scenario_id", list(SCENARIOS.keys()))
def test_nonlatin_server_png_is_valid_image(persona_id, scenario_id):
    from PIL import Image
    _trigger(scenario_id)
    state = client.get(f"/api/state?device_id={persona_id}").json()
    for key in TEXT_ASSET_KEYS:
        url = state["assets"][key].get("url", "")
        path = BASE / url.lstrip("/")
        if not path.exists():
            pytest.skip(f"File not found: {path}")
        img = Image.open(path)
        assert img.width == 480, f"{path.name}: width {img.width} != 480"
