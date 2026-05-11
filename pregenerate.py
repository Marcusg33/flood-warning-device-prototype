"""
Pre-generation script — run ONCE before demo, outputs committed to repo.
Usage: python pregenerate.py
       python pregenerate.py --skip-audio   (if no internet / edge-tts unavailable)

Generates:
  assets/text/<lang>/<scenario>_<key>.png
  assets/maps/<scenario>_<persona_id>.png
  assets/icons/*.png
  assets/audio/<lang>/<scenario>_warning.mp3  (requires edge-tts + internet)
  assets/audio/siren.mp3                      (synthesised beep, no internet needed)
  assets/audio/button_*.mp3                   (synthesised tones, no internet needed)
"""

import argparse
import asyncio
import json
import math
import struct
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).parent
ASSETS = BASE / "assets"
FONTS_DIR = BASE / "fonts"

# ── Font loading ──────────────────────────────────────────────────────────────

def load_font(name, size):
    path = FONTS_DIR / name
    if path.exists():
        try:
            return ImageFont.truetype(str(path), size)
        except Exception:
            pass
    return ImageFont.load_default()

def get_font(lang, size):
    if lang == "zh":
        return load_font("NotoSansSC-Regular.otf", size)
    return load_font("PublicPixel.ttf", size) or load_font("PressStart2P.ttf", size)

# ── Palette ───────────────────────────────────────────────────────────────────

BG_COLOURS = {
    "all_clear":        (0, 170, 0),
    "minor_warning":    (255, 221, 0),
    "moderate_warning": (255, 136, 0),
    "major_warning":    (255, 0, 0),
}
FG_COLOURS = {
    "all_clear":        (0, 0, 0),
    "minor_warning":    (0, 0, 0),
    "moderate_warning": (255, 255, 255),
    "major_warning":    (255, 255, 255),
}

# ── Text PNG generation ───────────────────────────────────────────────────────

def make_text_png(text, out_path, width, height, bg, fg, font, padding=4):
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    # Word-wrap
    words = text.split()
    lines = []
    line = ""
    for word in words:
        test = (line + " " + word).strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] > width - padding * 2 and line:
            lines.append(line)
            line = word
        else:
            line = test
    if line:
        lines.append(line)

    line_h = draw.textbbox((0, 0), "Ag", font=font)[3] + 3
    y = padding
    for ln in lines:
        if y + line_h > height - padding:
            break
        draw.text((padding, y), ln, font=font, fill=fg)
        y += line_h

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path))
    print(f"  PNG  {out_path.relative_to(BASE)}")


def generate_text_assets():
    with open(BASE / "scenarios.json") as f:
        scenarios = json.load(f)
    with open(BASE / "personas.json") as f:
        personas = json.load(f)

    tiers = ["low", "mid", "high"]

    for scenario_id, scenario in scenarios.items():
        bg = BG_COLOURS.get(scenario_id, (50, 50, 50))
        fg = FG_COLOURS.get(scenario_id, (255, 255, 255))

        for lang, texts in scenario["text"].items():
            font_headline = get_font(lang, 16)
            font_body     = get_font(lang, 13)

            # Headline: 480×48
            out = ASSETS / "text" / lang / f"{scenario_id}_headline.png"
            make_text_png(texts["headline"], out, 480, 48, bg, fg, font_headline, padding=8)

            # Body: 480×76
            out = ASSETS / "text" / lang / f"{scenario_id}_body.png"
            make_text_png(texts["body"], out, 480, 76, (30, 30, 30), (240, 240, 240), font_body)

            # Personalised variants
            for tier in tiers:
                out = ASSETS / "text" / lang / f"{scenario_id}_personalised_{tier}.png"
                make_text_png(
                    texts["personalised"][tier], out, 480, 76,
                    (20, 20, 40), (0, 200, 200), font_body
                )


# ── Map PNG generation ────────────────────────────────────────────────────────

PERSONA_POSITIONS = {
    "persona_en_lowground":  (200, 120),
    "persona_zh_lowground":  (220, 130),
    "persona_vi_midground":  (280, 100),
    "persona_blind_en":      (200, 120),
    "persona_en_highground": (350, 80),
}

INUNDATION_RADII = {
    "all_clear":        0,
    "minor_warning":    60,
    "moderate_warning": 100,
    "major_warning":    150,
}

INUNDATION_COLOURS = {
    "minor_warning":    (170, 204, 255, 128),
    "moderate_warning": (85, 153, 255, 150),
    "major_warning":    (0, 51, 204, 180),
}


