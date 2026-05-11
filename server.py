"""
Maribyrnong Flood Warning Device — Demo Server
Run: python server.py
"""

import json
import os
import socket
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

# ── Load config ──────────────────────────────────────────────────────────────

BASE = Path(__file__).parent
with open(BASE / "personas.json") as f:
    PERSONAS = json.load(f)
with open(BASE / "scenarios.json") as f:
    SCENARIOS = json.load(f)

# ── Server state (in-memory) ──────────────────────────────────────────────────

state = {
    "scenario": "all_clear",
    "changed_at": datetime.now(timezone.utc).isoformat(),
    "change_id": 1,
    "acked": set(),  # set of device IDs that have ACK'd current warning
}

SCENARIO_ORDER = ["all_clear", "minor_warning", "moderate_warning", "major_warning"]

app = FastAPI(title="Flood Warning Demo Server")

# ── Static file mounts ────────────────────────────────────────────────────────

static_dir = BASE / "static"
assets_dir = BASE / "assets"
static_dir.mkdir(exist_ok=True)
assets_dir.mkdir(exist_ok=True)

app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# ── Helpers ───────────────────────────────────────────────────────────────────

def elevation_tier(elevation_m: float) -> str:
    if elevation_m < 6:
        return "low"
    if elevation_m < 12:
        return "mid"
    return "high"


def is_at_risk(persona: dict, scenario: dict) -> bool:
    return persona["elevation_m"] < scenario["affected_below_m"]


