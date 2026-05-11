# Test Suite — ESP32 Hardware Constraint Verification

## How to run

```
# Install dependencies (once)
pip install -r requirements.txt
pip install mutagen beautifulsoup4

# Or with uv:
uv sync

# Run all tests
pytest

# Run only hardware constraint tests (exclude browser e2e)
pytest tests/ --ignore=tests/test_e2e.py

# Run a specific constraint file
pytest tests/test_memory_budget.py -v

# Run with verbose output and peak values printed
pytest tests/ --ignore=tests/test_e2e.py -v -s
```

## Test files and what they verify

| File | Constraint | ESP32-S3 relevance |
|------|-----------|-------------------|
| `test_html_canvas_size.py` | Buffer exactly 480×320 | ILI9488 panel resolution — wrong size = wrong output |
| `test_memory_budget.py` | Working set ≤ 2MB | 8MB PSRAM minus framebuffer (~300KB), heap, network buffers |
| `test_assets_size_budgets.py` | Per-asset file size limits | Flash storage + decode time (PNG decode ~50–150ms on ESP32) |
| `test_state_payload_size.py` | JSON ≤ 2KB per poll | ArduinoJson/cJSON buffer constraints; called every 2–5s |
| `test_bandwidth_simulation.py` | Network bandwidth caps | ESP32 Wi-Fi power budget; quiet <100KB/min, post-major <500KB/60s |
| `test_html_no_animations.py` | No CSS transitions on content | ILI9488 does discrete redraws; no GPU for fades |
| `test_html_no_pointer_input.py` | No touch/click on canvas | Device has 3 physical buttons, no touchscreen |
| `test_state_text_mode.py` | Render mode consistency | Latin font (~50KB flash) vs server-PNG for CJK |
| `test_assets_audio_format.py` | MP3: 16kHz mono ≤48kbps | helix-mp3 / ESP-ADF decoder constraints |
| `test_state_includes_all_views.py` | All-view pre-warming | Instant view-switching = no mid-demo network wait |
| `test_boot_sequence_timing.py` | Server responds <500ms | Device-side share of 5s cold-boot budget |
| `test_html_font_allowlist.py` | Pixel font only | Matches LVGL bitmap font appearance on hardware |
| `test_admin_trigger_propagation.py` | Global state propagates immediately | All 5 demo devices update within one poll interval |
| `test_server.py` | API correctness | Endpoint contracts used by all device emulators |
| `test_e2e.py` | Browser integration | Full device + admin panel flow via Playwright |

## Interpreting failures

**`test_memory_budget`** — If a (scenario, persona, view) combination exceeds 2MB: reduce PNG sizes in `pregenerate.py` by lowering image quality, or reduce audio bitrate.

**`test_state_payload_size`** — If JSON exceeds 2KB: the response has grown (likely long translated text strings in device-mode). Move long strings to server-rendered PNGs or shorten text content.

**`test_bandwidth_simulation`** — If quiet polling exceeds 100KB/min: the JSON payload is too large or there are unexpected asset refetches. If post-major escalation exceeds 500KB: asset files are too large (check TTS bitrate, PNG compression).

**`test_assets_audio_format`** — If sample rate > 16kHz or channels > 1: re-run `python pregenerate.py` (which now resamples to 16kHz mono via ffmpeg). If bitrate > 48kbps: check ffmpeg `-b:a` flag in `pregenerate.py`.

**`test_state_text_mode`** — If a Latin-mode persona gets `server_png`: check `personas.json` `text_render_mode` field. If device-mode text contains non-Latin characters: check scenario text in `scenarios.json`.

**`test_html_no_animations`** — If a CSS transition is found on a warning selector: remove it from `device.css`. Discrete redraws only.

**`test_admin_trigger_propagation`** — All devices must see a scenario change on their very next poll. This is a server-side guarantee — the state dict is shared in memory. Should never fail unless the server is restarted mid-test.

## Runtime debug overlay

Press `d` on any device tab to toggle the live constraint dashboard:

```
═══ DEBUG ═══════════════════════════
BUFFER  : 480×320 ✓
MEM     : 487KB / 2048KB ✓
JSON    : 1247 B  ✓
DRAW    : 4.2ms last / 8.1ms worst
BW      : 18.3 KB/min  (60s rolling)
VIEWS   : 3/3 cached ✓
NETWORK : direct (add ?realistic_network=1)
LANG    : zh (server_png) ✓
LAST CHG: id=3 @ 14:32:11
RGB565  : preview off (Q on)

FETCH LOG (last 5):
  14:32:11  state               1.2KB
  14:32:11  major_zh_headline   1.4KB
  14:32:11  major_zh_body       7.2KB
  14:32:12  major_warning.mp3  65.0KB
  14:32:12  major_all_clear...  3.2KB
══════════════════════════════════════
```

- **MEM** turns red if working set exceeds 1.5MB (warning) or 2MB (hard limit)
- **JSON** turns red if response exceeds 2KB
- **VIEWS** turns red if not all views are pre-cached
- Press **Q** to toggle RGB565 quantization preview (shows actual hardware color depth)
- Add `?realistic_network=1` to URL to simulate 80ms ± 50ms ESP32 Wi-Fi latency

Each green line is a defensible claim in the feasibility argument.
