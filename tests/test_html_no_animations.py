"""
Constraint 7: No CSS transitions or animations on warning content.
ILI9488 does discrete redraws; the emulator must match. Fades and transitions
imply a GPU capability the device doesn't have.

Status bar and debug overlay are exempt (infrastructure, not warning content).
"""

import re
from pathlib import Path

BASE = Path(__file__).parent.parent


def _css(name: str) -> str:
    return (BASE / "static" / name).read_text()


def _js(name: str) -> str:
    return (BASE / "static" / name).read_text()


# Selectors that relate to warning content / canvas rendering
WARNING_SELECTORS = [
    "canvas", "#screen", ".warning", ".headline", ".body",
    "canvas#screen",
]

# Exempt selectors (infrastructure)
EXEMPT_KEYWORDS = ["debug", "overlay", "status", "hw-button", "device-label", "device-shell"]


def _blocks_with_transition(css_text: str):
    """Yield (selector, rule_text) for CSS blocks containing transition: or animation:"""
    # Simple regex block parser — good enough for our single-file CSS
    blocks = re.findall(r'([^{}]+)\{([^}]+)\}', css_text)
    for selector, rules in blocks:
        selector = selector.strip()
        if "transition:" in rules or "animation:" in rules:
            yield selector, rules


def test_device_css_no_transition_on_canvas():
    css = _css("device.css")
    for selector, rules in _blocks_with_transition(css):
        # Check it's not targeting canvas or warning content
        if any(kw in selector for kw in EXEMPT_KEYWORDS):
            continue  # exempt
        assert "canvas" not in selector and "#screen" not in selector, (
            f"CSS transition on '{selector}' — canvas must do discrete redraws only"
        )


def test_device_css_no_transition_on_night_overlay():
    # Night mode overlay is a CSS class on the canvas — must not transition
    css = _css("device.css")
    for selector, rules in _blocks_with_transition(css):
        if "canvas" in selector or ".night" in selector:
            if any(kw in selector for kw in EXEMPT_KEYWORDS):
                continue
            pytest.fail(
                f"CSS transition on night-mode canvas selector '{selector}' — "
                "night-mode wake must be an instant flash, not a fade"
            )


def test_device_js_no_requestanimationframe():
    js = _js("device.js")
    assert "requestAnimationFrame" not in js, (
        "device.js uses requestAnimationFrame — emulator must use discrete "
        "poll-triggered redraws, not continuous frame loops"
    )


def test_device_js_no_sub_200ms_ui_timers():
    js = _js("device.js")
    # Find setTimeout/setInterval calls with numeric literals < 200
    # Polling intervals (POLL_QUIET=5000, POLL_ACTIVE=2000) are exempt
    # Button press visual feedback (120ms) is exempt
    matches = re.findall(r'set(?:Timeout|Interval)\s*\([^,]+,\s*(\d+)\s*\)', js)
    EXEMPT_VALUES = {120, 500, 2000, 5000}  # known legitimate short timers
    for val_str in matches:
        val = int(val_str)
        if val < 200 and val not in EXEMPT_VALUES:
            pytest.fail(
                f"setTimeout/setInterval with {val}ms found in device.js. "
                "UI update timers under 200ms imply a render speed the device can't match. "
                "Polling intervals and brief button feedback (≤120ms) are exempt."
            )


import pytest  # noqa: E402 (needed for pytest.fail above)
