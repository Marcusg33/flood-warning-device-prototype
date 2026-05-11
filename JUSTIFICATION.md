# ESP32-S3 Feasibility Justification

This document maps each demonstrated device feature to specific ESP32-S3 hardware capability, with concrete numbers. The prototype emulates these constraints in the browser; this document explains why the same behaviour is achievable on the target hardware.

---

## Target Hardware BOM (~$38 AUD landed)

| Component | Part | Cost (AUD) |
|-----------|------|-----------|
| Microcontroller | ESP32-S3-WROOM-1 module (8MB flash, 8MB PSRAM) | ~$5 |
| Display | 3.5" 480×320 ILI9488 SPI TFT panel | ~$13 |
| Audio amp + speaker | MAX98357A I2S amp + 2W 8Ω speaker | ~$5 |
| Buttons | 3× tactile switches + pull-down resistors | ~$2 |
| Power | USB-C input + TP4056 LiPo charge controller + 1000mAh LiPo | ~$5 |
| PCB | Custom 2-layer PCB (JLCPCB) | ~$3 |
| Enclosure | 3D-printed or off-the-shelf ABS case | ~$3–5 |
| **Total** | | **~$36–38** |

$40 AUD retail is effectively at-cost. Viable as council-subsidised distribution. Not viable as a commercial product with margin.

---

## Feature 1 — Display Rendering

**What the prototype demonstrates:**
A 480×320 canvas displayed at 2× scale using `image-rendering: pixelated`. No CSS transitions. State changes redraw the entire canvas immediately. The layout exactly mirrors what would be sent to the ILI9488 panel.

**On-device equivalent:**
TFT_eSPI or LVGL on ESP32-S3 drives the ILI9488 over SPI. At 40MHz SPI clock, a full-screen 480×320 RGB565 frame transfer is 307,200 bytes and takes approximately 60ms. Partial redraws (e.g. updating only the body text region at 480×76) take ~15ms. The device redraws on state change only — not continuously — so display update latency is acceptable.

**Numbers:**
- Full frame: 480 × 320 × 2 bytes = 307,200 bytes ≈ 300KB
- Transfer at 40MHz SPI: ~60ms
- Partial redraw (body region): ~15ms
- Libraries: TFT_eSPI v2.5+, LVGL v8+

---

## Feature 2 — Multilingual Text Rendering

**What the prototype demonstrates:**
Two rendering tiers:
- **Tier 1 (device-rendered):** English and Vietnamese use a Latin pixel font (`Press Start 2P`, ~118KB TTF) to render text strings directly on the canvas. The device receives the text string from the server.
- **Tier 3 (server-rendered PNG):** Mandarin Chinese uses server-pre-rendered PNG images (480×40 headline, 480×76 body). The device fetches and blits these images. No Chinese font is stored on the device.

**On-device equivalent:**
- Tier 1: A stripped pixel-style Latin font stored in ESP32 flash takes 30–80KB for one size. Rendering is done with LVGL's label widget or a custom bitmap font renderer.
- Tier 3: Server-rendered PNGs are decoded on-device using `pngle` (a ~5KB library) or LVGL's built-in PNG decoder. A 480×76 RGBA PNG is 8–20KB compressed and decodes in ~80ms on ESP32-S3 with PSRAM.

**Architectural tradeoff:**
A full Noto Sans SC (Simplified Chinese) font for one point size requires ~250KB+ of flash, consuming 3–5% of the total 8MB flash budget. The server-rendered PNG approach eliminates this entirely: the server (with no memory constraints) renders the text, and the device only stores the resulting bitmap. This scales to any language without increasing device firmware size.

**Numbers:**
- Latin font in flash: ~50KB (one size)
- Chinese PNG (480×76): 8–20KB compressed, 73KB uncompressed
- PNG decode time (ESP32-S3 @ 240MHz, PSRAM): ~50–150ms
- Libraries: LVGL v8 PNG decoder, or `pngle` 5KB

---

## Feature 3 — Audio Playback

**What the prototype demonstrates:**
MP3 files played through `<audio>` HTML elements. Siren loops until ACK. Spoken warning plays once on scenario escalation. Button feedback tones play on keypress. In blind mode, audio plays automatically and repeats.