def generate_map(scenario_id, persona_id, out_path):
    W, H = 480, 180
    img = Image.new("RGB", (W, H), (10, 26, 58))
    draw = ImageDraw.Draw(img, "RGBA")

    # River (ellipse across width)
    draw.ellipse([20, 70, 460, 130], fill=(34, 85, 170))

    # Inundation zone
    radius = INUNDATION_RADII.get(scenario_id, 0)
    if radius > 0:
        col = INUNDATION_COLOURS.get(scenario_id, (100, 100, 255, 100))
        draw.ellipse(
            [240 - radius, 90 - radius // 2, 240 + radius, 90 + radius // 2],
            fill=col
        )

    # Property marker
    px, py = PERSONA_POSITIONS.get(persona_id, (240, 100))
    draw.rectangle([px - 6, py - 6, px + 6, py + 6], fill=(255, 221, 0), outline=(0, 0, 0))

    # Labels
    try:
        font_sm = get_font("en", 10)
        font_xs = get_font("en", 8)
        draw_rgb = ImageDraw.Draw(img)
        draw_rgb.text((W // 2 - 60, 4), "MARIBYRNONG RIVER", font=font_sm, fill=(200, 200, 255))
        draw_rgb.text((px - 20, py + 10), "YOUR PROPERTY", font=font_xs, fill=(255, 221, 0))
        if radius > 0:
            draw_rgb.text((10, H - 16), f"Flood zone: {scenario_id.replace('_', ' ').upper()}", font=font_xs, fill=(150, 180, 255))
    except Exception:
        pass

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path))
    print(f"  MAP  {out_path.relative_to(BASE)}")


def generate_maps():
    with open(BASE / "scenarios.json") as f:
        scenarios = json.load(f)
    with open(BASE / "personas.json") as f:
        personas = json.load(f)
    for scenario_id in scenarios:
        for persona_id in personas:
            out = ASSETS / "maps" / f"{scenario_id}_{persona_id}.png"
            generate_map(scenario_id, persona_id, out)


# ── Icon generation ───────────────────────────────────────────────────────────

def generate_icons():
    icons_dir = ASSETS / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)

    # Warning triangle
    img = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.polygon([(24, 2), (46, 44), (2, 44)], fill=(255, 200, 0), outline=(0, 0, 0))
    draw.text((20, 18), "!", fill=(0, 0, 0), font=ImageFont.load_default())
    img.save(str(icons_dir / "warning.png"))

    # Water drop
    img = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([10, 18, 38, 44], fill=(0, 100, 220))
    draw.polygon([(24, 4), (10, 24), (38, 24)], fill=(0, 100, 220))
    img.save(str(icons_dir / "water.png"))

    # Check (all clear)
    img = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([2, 2, 46, 46], fill=(0, 180, 0))
    draw.line([(12, 24), (22, 34), (38, 14)], fill=(255, 255, 255), width=4)
    img.save(str(icons_dir / "check.png"))

    print("  ICONS generated")


# ── Audio generation ──────────────────────────────────────────────────────────

