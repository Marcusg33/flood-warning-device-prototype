"""
Constraint 4: Per-asset class size budgets.
Individual assets must fit comfortably in flash and decode quickly.
"""

from pathlib import Path

import pytest

BASE = Path(__file__).parent.parent
ASSETS = BASE / "assets"

BUDGETS = {
    "text_png":  30_000,   # text PNGs: headline + body + personalised
    "map_png":   50_000,   # per-scenario per-persona map images
    "tts_mp3":   80_000,   # spoken warning audio per language
    "siren_mp3": 30_000,   # siren loop
    "icon_png":   5_000,   # UI icons
}


def _files(subpath: str, ext: str):
    return list((ASSETS / subpath).rglob(f"*{ext}"))


# ── Text PNGs ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("png", _files("text", ".png"), ids=lambda p: p.name)
def test_text_png_size(png: Path):
    size = png.stat().st_size
    assert size <= BUDGETS["text_png"], (
        f"{png.relative_to(BASE)}: {size:,} bytes > {BUDGETS['text_png']:,} byte limit"
    )


# ── Map PNGs ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("png", _files("maps", ".png"), ids=lambda p: p.name)
def test_map_png_size(png: Path):
    size = png.stat().st_size
    assert size <= BUDGETS["map_png"], (
        f"{png.relative_to(BASE)}: {size:,} bytes > {BUDGETS['map_png']:,} byte limit"
    )


# ── TTS MP3s ──────────────────────────────────────────────────────────────────

def _tts_mp3s():
    """Language-specific warning MP3s only (not siren/buttons)."""
    for lang in ("en", "zh", "vi"):
        yield from (ASSETS / "audio" / lang).glob("*.mp3")


@pytest.mark.parametrize("mp3", list(_tts_mp3s()), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_tts_mp3_size(mp3: Path):
    size = mp3.stat().st_size
    assert size <= BUDGETS["tts_mp3"], (
        f"{mp3.relative_to(BASE)}: {size:,} bytes > {BUDGETS['tts_mp3']:,} byte limit"
    )


# ── Siren ─────────────────────────────────────────────────────────────────────

def test_siren_mp3_size():
    path = ASSETS / "audio" / "siren.mp3"
    assert path.exists(), "siren.mp3 not found"
    size = path.stat().st_size
    assert size <= BUDGETS["siren_mp3"], (
        f"siren.mp3: {size:,} bytes > {BUDGETS['siren_mp3']:,} byte limit"
    )


# ── Icons ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("icon", _files("icons", ".png"), ids=lambda p: p.name)
def test_icon_png_size(icon: Path):
    size = icon.stat().st_size
    assert size <= BUDGETS["icon_png"], (
        f"{icon.relative_to(BASE)}: {size:,} bytes > {BUDGETS['icon_png']:,} byte limit"
    )


# ── Summary ───────────────────────────────────────────────────────────────────

def test_all_expected_asset_dirs_exist():
    for d in ("text/en", "text/zh", "text/vi", "audio/en", "audio/zh", "audio/vi", "maps", "icons"):
        assert (ASSETS / d).is_dir(), f"Missing asset directory: assets/{d}"


def test_all_expected_scenarios_have_assets():
    from pathlib import Path
    import json
    with open(BASE / "scenarios.json") as f:
        scenarios = json.load(f)
    with open(BASE / "personas.json") as f:
        personas = json.load(f)
    for sid in scenarios:
        if sid == "all_clear":
            continue
        for lang in ("en", "zh", "vi"):
            mp3 = ASSETS / "audio" / lang / f"{sid}_warning.mp3"
            assert mp3.exists(), f"Missing TTS: {mp3.relative_to(BASE)}"
        for pid in personas:
            map_png = ASSETS / "maps" / f"{sid}_{pid}.png"
            assert map_png.exists(), f"Missing map: {map_png.relative_to(BASE)}"
