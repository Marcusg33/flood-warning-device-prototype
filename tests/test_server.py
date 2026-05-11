"""
Pytest tests for server.py — API endpoints, state logic, helper functions.
"""

import pytest
from fastapi.testclient import TestClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app, elevation_tier, is_at_risk, PERSONAS, SCENARIOS

client = TestClient(app, raise_server_exceptions=True)

ALL_PERSONAS = list(PERSONAS.keys())
ALL_SCENARIOS = list(SCENARIOS.keys())


# ── Helper unit tests ─────────────────────────────────────────────────────────

class TestElevationTier:
    def test_low(self):
        assert elevation_tier(0.0) == "low"
        assert elevation_tier(4.0) == "low"
        assert elevation_tier(5.9) == "low"

    def test_mid(self):
        assert elevation_tier(6.0) == "mid"
        assert elevation_tier(8.0) == "mid"
        assert elevation_tier(11.9) == "mid"

    def test_high(self):
        assert elevation_tier(12.0) == "high"
        assert elevation_tier(18.0) == "high"
        assert elevation_tier(100.0) == "high"


class TestIsAtRisk:
    def test_below_threshold_is_at_risk(self):
        persona = {"elevation_m": 4.0}
        scenario = {"affected_below_m": 5}
        assert is_at_risk(persona, scenario) is True

    def test_above_threshold_not_at_risk(self):
        persona = {"elevation_m": 18.0}
        scenario = {"affected_below_m": 12}
        assert is_at_risk(persona, scenario) is False

    def test_at_threshold_not_at_risk(self):
        # boundary: elevation == affected_below_m → NOT at risk (strict <)
        persona = {"elevation_m": 5.0}
        scenario = {"affected_below_m": 5}
        assert is_at_risk(persona, scenario) is False

    def test_all_clear_nobody_at_risk(self):
        scenario = SCENARIOS["all_clear"]
        for pid, persona in PERSONAS.items():
            assert is_at_risk(persona, scenario) is False


# ── Page routes ───────────────────────────────────────────────────────────────

class TestPageRoutes:
    def test_landing_200_html(self):
        r = client.get("/")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]

    def test_device_page_200(self):
        r = client.get("/device?id=persona_en_lowground")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]

    def test_admin_page_200(self):
        r = client.get("/admin")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]

    def test_landing_contains_device_links(self):
        r = client.get("/")
        body = r.text
        for pid in PERSONAS:
            assert pid in body

    def test_landing_contains_admin_link(self):
        assert "admin" in client.get("/").text.lower()


# ── /api/state ────────────────────────────────────────────────────────────────

class TestGetState:
    def test_valid_persona_200(self):
        r = client.get("/api/state?device_id=persona_en_lowground")
        assert r.status_code == 200

    def test_invalid_persona_404(self):
        r = client.get("/api/state?device_id=nonexistent")
        assert r.status_code == 404

    def test_response_schema_required_fields(self):
        r = client.get("/api/state?device_id=persona_en_lowground").json()
        for field in ("scenario", "device", "warning", "assets", "buttons", "last_state_change_id"):
            assert field in r, f"missing field: {field}"

    def test_device_block_fields(self):
        d = client.get("/api/state?device_id=persona_en_lowground").json()["device"]
        for field in ("id", "display_name", "language", "elevation_m",
                      "accessibility_mode", "at_risk", "night_mode"):
            assert field in d

    def test_warning_block_fields(self):
        w = client.get("/api/state?device_id=persona_en_lowground").json()["warning"]
        for field in ("level", "river_forecast_m", "siren_active", "ack_required"):
            assert field in w

    def test_assets_block_fields(self):
        a = client.get("/api/state?device_id=persona_en_lowground").json()["assets"]
        for field in ("headline_text", "body_text", "personalised_text",
                      "spoken_warning_audio", "siren_audio", "map_image"):
            assert field in a

    def test_all_personas_return_200(self):
        for pid in ALL_PERSONAS:
            r = client.get(f"/api/state?device_id={pid}")
            assert r.status_code == 200, f"failed for {pid}"


# ── Render mode ───────────────────────────────────────────────────────────────

class TestRenderMode:
    def test_en_persona_device_render_mode(self):
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["device"]["text_render_mode"] == "device"
        assert d["assets"]["headline_text"]["mode"] == "device"
        assert "text" in d["assets"]["headline_text"]

    def test_zh_persona_server_png_mode(self):
        d = client.get("/api/state?device_id=persona_zh_lowground").json()
        assert d["device"]["text_render_mode"] == "server_png"
        assert d["assets"]["headline_text"]["mode"] == "server_png"
        assert "url" in d["assets"]["headline_text"]
        assert d["assets"]["headline_text"]["url"].endswith(".png")

    def test_vi_persona_device_render_mode(self):
        d = client.get("/api/state?device_id=persona_vi_midground").json()
        assert d["device"]["text_render_mode"] == "device"
        assert d["assets"]["headline_text"]["mode"] == "device"