def write_wav(path, samples, rate=16000):
    """Write raw PCM samples (list of ints -32768..32767) as mono 16-bit WAV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def sine_samples(freq, duration_s, rate=16000, amplitude=20000, fade_ms=20):
    n = int(rate * duration_s)
    fade_n = int(rate * fade_ms / 1000)
    samples = []
    for i in range(n):
        s = int(amplitude * math.sin(2 * math.pi * freq * i / rate))
        # fade in/out
        if i < fade_n:
            s = int(s * i / fade_n)
        elif i > n - fade_n:
            s = int(s * (n - i) / fade_n)
        samples.append(s)
    return samples


def generate_siren_wav():
    """Two-tone wail, 3 seconds."""
    rate = 16000
    samples = []
    wail_period = 0.5  # seconds per half-wail
    total = 3.0
    t = 0
    step = 1 / rate
    for i in range(int(total * rate)):
        t = i / rate
        # Frequency sweeps 600–1200 Hz
        phase_in_wail = (t % wail_period) / wail_period
        freq = 600 + 600 * abs(2 * phase_in_wail - 1)
        sample = int(25000 * math.sin(2 * math.pi * freq * t))
        samples.append(max(-32768, min(32767, sample)))
    out = ASSETS / "audio" / "siren.wav"
    write_wav(out, samples, rate)
    print(f"  WAV  {out.relative_to(BASE)}")
    return out


def generate_button_audio():
    rate = 16000
    buttons = {
        "button_ack":    (880, 0.15),
        "button_next":   (660, 0.12),
        "button_repeat": (550, 0.12),
    }
    for name, (freq, dur) in buttons.items():
        samples = sine_samples(freq, dur, rate)
        out = ASSETS / "audio" / f"{name}.wav"
        write_wav(out, samples, rate)
        print(f"  WAV  {out.relative_to(BASE)}")


def wav_to_mp3(wav_path):
    """Convert WAV to MP3 using ffmpeg if available, else keep WAV and rename."""
    import subprocess
    mp3_path = wav_path.with_suffix(".mp3")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(wav_path), "-ar", "16000", "-ac", "1",
             "-b:a", "32k", str(mp3_path)],
            check=True, capture_output=True
        )
        wav_path.unlink()
        print(f"  MP3  {mp3_path.relative_to(BASE)}")
        return mp3_path
    except Exception:
        # ffmpeg not available — rename .wav to .mp3 (browser will still play WAV)
        wav_path.rename(mp3_path)
        print(f"  WAV→MP3(renamed) {mp3_path.relative_to(BASE)}")
        return mp3_path


async def generate_tts_audio():
    """Generate spoken warning MP3s using edge-tts."""
    try:
        import edge_tts
    except ImportError:
        print("  SKIP TTS — edge-tts not installed. Run: pip install edge-tts")
        return

    with open(BASE / "scenarios.json") as f:
        scenarios = json.load(f)

    voices = {"en": "en-AU-NatashaNeural", "zh": "zh-CN-XiaoxiaoNeural", "vi": "vi-VN-HoaiMyNeural"}

    for scenario_id, scenario in scenarios.items():
        if scenario_id == "all_clear":
            continue
        for lang, texts in scenario["text"].items():
            out = ASSETS / "audio" / lang / f"{scenario_id}_warning.mp3"
            if out.exists():
                print(f"  SKIP (exists) {out.relative_to(BASE)}")
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            voice = voices.get(lang, voices["en"])
            text = texts["headline"] + ". " + texts["body"]
            try:
                import subprocess
                tmp = out.with_suffix(".tmp.mp3")
                communicate = edge_tts.Communicate(text, voice)
                await communicate.save(str(tmp))
                # Downsample to 16kHz mono 32kbps for ESP32 helix-mp3 compatibility
                subprocess.run(
                    ["ffmpeg", "-y", "-i", str(tmp), "-ar", "16000", "-ac", "1",
                     "-b:a", "32k", str(out)],
                    check=True, capture_output=True
                )
                tmp.unlink()
                print(f"  TTS  {out.relative_to(BASE)}")
            except Exception as e:
                print(f"  FAIL TTS {out.relative_to(BASE)}: {e}")


def generate_silent_placeholders():
    """Generate silent MP3 stubs so the server has something to serve."""
    with open(BASE / "scenarios.json") as f:
        scenarios = json.load(f)

    for scenario_id in scenarios:
        if scenario_id == "all_clear":
            continue
        for lang in ("en", "zh", "vi"):
            out = ASSETS / "audio" / lang / f"{scenario_id}_warning.mp3"
            if not out.exists():
                # 0.5s silence
                samples = [0] * 8000
                wav = out.with_suffix(".wav")
                write_wav(wav, samples)
                wav_to_mp3(wav)


# ── Main ──────────────────────────────────────────────────────────────────────

async def main_async(skip_audio):
    print("\n=== Generating text PNGs ===")
    generate_text_assets()

    print("\n=== Generating map PNGs ===")
    generate_maps()

    print("\n=== Generating icons ===")
    generate_icons()

    print("\n=== Generating siren and button audio ===")
    siren_wav = generate_siren_wav()
    wav_to_mp3(siren_wav)
    generate_button_audio()
    for name in ("button_ack", "button_next", "button_repeat"):
        wav = ASSETS / "audio" / f"{name}.wav"
        if wav.exists():
            wav_to_mp3(wav)

    if skip_audio:
        print("\n=== Skipping TTS (--skip-audio) — generating silent placeholders ===")
        generate_silent_placeholders()
    else:
        print("\n=== Generating TTS audio (requires internet) ===")
        await generate_tts_audio()
        # Fill any missing with silence
        generate_silent_placeholders()

    print("\n=== Done ===")
    print("All assets written to assets/")
    print("Commit the assets/ directory before the demo.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-audio", action="store_true",
                        help="Skip edge-tts network calls; generate silent placeholder MP3s instead")
    args = parser.parse_args()
    asyncio.run(main_async(args.skip_audio))