**On-device equivalent:**
ESP32-S3 outputs I2S digital audio to a MAX98357A amplifier driving a small speaker. MP3 decoding uses the `helix-mp3` library (included in ESP-IDF) or ESP-ADF. At 16kHz mono 32kbps, a 10-second spoken warning is ~40KB. The siren is a 3-second loop at ~12KB.

**Numbers:**
- Spoken warning MP3 (10s, 16kHz, 32kbps): ~40KB
- Siren MP3 (3s loop): ~12KB
- Button feedback tone (0.15s): ~1KB each
- I2S decode CPU load at 16kHz mono: ~5% of one ESP32-S3 core
- Libraries: esp-idf helix-mp3, MAX98357A I2S driver

---

## Feature 4 — HTTP Polling and State Synchronisation

**What the prototype demonstrates:**
Polling every 5 seconds in quiet state, every 2 seconds during an active warning. State is a JSON payload under 2KB. The `last_state_change_id` field lets the device detect changes without comparing full payloads. No WebSockets.

**On-device equivalent:**
ESP32-S3 uses `esp-idf` WiFi stack + `esp_http_client`. A GET request + JSON parse takes ~100–300ms on a typical home network. Power consumption during WiFi active: ~80–120mA. The device wakes from light sleep, polls, and returns to sleep. At 5-second intervals with ~300ms wake time, average current is ~10–20mA — acceptable for a mains-powered device with small LiPo backup.

**Numbers:**
- JSON payload: ~600–1200 bytes (well under 2KB)
- WiFi wake + HTTP GET + parse: ~200–400ms
- Libraries: esp_http_client, cJSON

---

## Feature 5 — Personalisation

**What the prototype demonstrates:**
Each device fetches assets keyed to its persona: `persona_zh_lowground` gets Chinese PNGs with low-elevation-specific text; `persona_en_highground` gets English device-rendered text saying the property is safe. The server pre-computes these at build time. The device just fetches by URL.

**On-device equivalent:**
Each physical device stores a device ID in its NVS (non-volatile storage). All server requests include this ID. The server maps device ID to (language, elevation_tier, accessibility_mode) and returns the appropriate asset URLs. At scale, the server caches asset generation keyed by (scenario, language, elevation_tier) — typically 3 tiers × 4 scenarios × 3 languages = 36 unique combinations regardless of how many devices are deployed.

**Numbers:**
- Per-device config stored in NVS: ~100 bytes
- Unique asset combinations: 36 (independent of device count)
- No on-device localisation data required

---

## Feature 6 — Accessibility (Blind Mode)

**What the prototype demonstrates:**
The blind-mode persona shows a full-screen high-contrast block (green/yellow/orange/red) with one large word. Audio plays automatically on scenario change and loops once. Pressing a button triggers a short audio clip announcing the button's function. No screen reading required.

**On-device equivalent:**
All audio is pre-generated MP3. No on-device TTS engine needed. Button-press feedback audio is <1KB per button. The device stores button-feedback audio permanently in flash (it never changes). The accessibility layout is simply an alternate render path in the display driver — the same ILI9488 hardware, just a different fill command.

**Numbers:**
- Button feedback audio: ~1KB × 3 buttons = 3KB total in flash
- Spoken warning audio: served from server, not stored permanently on device
- Accessibility layout code overhead: ~200 bytes

---

## Feature 7 — Night Mode / Wake on Major Warning

**What the prototype demonstrates:**
`persona_en_highground` starts in night mode (50% opacity overlay). On major warning, the overlay is removed and the siren starts immediately — within one poll cycle (2 seconds during active warning, or 5 seconds from quiet state).

**On-device equivalent:**
"Night mode" on the real device is an ILI9488 backlight dimming command via PWM. The ESP32-S3 sets the BL pin to 20% duty cycle. On major warning detection, it sets BL to 100% and triggers the siren. No hardware sleep is required for this — the device is running normally, just with a dimmed backlight. (True battery-conserving sleep would use ESP32-S3 light sleep with timer wake at 5-second intervals, but that is out of scope for this prototype.)

**Numbers:**
- Backlight PWM: standard LEDC peripheral, 0–255 duty cycle
- State transition detection: one poll cycle = 2–5s latency
- I2S siren trigger: immediate once state change detected

