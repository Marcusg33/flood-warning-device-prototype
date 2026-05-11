"""
Constraint 10: Audio format constraints for ESP32 helix-mp3 compatibility.
Every MP3 must be: sample rate ≤ 16kHz, mono (1 channel), bitrate ≤ 48kbps.
"""

from pathlib import Path

import pytest
from mutagen.mp3 import MP3

BASE = Path(__file__).parent.parent
ASSETS = BASE / "assets"

MAX_SAMPLE_RATE = 16_000
MAX_CHANNELS    = 1
MAX_BITRATE_BPS = 48_000  # mutagen returns bits/second


def all_mp3s():
    return list(ASSETS.rglob("*.mp3"))


@pytest.mark.parametrize("mp3_path", all_mp3s(), ids=lambda p: str(p.relative_to(BASE)))
def test_mp3_sample_rate(mp3_path: Path):
    audio = MP3(mp3_path)
    rate = audio.info.sample_rate
    assert rate <= MAX_SAMPLE_RATE, (
        f"{mp3_path.relative_to(BASE)}: sample rate {rate}Hz > {MAX_SAMPLE_RATE}Hz limit. "
        "ESP32 helix-mp3 is optimised for 16kHz; higher rates use more CPU and RAM."
    )


@pytest.mark.parametrize("mp3_path", all_mp3s(), ids=lambda p: str(p.relative_to(BASE)))
def test_mp3_mono(mp3_path: Path):
    audio = MP3(mp3_path)
    channels = audio.info.channels
    assert channels == MAX_CHANNELS, (
        f"{mp3_path.relative_to(BASE)}: {channels} channels (must be mono). "
        "Stereo doubles the decode buffer requirement."
    )


@pytest.mark.parametrize("mp3_path", all_mp3s(), ids=lambda p: str(p.relative_to(BASE)))
def test_mp3_bitrate(mp3_path: Path):
    audio = MP3(mp3_path)
    bitrate = audio.info.bitrate
    assert bitrate <= MAX_BITRATE_BPS, (
        f"{mp3_path.relative_to(BASE)}: bitrate {bitrate//1000}kbps > "
        f"{MAX_BITRATE_BPS//1000}kbps limit. "
        "Higher bitrate increases file size and flash wear."
    )


@pytest.mark.parametrize("mp3_path", all_mp3s(), ids=lambda p: str(p.relative_to(BASE)))
def test_mp3_is_parseable(mp3_path: Path):
    try:
        audio = MP3(mp3_path)
        assert audio.info.length > 0, f"{mp3_path.name}: zero-length audio"
    except Exception as e:
        pytest.fail(f"{mp3_path.relative_to(BASE)}: failed to parse as MP3 — {e}")


def test_all_languages_have_warning_audio():
    for lang in ("en", "zh", "vi"):
        for scenario in ("minor_warning", "moderate_warning", "major_warning"):
            path = ASSETS / "audio" / lang / f"{scenario}_warning.mp3"
            assert path.exists(), f"Missing: {path.relative_to(BASE)}"


def test_siren_and_buttons_exist():
    for name in ("siren", "button_ack", "button_next", "button_repeat"):
        path = ASSETS / "audio" / f"{name}.mp3"
        assert path.exists(), f"Missing: {path.relative_to(BASE)}"
