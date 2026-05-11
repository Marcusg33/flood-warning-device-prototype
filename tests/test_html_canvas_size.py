"""
Constraint 1: Display buffer is exactly 480×320.
The canvas buffer must match the real ILI9488 panel — CSS scaling is fine, buffer resizing is not.
"""

import re
from pathlib import Path

BASE = Path(__file__).parent.parent


def _device_html() -> str:
    return (BASE / "static" / "device.html").read_text()


def _device_js() -> str:
    return (BASE / "static" / "device.js").read_text()


def test_canvas_width_attribute_is_480():
    html = _device_html()
    assert 'width="480"' in html, "canvas width attribute must be exactly 480"


def test_canvas_height_attribute_is_320():
    html = _device_html()
    assert 'height="320"' in html, "canvas height attribute must be exactly 320"


def test_js_does_not_reassign_canvas_width():
    js = _device_js()
    # Reject any assignment to canvas.width other than the attributes set in HTML
    matches = re.findall(r'canvas\.width\s*=\s*(\d+)', js)
    for val in matches:
        assert int(val) == 480, f"canvas.width reassigned to {val} (must stay 480)"


def test_js_does_not_reassign_canvas_height():
    js = _device_js()
    matches = re.findall(r'canvas\.height\s*=\s*(\d+)', js)
    for val in matches:
        assert int(val) == 320, f"canvas.height reassigned to {val} (must stay 320)"


def test_js_no_inflating_context_scale():
    js = _device_js()
    # ctx.scale(x, y) with x or y > 1 would inflate drawing beyond 480×320
    matches = re.findall(r'ctx\.scale\s*\(\s*([\d.]+)\s*,\s*([\d.]+)\s*\)', js)
    for sx, sy in matches:
        assert float(sx) == 1.0 and float(sy) == 1.0, \
            f"ctx.scale({sx},{sy}) inflates the drawing buffer beyond 480×320"


def test_canvas_css_uses_pixelated_rendering():
    css = (BASE / "static" / "device.css").read_text()
    assert "pixelated" in css, \
        "CSS must use image-rendering: pixelated so the 2× scale is honest about pixel count"


def test_canvas_css_width_is_double():
    css = (BASE / "static" / "device.css").read_text()
    # Canvas displayed at 2× (960px wide)
    assert "960px" in css, "canvas CSS width should be 960px (2× the 480px buffer)"