---

## Memory Budget

The prototype's debug overlay shows total bytes loaded per session. For a major warning scenario with Chinese text:

| Asset | Size |
|-------|------|
| Headline PNG (zh) | ~4KB |
| Body PNG (zh) | ~12KB |
| Personalised PNG (zh) | ~8KB |
| Map PNG | ~25KB |
| Siren MP3 | ~12KB |
| Spoken warning MP3 | ~40KB |
| Button audio × 3 | ~3KB |
| **Total** | **~104KB** |

The ESP32-S3 has 8MB PSRAM. 104KB is 1.3% of available PSRAM. Even caching all four scenarios simultaneously would use ~400KB — 5% of PSRAM.

---

## Things Out of Scope

The following are deliberately not built in this prototype:

- Real SES/BoM flood data feed. All scenarios are hand-authored.
- Real translation API. All translations are pre-written.
- Real TTS API. Audio is pre-generated with edge-tts (or silent placeholders) and committed.
- Device provisioning, onboarding, or account management.
- Flood plan editing UI for residents.
- Real cartographic maps. Map images are stylised diagrams.
- Power management and battery backup design.
- Encryption, authentication, or secure pairing.
- Production deployment, server hosting, or scaling beyond the demo.

These are engineering work items for the next phase, not feasibility blockers. This prototype demonstrates that the core display, audio, multilingual, polling, and personalisation pipeline is achievable on the target hardware within the target cost.

---

## Test Evidence

The following automated tests verify each hardware constraint claim. All pass as of the current codebase. Run with `pytest tests/ --ignore=tests/test_e2e.py`.

| Constraint | Test file | Result | Observed value |
|-----------|-----------|--------|---------------|
| Display buffer 480×320 | `test_html_canvas_size.py` | PASSED | canvas width=480 height=320, CSS 960px 2× |
| Working set ≤ 2MB | `test_memory_budget.py::test_peak_memory_across_all_combinations` | PASSED | Peak 91.5 KB (4.5% of limit) |
| Text PNG ≤ 30KB | `test_assets_size_budgets.py::test_text_png_size` | PASSED | All files within budget |
| Map PNG ≤ 50KB | `test_assets_size_budgets.py::test_map_png_size` | PASSED | All files within budget |
| TTS MP3 ≤ 80KB | `test_assets_size_budgets.py::test_tts_mp3_size` | PASSED | Largest: 75KB (en/major) |
| Siren ≤ 30KB | `test_assets_size_budgets.py::test_siren_mp3_size` | PASSED | 12.3KB |
| JSON ≤ 2KB per poll | `test_state_payload_size.py::test_worst_case_payload_size` | PASSED | Worst: 1602B (78% of limit) |
| Quiet BW < 100KB/min | `test_bandwidth_simulation.py::test_quiet_polling_bandwidth_under_100kb_per_minute` | PASSED | ~19KB/min (12 polls × ~1.5KB) |
| Post-major BW < 500KB/60s | `test_bandwidth_simulation.py::test_major_warning_escalation_under_500kb_first_60s` | PASSED | ~160KB |
| No CSS animations | `test_html_no_animations.py` | PASSED | No transitions on canvas/warning content |
| No touch/click on canvas | `test_html_no_pointer_input.py` | PASSED | Only warn-only defensive listener |
| Latin → device render | `test_state_text_mode.py` | PASSED | en/vi: mode=device, Latin-only codepoints |
| Chinese → server PNG | `test_state_text_mode.py` | PASSED | zh: mode=server_png, PNGs exist on disk |
| MP3 ≤ 16kHz mono ≤ 48kbps | `test_assets_audio_format.py` | PASSED | All: 16kHz, 1ch, 32kbps |
| All views pre-warmed | `test_state_includes_all_views.py` | PASSED | All asset URLs in single state response |
| Server responds < 500ms | `test_boot_sequence_timing.py` | PASSED | Consistent < 5ms (localhost) |
| Pixel font enforced | `test_html_font_allowlist.py` | PASSED | Press Start 2P via Google Fonts |
| Scenario propagates immediately | `test_admin_trigger_propagation.py` | PASSED | All devices see change on next poll |
