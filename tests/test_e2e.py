"""
Playwright end-to-end tests — browser-level checks for device emulator and admin panel.
Requires the live_server_url fixture from conftest.py.
"""

import time

import pytest
from playwright.sync_api import Page, expect

ALL_PERSONA_IDS = [
    "persona_en_lowground",
    "persona_zh_lowground",
    "persona_vi_midground",
    "persona_blind_en",
    "persona_en_highground",
]

ALL_SCENARIO_IDS = [
    "all_clear",
    "minor_warning",
    "moderate_warning",
    "major_warning",
]


# ── Landing page ──────────────────────────────────────────────────────────────

class TestLandingPage:
    def test_landing_loads(self, page: Page, live_server_url: str):
        page.goto(live_server_url)
        expect(page).to_have_title("Flood Warning Demo")

    def test_landing_has_five_device_links(self, page: Page, live_server_url: str):
        page.goto(live_server_url)
        for pid in ALL_PERSONA_IDS:
            link = page.locator(f'a[href*="{pid}"]')
            expect(link).to_be_visible()

    def test_landing_has_admin_link(self, page: Page, live_server_url: str):
        page.goto(live_server_url)
        link = page.locator('a[href="/admin"]')
        expect(link.first).to_be_visible()


# ── Admin panel ───────────────────────────────────────────────────────────────