# ── At-risk logic per persona/scenario ───────────────────────────────────────

class TestAtRiskLogic:
    def _trigger(self, scenario):
        client.post("/api/admin/trigger", json={"scenario": scenario})

    def test_lowground_at_risk_minor(self):
        self._trigger("minor_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["device"]["at_risk"] is True

    def test_midground_not_at_risk_minor(self):
        self._trigger("minor_warning")
        d = client.get("/api/state?device_id=persona_vi_midground").json()
        assert d["device"]["at_risk"] is False

    def test_midground_not_at_risk_moderate_boundary(self):
        # persona_vi_midground is at exactly 8.0m; moderate_warning affects < 8m (strict)
        self._trigger("moderate_warning")
        d = client.get("/api/state?device_id=persona_vi_midground").json()
        assert d["device"]["at_risk"] is False

    def test_midground_at_risk_major(self):
        # major_warning affects < 12m, so 8m persona is at risk
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_vi_midground").json()
        assert d["device"]["at_risk"] is True

    def test_highground_not_at_risk_major(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_highground").json()
        assert d["device"]["at_risk"] is False

    def test_lowground_at_risk_major(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["device"]["at_risk"] is True

    def test_nobody_at_risk_all_clear(self):
        for pid in ALL_PERSONAS:
            d = client.get(f"/api/state?device_id={pid}").json()
            assert d["device"]["at_risk"] is False, f"{pid} should not be at risk in all_clear"


# ── Personalised text tier ────────────────────────────────────────────────────

class TestPersonalisedTextTier:
    def _trigger(self, scenario):
        client.post("/api/admin/trigger", json={"scenario": scenario})

    def test_lowground_en_gets_low_tier_text(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        text = d["assets"]["personalised_text"]["text"]
        assert "4m" in text or "EVACUATE" in text or "evacuate" in text.lower()

    def test_highground_en_gets_high_tier_text(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_highground").json()
        text = d["assets"]["personalised_text"]["text"]
        assert "18m" in text or "not at risk" in text.lower()

    def test_zh_lowground_png_url_has_tier(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_zh_lowground").json()
        url = d["assets"]["personalised_text"]["url"]
        assert "low" in url

    def test_map_url_includes_persona_id(self):
        self._trigger("minor_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert "persona_en_lowground" in d["assets"]["map_image"]["url"]

    def test_map_url_includes_scenario(self):
        self._trigger("minor_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert "minor_warning" in d["assets"]["map_image"]["url"]


# ── Night mode ────────────────────────────────────────────────────────────────

class TestNightMode:
    def _trigger(self, scenario):
        client.post("/api/admin/trigger", json={"scenario": scenario})

    def test_highground_night_mode_on_in_all_clear(self):
        d = client.get("/api/state?device_id=persona_en_highground").json()
        assert d["device"]["night_mode"] is True

    def test_highground_night_mode_on_in_minor(self):
        self._trigger("minor_warning")
        d = client.get("/api/state?device_id=persona_en_highground").json()
        assert d["device"]["night_mode"] is True

    def test_highground_night_mode_off_in_major(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_highground").json()
        assert d["device"]["night_mode"] is False

    def test_lowground_never_night_mode(self):
        for scenario in ALL_SCENARIOS:
            self._trigger(scenario)
            d = client.get("/api/state?device_id=persona_en_lowground").json()
            assert d["device"]["night_mode"] is False, f"unexpected night_mode in {scenario}"


# ── Siren / ACK ───────────────────────────────────────────────────────────────

class TestSirenAck:
    def _trigger(self, scenario):
        client.post("/api/admin/trigger", json={"scenario": scenario})

    def test_major_warning_siren_active(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["warning"]["siren_active"] is True
        assert d["warning"]["ack_required"] is True

    def test_non_major_siren_inactive(self):
        for scenario in ("all_clear", "minor_warning", "moderate_warning"):
            self._trigger(scenario)
            d = client.get("/api/state?device_id=persona_en_lowground").json()
            assert d["warning"]["siren_active"] is False, f"siren should be off in {scenario}"

    def test_ack_clears_siren_for_device(self):
        self._trigger("major_warning")
        client.post("/api/device/ack?device_id=persona_en_lowground")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["warning"]["siren_active"] is False

    def test_ack_only_affects_acking_device(self):
        self._trigger("major_warning")
        client.post("/api/device/ack?device_id=persona_en_lowground")
        d = client.get("/api/state?device_id=persona_zh_lowground").json()
        assert d["warning"]["siren_active"] is True

    def test_new_trigger_resets_acked_set(self):
        self._trigger("major_warning")
        client.post("/api/device/ack?device_id=persona_en_lowground")
        # Re-trigger same scenario → acked set cleared
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["warning"]["siren_active"] is True

    def test_ack_invalid_device_404(self):
        r = client.post("/api/device/ack?device_id=nonexistent")
        assert r.status_code == 404


# ── Admin trigger ─────────────────────────────────────────────────────────────

class TestAdminTrigger:
    def test_trigger_valid_scenario(self):
        r = client.post("/api/admin/trigger", json={"scenario": "major_warning"})
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["scenario"] == "major_warning"

    def test_trigger_invalid_scenario_400(self):
        r = client.post("/api/admin/trigger", json={"scenario": "earthquake"})
        assert r.status_code == 400

    def test_change_id_increments_on_trigger(self):
        before = client.get("/api/state?device_id=persona_en_lowground").json()["last_state_change_id"]
        client.post("/api/admin/trigger", json={"scenario": "minor_warning"})
        after = client.get("/api/state?device_id=persona_en_lowground").json()["last_state_change_id"]
        assert after == before + 1

    def test_change_id_increments_multiple_times(self):
        for i, scenario in enumerate(("minor_warning", "moderate_warning", "major_warning"), start=1):
            client.post("/api/admin/trigger", json={"scenario": scenario})
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        # started at 1, 3 triggers → change_id == 4
        assert d["last_state_change_id"] == 4

    def test_all_scenarios_trigger_successfully(self):
        for scenario in ALL_SCENARIOS:
            r = client.post("/api/admin/trigger", json={"scenario": scenario})
            assert r.status_code == 200
            assert r.json()["scenario"] == scenario

    def test_scenario_visible_in_state_after_trigger(self):
        client.post("/api/admin/trigger", json={"scenario": "moderate_warning"})
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["scenario"] == "moderate_warning"


# ── Button labels ─────────────────────────────────────────────────────────────

class TestButtonLabels:
    def _trigger(self, scenario):
        client.post("/api/admin/trigger", json={"scenario": scenario})

    def test_all_clear_left_button_empty(self):
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["buttons"]["left"] == ""

    def test_all_clear_middle_next(self):
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["buttons"]["middle"] == "NEXT"

    def test_warning_left_button_ack(self):
        for scenario in ("minor_warning", "moderate_warning"):
            self._trigger(scenario)
            d = client.get("/api/state?device_id=persona_en_lowground").json()
            assert d["buttons"]["left"] == "ACK", f"expected ACK in {scenario}"

    def test_major_siren_left_button_ack(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["buttons"]["left"] == "ACK"
        assert d["buttons"]["right"] == "REPEAT"


# ── Accessibility ─────────────────────────────────────────────────────────────

class TestAccessibility:
    def test_blind_persona_mode(self):
        d = client.get("/api/state?device_id=persona_blind_en").json()
        assert d["device"]["accessibility_mode"] == "blind"

    def test_non_blind_personas_have_none(self):
        for pid in ("persona_en_lowground", "persona_zh_lowground",
                    "persona_vi_midground", "persona_en_highground"):
            d = client.get(f"/api/state?device_id={pid}").json()
            assert d["device"]["accessibility_mode"] == "none"


# ── Asset URL structure ───────────────────────────────────────────────────────

class TestAssetUrls:
    def _trigger(self, scenario):
        client.post("/api/admin/trigger", json={"scenario": scenario})

    def test_siren_url_present(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        assert d["assets"]["siren_audio"]["url"] == "/assets/audio/siren.mp3"

    def test_audio_url_matches_language(self):
        self._trigger("major_warning")
        d_en = client.get("/api/state?device_id=persona_en_lowground").json()
        d_zh = client.get("/api/state?device_id=persona_zh_lowground").json()
        assert "/en/" in d_en["assets"]["spoken_warning_audio"]["url"]
        assert "/zh/" in d_zh["assets"]["spoken_warning_audio"]["url"]

    def test_text_png_url_matches_language_zh(self):
        self._trigger("major_warning")
        d = client.get("/api/state?device_id=persona_zh_lowground").json()
        assert "/zh/" in d["assets"]["headline_text"]["url"]

    def test_button_audio_assets_present(self):
        d = client.get("/api/state?device_id=persona_en_lowground").json()
        for key in ("button_ack_audio", "button_next_audio", "button_repeat_audio"):
            assert key in d["assets"]
            assert d["assets"][key]["url"].endswith(".mp3")
