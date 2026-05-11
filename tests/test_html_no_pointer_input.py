"""
Constraint 8: Three buttons only — no touch/click on canvas.
The real device has no touchscreen. click/touch listeners on the canvas
would imply a capability that doesn't exist on hardware.
"""

import re
from pathlib import Path

BASE = Path(__file__).parent.parent

FORBIDDEN_CANVAS_EVENTS = [
    "click", "mousedown", "mouseup",
    "touchstart", "touchend", "pointerdown",
]
REQUIRED_KEY_CODES = ["1", "2", "3"]
REQUIRED_DEBUG_KEY = "d"


def _js() -> str:
    return (BASE / "static" / "device.js").read_text()


def test_no_functional_click_handler_on_canvas():
    js = _js()
    # A defensive click listener that only calls addDebug/console.log is permitted
    # (constraint 8 explicitly allows: "a click on the canvas logs WARN: ...").
    # Reject only handlers that do something functional (state change, navigation, etc.).
    for event in ("mousedown", "mouseup"):
        pattern_addevent = rf'canvas\.addEventListener\s*\(\s*[\'\"]{event}[\'\"]'
        pattern_onevent  = rf'canvas\.on{event}\s*='
        assert not re.search(pattern_addevent, js), \
            f"canvas has addEventListener('{event}') — canvas has no {event} on hardware"
        assert not re.search(pattern_onevent, js), \
            f"canvas.on{event} set — canvas has no {event} on hardware"
    # For 'click': allowed only if the handler body contains only logging (addDebug/console)
    click_match = re.search(r"canvas\.addEventListener\s*\(\s*['\"]click['\"].*?\)\s*;", js, re.DOTALL)
    if click_match:
        handler = click_match.group(0)
        # Must be a warn-only / log-only handler
        assert "addDebug" in handler or "console" in handler, \
            "canvas click handler does something beyond logging — must be warn-only"
        # Must not call pressButton, fetch, or navigate
        for forbidden in ("pressButton", "fetch(", "location.", "navigate"):
            assert forbidden not in handler, \
                f"canvas click handler calls '{forbidden}' — must be warn-only log"


def test_no_touch_handler_on_canvas():
    js = _js()
    for event in ("touchstart", "touchend", "pointerdown"):
        pattern = rf'canvas\.addEventListener\s*\(\s*[\'\"]{event}[\'\"]'
        assert not re.search(pattern, js), \
            f"canvas has addEventListener('{event}') — device has no touchscreen"


def test_keydown_listener_exists():
    js = _js()
    assert "keydown" in js, \
        "device.js must have a keydown listener for physical button emulation"


def test_key_1_handled():
    js = _js()
    assert '"1"' in js or "'1'" in js, \
        "Key '1' (left button / ACK) not handled in device.js"


def test_key_2_handled():
    js = _js()
    assert '"2"' in js or "'2'" in js, \
        "Key '2' (middle button / NEXT) not handled in device.js"


def test_key_3_handled():
    js = _js()
    assert '"3"' in js or "'3'" in js, \
        "Key '3' (right button / REPEAT) not handled in device.js"


def test_key_d_handled():
    js = _js()
    assert '"d"' in js or "'d'" in js or '"D"' in js or "'D'" in js, \
        "Key 'd'/'D' (debug overlay toggle) not handled in device.js"


def test_button_row_click_handlers_are_on_buttons_not_canvas():
    js = _js()
    # btn-left/btn-mid/btn-right click handlers are acceptable
    assert 'btn-left' in js or 'btn-mid' in js, \
        "Expected click handlers on hw-button elements (btn-left, btn-mid, btn-right)"


def test_canvas_has_no_inline_onclick_in_html():
    html = (BASE / "static" / "device.html").read_text()
    # Find canvas element and check no onclick attribute
    canvas_match = re.search(r'<canvas[^>]*>', html)
    assert canvas_match, "No canvas element found in device.html"
    canvas_tag = canvas_match.group(0)
    assert "onclick" not in canvas_tag, \
        "canvas element has inline onclick — must not handle click events"