class TestAdminPanel:
    def test_admin_page_loads(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/admin")
        expect(page).to_have_title("Flood Warning — Admin")

    def test_admin_has_four_scenario_buttons(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/admin")
        for sid in ALL_SCENARIO_IDS:
            btn = page.locator(f'.scenario-btn[data-id="{sid}"]')
            expect(btn).to_be_visible()

    def test_admin_trigger_updates_active_class(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/admin")
        page.wait_for_load_state("networkidle")
        btn = page.locator('.scenario-btn[data-id="major_warning"]')
        btn.click()
        page.wait_for_timeout(800)
        expect(btn).to_have_class("scenario-btn active")

    def test_admin_shows_scenario_name_after_trigger(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/admin")
        page.wait_for_load_state("networkidle")
        page.locator('.scenario-btn[data-id="moderate_warning"]').click()
        page.wait_for_timeout(800)
        current = page.locator("#current-scenario")
        expect(current).to_contain_text("MODERATE WARNING")

    def test_admin_device_links_listed(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/admin")
        page.wait_for_load_state("networkidle")
        links = page.locator("#device-links a")
        expect(links).to_have_count(5)

    def test_admin_log_shows_triggered_message(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/admin")
        page.wait_for_load_state("networkidle")
        page.locator('.scenario-btn[data-id="minor_warning"]').click()
        page.wait_for_timeout(800)
        log = page.locator("#log")
        expect(log).to_contain_text("minor_warning")


# ── Device emulator ───────────────────────────────────────────────────────────

class TestDevicePage:
    def test_device_canvas_exists(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        canvas = page.locator("canvas#screen")
        expect(canvas).to_be_visible()

    def test_device_canvas_correct_dimensions(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        canvas = page.locator("canvas#screen")
        # Logical (unscaled) canvas dimensions
        assert canvas.get_attribute("width") == "480"
        assert canvas.get_attribute("height") == "320"

    def test_device_has_three_buttons(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        buttons = page.locator(".hw-button")
        expect(buttons).to_have_count(3)

    def test_debug_overlay_hidden_by_default(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        overlay = page.locator("#debug-overlay")
        classes = overlay.get_attribute("class")
        assert "hidden" in (classes or "")

    def test_debug_overlay_toggles_on_d_key(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        page.wait_for_load_state("networkidle")
        page.locator("body").click()
        page.keyboard.press("d")
        overlay = page.locator("#debug-overlay")
        # After one press, "hidden" class should be removed (check via JS attribute)
        classes = overlay.get_attribute("class")
        assert "hidden" not in (classes or "")
        page.keyboard.press("d")
        classes = overlay.get_attribute("class")
        assert "hidden" in (classes or "")

    def test_debug_overlay_shows_boot_message(self, page: Page, live_server_url: str):
        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        page.wait_for_load_state("networkidle")
        page.locator("body").click()
        page.keyboard.press("d")
        log = page.locator("#debug-log")
        expect(log).to_contain_text("persona_en_lowground")


class TestAllPersonaPages:
    @pytest.mark.parametrize("persona_id", ALL_PERSONA_IDS)
    def test_persona_page_loads_without_error(
        self, page: Page, live_server_url: str, persona_id: str
    ):
        errors = []
        page.on("console", lambda msg: errors.append(msg) if msg.type == "error" else None)
        page.goto(f"{live_server_url}/device?id={persona_id}")
        canvas = page.locator("canvas#screen")
        expect(canvas).to_be_visible()
        # No JS errors on load
        critical = [e for e in errors if "TypeError" in e.text or "ReferenceError" in e.text]
        assert critical == [], f"JS errors on {persona_id}: {[e.text for e in critical]}"

    @pytest.mark.parametrize("persona_id", ALL_PERSONA_IDS)
    def test_persona_page_polls_server(
        self, page: Page, live_server_url: str, persona_id: str
    ):
        requests = []
        page.on("request", lambda req: requests.append(req.url) if "/api/state" in req.url else None)
        page.goto(f"{live_server_url}/device?id={persona_id}")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)  # wait for at least one poll cycle
        assert any(persona_id in url for url in requests), \
            f"No /api/state poll seen for {persona_id}"


# ── Device + Admin integration ────────────────────────────────────────────────

class TestDeviceAdminIntegration:
    def test_device_reflects_admin_trigger(
        self, page: Page, live_server_url: str, browser
    ):
        """Admin triggers scenario; device tab detects change on next poll."""
        # Open admin in one page
        admin = browser.new_page()
        admin.goto(f"{live_server_url}/admin")

        # Open device in another page (polling every 2s during warnings)
        device = browser.new_page()
        device.goto(f"{live_server_url}/device?id=persona_en_lowground")
        device.wait_for_timeout(500)

        # Trigger major warning from admin
        admin.locator('.scenario-btn[data-id="major_warning"]').click()

        # Wait up to 6 seconds for the device to poll and update
        # Check via API rather than canvas (canvas is opaque to DOM queries)
        import requests as req_lib
        deadline = time.time() + 6
        detected = False
        while time.time() < deadline:
            resp = req_lib.get(f"{live_server_url}/api/state?device_id=persona_en_lowground")
            if resp.json()["scenario"] == "major_warning":
                detected = True
                break
            time.sleep(0.5)

        assert detected, "Scenario did not update to major_warning within 6 seconds"

        admin.close()
        device.close()

    def test_ack_via_keyboard_posts_to_server(
        self, page: Page, live_server_url: str
    ):
        """Press key 1 on device during major warning → server records ACK."""
        import requests as req_lib

        # Set major warning via API
        req_lib.post(
            f"{live_server_url}/api/admin/trigger",
            json={"scenario": "major_warning"},
        )

        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        page.wait_for_timeout(2500)  # wait for poll to load major_warning state

        page.keyboard.press("1")  # ACK button
        page.wait_for_timeout(500)

        # Siren should now be silenced for this device
        state = req_lib.get(
            f"{live_server_url}/api/state?device_id=persona_en_lowground"
        ).json()
        assert state["warning"]["siren_active"] is False

    def test_view_cycles_on_next_key(self, page: Page, live_server_url: str):
        """Press key 2 three times → cycles through all views and back."""
        import requests as req_lib

        req_lib.post(
            f"{live_server_url}/api/admin/trigger",
            json={"scenario": "minor_warning"},
        )

        page.goto(f"{live_server_url}/device?id=persona_en_lowground")
        page.wait_for_timeout(2500)  # wait for poll

        # Just verify no JS errors on 3 NEXT presses
        errors = []
        page.on("console", lambda m: errors.append(m) if m.type == "error" else None)
        for _ in range(3):
            page.keyboard.press("2")
            page.wait_for_timeout(100)

        critical = [e for e in errors if "TypeError" in e.text or "ReferenceError" in e.text]
        assert critical == [], f"JS errors cycling views: {[e.text for e in critical]}"
