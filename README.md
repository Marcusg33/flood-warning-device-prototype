# Maribyrnong Flood Warning Device — Software Prototype

This is a browser-based demo that shows exactly what a $40 AUD ESP32-S3 flood warning device would do. No hardware required. Five browser tabs simulate five different residents receiving the same flood warning simultaneously.

---

## What this is

A small Python server runs on one laptop and serves device emulator pages to all five team laptops. A presenter triggers warning scenarios from an admin page. All five device tabs update in near-real time (within 2–5 seconds via polling), showing personalised flood information in the resident's language, playing audio alarms, and demonstrating the device's physical button interface.

---

## One-time setup

**Step 1 — Install Python 3.12+**
- Windows: https://www.python.org/downloads/ → tick "Add Python to PATH"
- macOS: https://www.python.org/downloads/ (or `brew install python`)

**Step 2 — Install dependencies**

Open a terminal in this folder and run:

```
pip install -r requirements.txt
```

Or, if you have `uv` installed:

```
uv sync
```

**Step 3 — Generate assets (run once)**

```
python pregenerate.py --skip-audio
```

This creates all the text images and map images in `assets/`. It takes about 10 seconds.

To generate real spoken-voice audio (requires internet):

```
python pregenerate.py
```

The audio files are pre-committed to the repo — only re-run if you want to change something.

---

## Running the demo

**On the presenter's laptop (server):**

```
python server.py
```

The server prints something like:

```
  Network: http://192.168.1.50:8765   <- share this
```

Note that IP address and port. That is what everyone else types.

**On all five laptops — open ONE of these in a browser:**

| Laptop | URL |
|--------|-----|
| 1 | `http://192.168.1.50:8765/device?id=persona_en_lowground` |
| 2 | `http://192.168.1.50:8765/device?id=persona_zh_lowground` |
| 3 | `http://192.168.1.50:8765/device?id=persona_vi_midground` |
| 4 | `http://192.168.1.50:8765/device?id=persona_blind_en` |
| 5 | `http://192.168.1.50:8765/device?id=persona_en_highground` |

Replace `192.168.1.50` with the IP the server printed.

**Presenter opens the admin panel:**

```
http://192.168.1.50:8765/admin
```

The landing page at `http://192.168.1.50:8765` also lists all links.

---

## Demo flow (2-minute presenter script)

**0:00 — All devices showing All Clear**
> "Everyone's device is in quiet state. River is normal. Notice the map and the last-updated timestamp. Laptop 5 (Jordan, high ground) has night mode — the screen is dimmed. Laptop 4 (Sam, blind mode) shows a big green block — this device is for residents who can't read the screen."

**0:20 — Trigger Minor Warning**
> Click MINOR WARNING in the admin panel.
> "Within 5 seconds all tabs update. Laptops 1 and 2 (low-ground residents) now show a warning. Notice Laptop 2 shows Chinese text — the device fetched a server-rendered image. Laptop 3 (Linh, mid-ground) is not affected yet. Laptop 5 (Jordan, 18m elevation) says 'your property is not at risk.'"

**0:50 — Trigger Moderate Warning**
> Click MODERATE WARNING.
> "Now Linh's device (Laptop 3) is also in the affected zone. Audio plays on all affected devices. Press key 2 to cycle through views: summary, detail, flood plan."

**1:15 — Trigger Major Warning**
> Click MAJOR WARNING.
> "Watch Laptop 5 — Jordan's screen wakes from night mode and the siren starts. All low and mid-ground devices have a siren playing. Press key 1 (or click ACK) to acknowledge the siren. After acknowledgement, the spoken evacuation instruction plays. Laptop 4 (blind mode) shows the full-screen red indicator."

**1:45 — Debug overlay**
> Press key D on any device tab.
> "This shows every asset fetch with its byte count. Total loaded is around 50-100KB per device — well within the ESP32-S3's 8MB PSRAM."

---

## Keyboard shortcuts (on device tabs)

| Key | Action |
|-----|--------|
| `1` | Left button (ACK — acknowledge siren) |
| `2` | Middle button (NEXT — cycle views) |
| `3` | Right button (REPEAT — replay audio) |
| `D` | Toggle debug overlay |

---

## Troubleshooting

**Laptops can't reach the server:**
1. First try: use a phone hotspot instead of university Wi-Fi. University networks often block direct laptop-to-laptop connections.
2. Check the server laptop's firewall. Windows may block port 8765. Allow it in Windows Firewall settings.
3. Confirm you typed the right IP (the one the server printed, not `localhost`).

**Audio doesn't play:**
- Click anywhere on the device page first. Browsers require a user gesture before playing audio.
- If spoken warning audio is silent, TTS was skipped. Re-run `python pregenerate.py` with internet to generate real audio.

**Server won't start — "module not found":**
- Re-run `pip install -r requirements.txt`.
- Make sure you're in the correct folder.

**Page looks broken or no canvas:**
- Use Chrome or Firefox. Safari may have issues with pixelated canvas scaling.