def asset_size(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def text_asset(lang: str, key: str) -> dict:
    path = assets_dir / "text" / lang / f"{key}.png"
    return {
        "mode": "server_png",
        "url": f"/assets/text/{lang}/{key}.png",
        "size_bytes": asset_size(path),
    }


def audio_asset(lang: str, key: str) -> dict:
    path = assets_dir / "audio" / lang / f"{key}.mp3"
    return {
        "url": f"/assets/audio/{lang}/{key}.mp3",
        "size_bytes": asset_size(path),
    }


def siren_asset() -> dict:
    path = assets_dir / "audio" / "siren.mp3"
    return {
        "url": "/assets/audio/siren.mp3",
        "size_bytes": asset_size(path),
    }


def button_audio_asset(name: str) -> dict:
    path = assets_dir / "audio" / f"button_{name}.mp3"
    return {
        "url": f"/assets/audio/button_{name}.mp3",
        "size_bytes": asset_size(path),
    }


def map_asset(scenario_id: str, persona_id: str) -> dict:
    path = assets_dir / "maps" / f"{scenario_id}_{persona_id}.png"
    return {
        "url": f"/assets/maps/{scenario_id}_{persona_id}.png",
        "size_bytes": asset_size(path),
    }


def build_state_response(persona_id: str) -> dict:
    if persona_id not in PERSONAS:
        return None
    persona = PERSONAS[persona_id]
    scenario_id = state["scenario"]
    scenario = SCENARIOS[scenario_id]
    lang = persona["language"]
    tier = elevation_tier(persona["elevation_m"])
    at_risk = is_at_risk(persona, scenario)
    siren_active = scenario["siren"] and persona_id not in state["acked"]
    night_mode = persona["night_mode_default"] and scenario["level"] != "major"
    render_mode = persona["text_render_mode"]

    # Build assets block
    assets = {}

    if render_mode == "server_png":
        assets["headline_text"] = text_asset(lang, f"{scenario_id}_headline")
        assets["body_text"] = text_asset(lang, f"{scenario_id}_body")
        assets["personalised_text"] = text_asset(lang, f"{scenario_id}_personalised_{tier}")
    else:
        # device-rendered: send text strings
        txt = scenario["text"][lang]
        assets["headline_text"] = {
            "mode": "device",
            "text": txt["headline"],
            "size_bytes": 0,
        }
        assets["body_text"] = {
            "mode": "device",
            "text": txt["body"],
            "size_bytes": 0,
        }
        assets["personalised_text"] = {
            "mode": "device",
            "text": txt["personalised"][tier],
            "size_bytes": 0,
        }

    assets["spoken_warning_audio"] = audio_asset(lang, f"{scenario_id}_warning")
    assets["siren_audio"] = siren_asset()
    assets["map_image"] = map_asset(scenario_id, persona_id)
    assets["button_ack_audio"] = button_audio_asset("ack")
    assets["button_next_audio"] = button_audio_asset("next")
    assets["button_repeat_audio"] = button_audio_asset("repeat")

    # Button labels
    if siren_active:
        buttons = {"left": "ACK", "middle": "NEXT", "right": "REPEAT"}
    elif scenario_id == "all_clear":
        buttons = {"left": "", "middle": "NEXT", "right": "REPEAT"}
    else:
        buttons = {"left": "ACK", "middle": "NEXT", "right": "REPEAT"}

    return {
        "scenario": scenario_id,
        "scenario_label": scenario["label"],
        "scenario_changed_at": state["changed_at"],
        "device": {
            "id": persona_id,
            "display_name": persona["display_name"],
            "language": lang,
            "text_render_mode": render_mode,
            "elevation_m": persona["elevation_m"],
            "accessibility_mode": persona["accessibility_mode"],
            "at_risk": at_risk,
            "night_mode": night_mode,
        },
        "warning": {
            "level": scenario["level"],
            "river_forecast_m": scenario["river_forecast_m"],
            "issued_at": state["changed_at"],
            "siren_active": siren_active,
            "ack_required": scenario["siren"] and persona_id not in state["acked"],
        },
        "assets": assets,
        "buttons": buttons,
        "last_state_change_id": state["change_id"],
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def landing():
    html_path = static_dir / "landing.html"
    if html_path.exists():
        return HTMLResponse(html_path.read_text())
    # Fallback minimal landing if static not yet generated
    device_links = "\n".join(
        f'<li><a href="/device?id={pid}">{p["display_name"]}</a></li>'
        for pid, p in PERSONAS.items()
    )
    return HTMLResponse(f"""<!DOCTYPE html>
<html><head><title>Flood Warning Demo</title></head>
<body style="font-family:monospace;max-width:600px;margin:40px auto">
<h1>Flood Warning Demo</h1>
<h2>Devices</h2><ul>{device_links}</ul>
<h2>Admin</h2><a href="/admin">Admin Panel</a>
</body></html>""")


@app.get("/device", response_class=HTMLResponse)
async def device_page(id: str = ""):
    html_path = static_dir / "device.html"
    if html_path.exists():
        return HTMLResponse(html_path.read_text())
    return HTMLResponse("<h1>device.html not found — run step 2</h1>", status_code=404)


@app.get("/admin", response_class=HTMLResponse)
async def admin_page():
    html_path = static_dir / "admin.html"
    if html_path.exists():
        return HTMLResponse(html_path.read_text())
    return HTMLResponse("<h1>admin.html not found — run step 3</h1>", status_code=404)


@app.get("/api/state")
async def get_state(device_id: str):
    resp = build_state_response(device_id)
    if resp is None:
        raise HTTPException(404, f"Unknown device_id: {device_id}")
    return JSONResponse(resp)


@app.post("/api/admin/trigger")
async def trigger_scenario(request: Request):
    body = await request.json()
    scenario_id = body.get("scenario")
    if scenario_id not in SCENARIOS:
        raise HTTPException(400, f"Unknown scenario: {scenario_id}")
    state["scenario"] = scenario_id
    state["changed_at"] = datetime.now(timezone.utc).isoformat()
    state["change_id"] += 1
    state["acked"] = set()
    return JSONResponse({"ok": True, "scenario": scenario_id, "change_id": state["change_id"]})


@app.post("/api/device/ack")
async def ack_warning(device_id: str):
    if device_id not in PERSONAS:
        raise HTTPException(404, f"Unknown device_id: {device_id}")
    state["acked"].add(device_id)
    return JSONResponse({"ok": True, "device_id": device_id})


# ── Startup ───────────────────────────────────────────────────────────────────

def get_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "localhost"


if __name__ == "__main__":
    ip = get_lan_ip()
    port = 8765
    print()
    print("=" * 56)
    print("  FLOOD WARNING DEMO SERVER")
    print("=" * 56)
    print(f"  Local:   http://localhost:{port}")
    print(f"  Network: http://{ip}:{port}   ← share this")
    print()
    print("  Device tabs (open one per laptop):")
    for pid, p in PERSONAS.items():
        print(f"    http://{ip}:{port}/device?id={pid}")
    print()
    print(f"  Admin:   http://{ip}:{port}/admin")
    print("=" * 56)
    print()
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=False)
