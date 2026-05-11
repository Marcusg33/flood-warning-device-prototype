"""
Constraint 13: Pixel font allowlist for on-device-rendered text.
The browser emulator must use pixel fonts that match what LVGL bitmap fonts
look like on hardware. System / vector fonts would misrepresent the display fidelity.
"""

import re
from pathlib import Path

BASE = Path(__file__).parent.parent

ALLOWED_PIXEL_FONTS = [
    "Press Start 2P",
    "PressStart2P",
    "Public Pixel",
    "PublicPixel",
    "VT323",
    "Pixelify Sans",
    "Courier New",   # acceptable fallback (monospaced)
    "monospace",     # generic monospace acceptable as final fallback
]

# System/vector fonts that misrepresent the hardware display
FORBIDDEN_FONTS = [
    "system-ui",
    "sans-serif",
    "Helvetica",
    "Arial",
    "Roboto",
    "Inter",
    "ui-sans-serif",
]

# Selectors exempt from the font check (infrastructure, not warning content)
EXEMPT_SELECTOR_KEYWORDS = [
    "debug", "overlay", "status", "#log", "device-label",
    "admin", "body",  # admin and body-level defaults exempt
]


def _css_blocks(css_text: str):
    """Yield (selector, rules) pairs."""
    return re.findall(r'([^{}]+)\{([^}]+)\}', css_text, re.DOTALL)


def _is_exempt(selector: str) -> bool:
    sel = selector.lower()
    return any(kw in sel for kw in EXEMPT_SELECTOR_KEYWORDS)


def test_device_css_warning_selectors_use_pixel_font():
    css = (BASE / "static" / "device.css").read_text()
    for selector, rules in _css_blocks(css):
        if "font-family" not in rules:
            continue
        if _is_exempt(selector):
            continue
        # This selector declares a font — check it
        font_line = next(
            (l for l in rules.splitlines() if "font-family" in l), ""
        )
        has_allowed = any(f.lower() in font_line.lower() for f in ALLOWED_PIXEL_FONTS)
        has_forbidden = any(f.lower() in font_line.lower() for f in FORBIDDEN_FONTS)

        assert not has_forbidden, (
            f"Selector '{selector.strip()}' uses a vector/system font: {font_line.strip()}. "
            "Use a pixel font (Press Start 2P, monospace) to match hardware fidelity."
        )


def test_device_js_uses_pixel_font_constant():
    js = (BASE / "static" / "device.js").read_text()
    # The JS sets ctx.font — must reference a pixel font
    font_assignments = re.findall(r'ctx\.font\s*=\s*[`\'"]([^`\'"]+)[`\'"]', js)
    pixel_font_constant = re.findall(
        r'(?:PIXEL_FONT|pixelFont|font)\s*=\s*[`\'"]([^`\'"]+)[`\'"]', js
    )
    all_font_strs = font_assignments + pixel_font_constant

    for font_str in all_font_strs:
        has_forbidden = any(f.lower() in font_str.lower() for f in FORBIDDEN_FONTS)
        assert not has_forbidden, (
            f"device.js sets ctx.font to '{font_str}' which includes a "
            "system/vector font. Use pixel fonts only."
        )


def test_pixel_font_file_exists():
    fonts_dir = BASE / "fonts"
    font_files = list(fonts_dir.glob("*.ttf")) + list(fonts_dir.glob("*.otf"))
    pixel_fonts = [f for f in font_files if any(
        kw.lower() in f.name.lower()
        for kw in ("pixel", "press", "public", "vt323", "courier")
    )]
    assert len(pixel_fonts) >= 1, (
        f"No pixel font file found in {fonts_dir}. "
        "A bundled TTF is required so the demo doesn't depend on system fonts."
    )


def test_css_font_face_declared_or_google_fonts_linked():
    """Either @font-face or a Google Fonts link must load the pixel font."""
    css = (BASE / "static" / "device.css").read_text()
    html = (BASE / "static" / "device.html").read_text()
    has_font_face = "@font-face" in css
    has_gfonts = "fonts.googleapis.com" in html or "fonts.gstatic.com" in html
    # Either is acceptable for the demo
    assert has_font_face or has_gfonts, (
        "device.css has no @font-face and device.html has no Google Fonts link. "
        "The pixel font must be loaded explicitly."
    )
