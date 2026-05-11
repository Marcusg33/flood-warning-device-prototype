// Maribyrnong Flood Warning Device Emulator
// Canvas: 480×320 px (displayed at 2× via CSS)

const PERSONA_ID        = new URLSearchParams(location.search).get("id") || "persona_en_lowground";
const REALISTIC_NETWORK = new URLSearchParams(location.search).get("realistic_network") === "1";
const POLL_QUIET  = 5000;
const POLL_ACTIVE = 2000;
const MEM_LIMIT   = 2_000_000; // bytes — ESP32-S3 PSRAM working set budget
const MEM_WARN    = 1_500_000;
const JSON_LIMIT  = 2_048;
const BW_QUIET_LIMIT_PER_MIN  = 100 * 1024; // 100 KB/min
const ASSET_BUDGETS = { text: 30_000, map: 50_000, audio: 80_000, siren: 30_000, icon: 5_000 };

// ── Boot timing ───────────────────────────────────────────────────────────────

const bootT0 = performance.now();
let bootStateMs  = null;
let bootAssetsMs = null;
let bootRenderMs = null;

// ── Canvas setup ──────────────────────────────────────────────────────────────

const canvas = document.getElementById("screen");
const ctx = canvas.getContext("2d");
ctx.imageSmoothingEnabled = false;

// Defensive: log if canvas is clicked (would do nothing on hardware)
canvas.addEventListener("click", () => addDebug("WARN: canvas clicked — no-op on hardware"));

// ── State ─────────────────────────────────────────────────────────────────────

let serverState       = null;
let lastChangeId      = -1;
let currentView       = 0;       // 0=summary/quiet, 1=detail, 2=floodplan
let pollTimer         = null;
let loadedImages      = {};      // url → HTMLImageElement
let loadedAssetBytes  = {};      // url → bytes (for MEM tracking)
let nightMode         = false;
let prevScenarioId    = null;
let rgb565Preview     = false;
let debugVisible      = false;

// ── Metrics ───────────────────────────────────────────────────────────────────

let drawTimeLast  = 0;
let drawTimeWorst = 0;
let lastJsonBytes = 0;
let lastSyncTime  = null;
let bwWindow      = [];          // [{t: ms, bytes: n}] rolling 60s
let fetchLog      = [];          // last 20 fetches: {ts, label, bytes, ok}

function totalBytesLoaded()  { return Object.values(loadedAssetBytes).reduce((a, b) => a + b, 0); }
function rollingBwKBperMin() {
  const now = Date.now();
  bwWindow = bwWindow.filter(e => now - e.t < 60_000);
  return bwWindow.reduce((a, e) => a + e.bytes, 0) / 1024;
}

function residentBytes() {
  // Sum bytes for assets referenced by current state
  if (!serverState) return 0;
  let total = 0;
  for (const asset of Object.values(serverState.assets)) {
    const url = asset && asset.url;
    if (url && loadedAssetBytes[url]) total += loadedAssetBytes[url];
  }
  return total;
}

function viewsInfo() {
  if (!serverState || serverState.scenario === "all_clear") return { cached: 1, total: 1 };
  // 3 views: summary, detail, floodplan. Assets needed per view are in state.
  const a = serverState.assets;
  const needed = [
    a.headline_text, a.personalised_text, a.map_image,  // summary
    a.body_text,                                          // detail
    // floodplan is device-side text, no fetched assets
  ];
  const total = 3;
  let cached = 0;
  // summary: headline + map loaded
  const hl = a.headline_text;
  const mapLoaded = loadedAssetBytes[a.map_image && a.map_image.url] > 0;
  const hlLoaded  = hl.mode === "device" || loadedAssetBytes[hl.url] > 0;
  if (hlLoaded && mapLoaded) cached++;
  // detail: body text loaded
  const bt = a.body_text;
  const btLoaded = bt.mode === "device" || loadedAssetBytes[bt && bt.url] > 0;
  if (btLoaded) cached++;
  // floodplan: always ready (device-rendered)
  cached++;
  return { cached, total };
}

// ── Fetch wrapper (realistic network simulation) ──────────────────────────────

async function fetchWithLatency(url, opts) {
  if (REALISTIC_NETWORK) {
    const delay = 80 + (Math.random() - 0.5) * 100; // 80ms ± 50ms
    await new Promise(r => setTimeout(r, Math.max(0, delay)));
  }
  return fetch(url, opts);
}

// ── Audio elements ────────────────────────────────────────────────────────────

const audioWarning = document.getElementById("audio-warning");
const audioSiren   = document.getElementById("audio-siren");
const audioButton  = document.getElementById("audio-button");

// ── Colours (RGB565-safe palette) ─────────────────────────────────────────────

const C = {
  BLACK:      "#000000", WHITE:     "#FFFFFF", DARKGREY:  "#222222",
  MIDGREY:    "#555555", LIGHTGREY: "#AAAAAA", RED:       "#FF0000",
  ORANGE:     "#FF8800", YELLOW:    "#FFDD00", GREEN:     "#00AA00",
  DARKBLUE:   "#0000AA", CYAN:      "#00CCCC", BLUE:      "#0055FF",
  RIVER:      "#2255AA", INUND_MINOR:"#AACCFF",INUND_MOD: "#5599FF",
  INUND_MAJ:  "#0033CC",
};
function levelColor(l) {
  return { none: C.GREEN, minor: C.YELLOW, moderate: C.ORANGE, major: C.RED }[l] || C.LIGHTGREY;
}

// ── Font ──────────────────────────────────────────────────────────────────────

const PIXEL_FONT = "'Press Start 2P', 'Courier New', monospace";
function setFont(size, bold) { ctx.font = `${bold ? "bold " : ""}${size}px ${PIXEL_FONT}`; }

// ── Drawing primitives ────────────────────────────────────────────────────────

function fillRect(x, y, w, h, color) { ctx.fillStyle = color; ctx.fillRect(x, y, w, h); }

function wrapText(text, x, y, maxW, lineH, color, size, align, bold) {
  ctx.fillStyle = color; ctx.textAlign = align || "left"; ctx.textBaseline = "top";
  setFont(size || 8, bold || false);
  const words = text.split(" ");
  let line = "", cy = y;
  for (const word of words) {
    const test = line ? line + " " + word : word;
    if (ctx.measureText(test).width > maxW && line) {
      ctx.fillText(line, x, cy); line = word; cy += lineH;
    } else { line = test; }
  }
  if (line) ctx.fillText(line, x, cy);
}

// ── Layout regions ────────────────────────────────────────────────────────────

const LAYOUT = {
  HEADLINE: { x: 0, y: 0,   w: 480, h: 48  },
  MAP:      { x: 0, y: 48,  w: 480, h: 180 },
  BODY:     { x: 0, y: 228, w: 480, h: 76  },
  STATUS:   { x: 0, y: 304, w: 480, h: 16  },
};

// ── Render ────────────────────────────────────────────────────────────────────

function render() {
  const t0 = performance.now();

  if (!serverState) { renderBooting(); return; }
  const { device, warning, assets, scenario } = serverState;

  ctx.clearRect(0, 0, 480, 320);

  if (device.accessibility_mode === "blind") {
    renderBlind(warning, assets);
  } else if (scenario === "all_clear") {
    renderQuietView(warning, assets, device);
  } else {
    switch (currentView) {
      case 0: renderSummaryView(warning, assets, device); break;
      case 1: renderDetailView(warning, assets, device); break;
      case 2: renderFloodPlanView(device); break;
      default: renderSummaryView(warning, assets, device);
    }
  }

  renderStatusBar(device);

  if (nightMode) { ctx.fillStyle = "rgba(0,0,0,0.55)"; ctx.fillRect(0, 0, 480, 320); }

  if (rgb565Preview) applyRgb565Preview();

  updateButtonLabels();

  const elapsed = performance.now() - t0;
  drawTimeLast  = elapsed;
  drawTimeWorst = Math.max(drawTimeWorst, elapsed);

  if (bootRenderMs === null) {
    bootRenderMs = performance.now() - bootT0;
    addDebug(`BOOT: first render T+${bootRenderMs.toFixed(0)}ms`);
  }

  if (debugVisible) refreshDebugOverlay();
}

function renderBooting() {
  fillRect(0, 0, 480, 320, C.BLACK);
  ctx.fillStyle = C.CYAN; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  setFont(8, true); ctx.fillText("FLOOD WARNING DEVICE", 240, 130);
  ctx.fillStyle = C.LIGHTGREY; setFont(7, false);
  ctx.fillText("Connecting...", 240, 158);
}

function renderHeadline(text, level) {
  const bg = levelColor(level);
  const fg = (level === "none" || level === "minor") ? C.BLACK : C.WHITE;
  fillRect(0, 0, 480, 48, bg);
  ctx.fillStyle = fg; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  setFont(10, true); ctx.fillText(text, 240, 24);
}

function renderHeadlineFromAsset(assets, warning) {
  const hl = assets.headline_text;
  if (hl.mode === "device") {
    renderHeadline(hl.text, warning.level);
  } else {
    fillRect(0, 0, 480, 48, levelColor(warning.level));
    const img = loadedImages[hl.url];
    if (img) ctx.drawImage(img, 0, 0, 480, 48);
    else renderHeadline("LOADING...", warning.level);
  }
}

function renderMap(assets, scenario) {
  fillRect(0, 48, 480, 180, C.DARKBLUE);
  const mapAsset = assets.map_image;
  if (mapAsset && loadedImages[mapAsset.url]) {
    ctx.drawImage(loadedImages[mapAsset.url], 0, 48, 480, 180);
  } else {
    drawPlaceholderMap(scenario);
  }
}

function drawPlaceholderMap(scenario) {
  fillRect(0, 48, 480, 180, "#0a1a3a");
  ctx.fillStyle = C.RIVER;
  ctx.beginPath(); ctx.ellipse(240, 138, 220, 40, 0, 0, Math.PI * 2); ctx.fill();
  const zones = { all_clear: 0, minor_warning: 60, moderate_warning: 100, major_warning: 150 };
  const zoneSize = zones[scenario] || 0;
  if (zoneSize > 0) {
    const cols = { minor_warning: C.INUND_MINOR, moderate_warning: C.INUND_MOD, major_warning: C.INUND_MAJ };
    ctx.fillStyle = cols[scenario] || C.INUND_MINOR;
    ctx.globalAlpha = 0.5;
    ctx.beginPath(); ctx.ellipse(240, 138, zoneSize, zoneSize * 0.5, 0, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 1.0;
  }
  fillRect(228, 126, 14, 14, C.YELLOW);
  ctx.strokeStyle = C.BLACK; ctx.lineWidth = 1; ctx.strokeRect(228, 126, 14, 14);
  ctx.fillStyle = C.WHITE; ctx.textAlign = "center"; ctx.textBaseline = "top"; setFont(7, false);
  ctx.fillText("MARIBYRNONG RIVER", 240, 50);
  ctx.fillStyle = C.YELLOW; ctx.fillText("YOUR PROPERTY", 240, 148);
}

function renderTextBlock(asset, y, h, defaultBg, defaultFg) {
  fillRect(0, y, 480, h, defaultBg);
  if (asset.mode === "device") {
    wrapText(asset.text, 4, y + 4, 472, 11, defaultFg, 7, "left", false);
  } else {
    const img = loadedImages[asset.url];
    if (img) ctx.drawImage(img, 0, y, 480, h);
    else { ctx.fillStyle = C.MIDGREY; ctx.textAlign = "center"; ctx.textBaseline = "middle"; setFont(7, false); ctx.fillText("Loading...", 240, y + h / 2); }
  }
}

function renderBodyText(assets)        { renderTextBlock(assets.body_text,        228, 76, C.DARKGREY, C.WHITE); }
function renderPersonalisedText(assets){ renderTextBlock(assets.personalised_text, 228, 76, C.DARKGREY, C.CYAN);  }

function renderStatusBar(device) {
  fillRect(0, 304, 480, 16, C.BLACK);
  ctx.fillStyle = C.MIDGREY; ctx.textBaseline = "top"; setFont(6, false);
  const elapsed = lastSyncTime ? Math.round((Date.now() - lastSyncTime) / 1000) : "--";
  const kb = (residentBytes() / 1024).toFixed(1);
  ctx.textAlign = "left";  ctx.fillText(device.language.toUpperCase(), 2, 305);
  ctx.textAlign = "center"; ctx.fillText(`sync ${elapsed}s ago`, 240, 305);
  ctx.textAlign = "right";  ctx.fillText(`${kb}KB`, 478, 305);
}

function renderQuietView(warning, assets, device) {
  fillRect(0, 0, 480, 320, C.DARKGREY);
  renderHeadlineFromAsset(assets, warning);
  renderMap(assets, serverState.scenario);
  fillRect(0, 228, 480, 76, C.DARKGREY);
  const now = new Date().toLocaleTimeString();
  ctx.fillStyle = C.LIGHTGREY; ctx.textAlign = "center"; ctx.textBaseline = "middle"; setFont(7, false);
  ctx.fillText(`River: +${warning.river_forecast_m}m  |  Updated: ${now}`, 240, 266);
}

function renderSummaryView(warning, assets, device) {
  fillRect(0, 0, 480, 320, C.DARKGREY);
  renderHeadlineFromAsset(assets, warning);
  renderMap(assets, serverState.scenario);
  renderPersonalisedText(assets);
}

function renderDetailView(warning, assets, device) {
  fillRect(0, 0, 480, 320, C.DARKGREY);
  renderHeadlineFromAsset(assets, warning);
  renderMap(assets, serverState.scenario);
  renderBodyText(assets);
}

function renderFloodPlanView(device) {
  fillRect(0, 0, 480, 320, C.DARKGREY);
  fillRect(0, 0, 480, 48, C.DARKBLUE);
  ctx.fillStyle = C.WHITE; ctx.textAlign = "center"; ctx.textBaseline = "middle"; setFont(9, true);
  ctx.fillText("FLOOD PLAN", 240, 24);
  fillRect(0, 48, 480, 256, "#111");
  const steps = ["1. Grab emergency kit", "2. Turn off gas & power",
                  "3. Move to high ground", "4. Call 132 500 (SES)",
                  "5. Do not drive through floodwater"];
  ctx.fillStyle = C.WHITE; ctx.textAlign = "left"; ctx.textBaseline = "top"; setFont(8, false);
  steps.forEach((s, i) => ctx.fillText(s, 12, 60 + i * 22));
}

function renderBlind(warning, assets) {
  const level = warning.level;
  const bg = levelColor(level);
  const fg = (level === "none" || level === "minor") ? C.BLACK : C.WHITE;
  fillRect(0, 0, 480, 320, bg);
  ctx.fillStyle = fg; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  setFont(28, true);
  ctx.fillText({ none: "ALL CLEAR", minor: "MINOR", moderate: "MODERATE", major: "MAJOR" }[level] || level.toUpperCase(), 240, 140);
  setFont(10, false); ctx.fillText("FLOOD WARNING", 240, 200);
  renderStatusBar(serverState.device); updateButtonLabels();
}

// ── RGB565 quantize preview ───────────────────────────────────────────────────

function applyRgb565Preview() {
  const imageData = ctx.getImageData(0, 0, 480, 320);
  const d = imageData.data;
  for (let i = 0; i < d.length; i += 4) {
    const r5 = (d[i]   >> 3) & 0x1F;
    const g6 = (d[i+1] >> 2) & 0x3F;
    const b5 = (d[i+2] >> 3) & 0x1F;
    d[i]   = (r5 << 3) | (r5 >> 2);
    d[i+1] = (g6 << 2) | (g6 >> 4);
    d[i+2] = (b5 << 3) | (b5 >> 2);
  }
  ctx.putImageData(imageData, 0, 0);
}

// ── Button labels ─────────────────────────────────────────────────────────────

function updateButtonLabels() {
  if (!serverState) return;
  const { buttons } = serverState;
  function setBtn(id, label) {
    const el = document.getElementById(id);
    el.textContent = label ? `[${label}]` : "";
    el.classList.toggle("empty", !label);
  }
  setBtn("btn-left",  buttons.left);
  setBtn("btn-mid",   buttons.middle);
  setBtn("btn-right", buttons.right);
}

// ── Asset loading ─────────────────────────────────────────────────────────────

function assetBudget(url) {
  if (!url) return Infinity;
  if (url.includes("/text/"))  return ASSET_BUDGETS.text;
  if (url.includes("/maps/"))  return ASSET_BUDGETS.map;
  if (url.includes("/icons/")) return ASSET_BUDGETS.icon;
  if (url.includes("siren"))   return ASSET_BUDGETS.siren;
  if (url.endsWith(".mp3"))    return ASSET_BUDGETS.audio;
  return Infinity;
}

function trackFetch(url, bytes) {
  const budget = assetBudget(url);
  const ok = bytes <= budget;
  const label = url.split("/").slice(-1)[0];
  const ts = new Date().toISOString().substr(11, 8);
  fetchLog.unshift({ ts, label, bytes, ok });
  if (fetchLog.length > 20) fetchLog.pop();
  bwWindow.push({ t: Date.now(), bytes });
  if (!ok) addDebug(`BUDGET EXCEEDED: ${label} ${(bytes/1024).toFixed(1)}KB > ${(budget/1024).toFixed(0)}KB`);
}

async function loadImage(url, sizeBytes) {
  if (loadedImages[url]) return loadedImages[url];
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      loadedImages[url] = img;
      const bytes = sizeBytes || 0;
      loadedAssetBytes[url] = bytes;
      trackFetch(url, bytes);
      addDebug(`IMG ${(bytes/1024).toFixed(1)}KB ${url.split("/").slice(-1)[0]}`);
      resolve(img);
    };
    img.onerror = () => { addDebug(`FAIL ${url}`); resolve(null); };
    img.src = url;
  });
}

async function preloadAssets(assets) {
  for (const [key, asset] of Object.entries(assets)) {
    if (!asset || !asset.url) continue;
    const url   = asset.url;
    const bytes = asset.size_bytes || 0;
    if (url.endsWith(".png") && asset.mode !== "device") {
      await loadImage(url, bytes);
    }
    if (url.endsWith(".mp3") && !loadedAssetBytes[url]) {
      loadedAssetBytes[url] = bytes;
      trackFetch(url, bytes);
      addDebug(`AUDIO ${(bytes/1024).toFixed(1)}KB ${url.split("/").slice(-1)[0]}`);
    }
  }
  if (bootAssetsMs === null) {
    bootAssetsMs = performance.now() - bootT0;
    addDebug(`BOOT: assets ready T+${bootAssetsMs.toFixed(0)}ms`);
  }
}

function setAudioSrc(el, url) {
  if (el.src !== location.origin + url) el.src = url;
}

// ── Scenario transitions ──────────────────────────────────────────────────────

const SCENARIO_ORDER = ["all_clear", "minor_warning", "moderate_warning", "major_warning"];

function handleScenarioTransition(newState) {
  const newIdx  = SCENARIO_ORDER.indexOf(newState.scenario);
  const prevIdx = SCENARIO_ORDER.indexOf(prevScenarioId || "all_clear");
  const escalating = newIdx > prevIdx;

  nightMode = newState.device.night_mode;
  canvas.classList.toggle("night", nightMode);
  if (!nightMode) canvas.classList.remove("night");

  if (newState.warning.siren_active) {
    setAudioSrc(audioSiren, newState.assets.siren_audio.url);
    audioSiren.play().catch(() => {});
    addDebug("SIREN start");
  } else {
    audioSiren.pause(); audioSiren.currentTime = 0;
  }

  if (escalating && newState.scenario !== "all_clear") {
    if (!newState.warning.siren_active) playSpokenWarning(newState);
  }

  if (newState.device.accessibility_mode === "blind" && escalating) {
    setTimeout(() => playSpokenWarning(newState), 500);
  }

  currentView = 0;
  prevScenarioId = newState.scenario;
}

function playSpokenWarning(st) {
  if (!st.assets.spoken_warning_audio) return;
  setAudioSrc(audioWarning, st.assets.spoken_warning_audio.url);
  audioWarning.play().catch(() => {});
  addDebug("AUDIO play " + st.assets.spoken_warning_audio.url.split("/").slice(-1)[0]);
}

// ── Polling ───────────────────────────────────────────────────────────────────

async function poll() {
  try {
    const resp = await fetchWithLatency(`/api/state?device_id=${PERSONA_ID}`);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const raw  = await resp.text();
    const data = JSON.parse(raw);

    lastJsonBytes = raw.length;
    lastSyncTime  = Date.now();
    bwWindow.push({ t: Date.now(), bytes: raw.length });
    if (fetchLog.length === 0 || fetchLog[0].label !== "state") {
      fetchLog.unshift({ ts: new Date().toISOString().substr(11,8), label: "state", bytes: raw.length, ok: raw.length <= JSON_LIMIT });
      if (fetchLog.length > 20) fetchLog.pop();
    }

    if (bootStateMs === null) {
      bootStateMs = performance.now() - bootT0;
      addDebug(`BOOT: state T+${bootStateMs.toFixed(0)}ms`);
    }

    const changed = data.last_state_change_id !== lastChangeId;
    if (changed) {
      lastChangeId = data.last_state_change_id;
      const prevId = serverState ? serverState.scenario : null;
      serverState  = data;
      await preloadAssets(data.assets);
      if (prevId !== null) handleScenarioTransition(data);
      else { prevScenarioId = data.scenario; nightMode = data.device.night_mode; }
    } else {
      serverState = data;
    }

    render();
  } catch (e) {
    addDebug("POLL ERR: " + e.message);
    if (serverState) render();
  }

  const isActive = serverState && serverState.scenario !== "all_clear";
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, isActive ? POLL_ACTIVE : POLL_QUIET);
}

// ── Input ─────────────────────────────────────────────────────────────────────

function pressButton(which) {
  if (!serverState) return;
  const { warning, assets, device } = serverState;

  const flash = (id) => {
    const el = document.getElementById(id);
    el.classList.add("pressed");
    setTimeout(() => el.classList.remove("pressed"), 120);
  };

  if (device.accessibility_mode === "blind") {
    const key = ["", "ack", "next", "repeat"][which];
    const a = assets[`button_${key}_audio`];
    if (a) { setAudioSrc(audioButton, a.url); audioButton.play().catch(() => {}); }
  }

  if (which === 1) {
    flash("btn-left");
    if (warning.siren_active) {
      fetchWithLatency(`/api/device/ack?device_id=${PERSONA_ID}`, { method: "POST" })
        .then(() => {
          audioSiren.pause(); audioSiren.currentTime = 0;
          addDebug("ACK sent → spoken warning queued");
          if (serverState) playSpokenWarning(serverState);
          poll();
        });
    }
  } else if (which === 2) {
    flash("btn-mid");
    if (serverState.scenario !== "all_clear") { currentView = (currentView + 1) % 3; render(); }
  } else if (which === 3) {
    flash("btn-right");
    if (serverState.scenario !== "all_clear") playSpokenWarning(serverState);
  }
}

document.addEventListener("keydown", (e) => {
  if      (e.key === "1")           pressButton(1);
  else if (e.key === "2")           pressButton(2);
  else if (e.key === "3")           pressButton(3);
  else if (e.key === "d" || e.key === "D") toggleDebug();
  else if (e.key === "q" || e.key === "Q") toggleRgb565();
});

document.getElementById("btn-left").addEventListener("click",  () => pressButton(1));
document.getElementById("btn-mid").addEventListener("click",   () => pressButton(2));
document.getElementById("btn-right").addEventListener("click", () => pressButton(3));

// ── RGB565 toggle ─────────────────────────────────────────────────────────────

function toggleRgb565() {
  rgb565Preview = !rgb565Preview;
  addDebug(`RGB565 preview ${rgb565Preview ? "ON  (press Q to off)" : "OFF"}`);
  render();
}

// ── Debug overlay ─────────────────────────────────────────────────────────────

function toggleDebug() {
  debugVisible = !debugVisible;
  document.getElementById("debug-overlay").classList.toggle("hidden", !debugVisible);
  if (debugVisible) refreshDebugOverlay();
}

function addDebug(msg) {
  const ts = new Date().toISOString().substr(11, 8);
  const entry = `[${ts}] ${msg}`;
  // avoid duplicate state lines
  if (document.getElementById("debug-log").firstChild &&
      document.getElementById("debug-log").firstChild.textContent === entry) return;
  const div = document.createElement("div");
  div.textContent = entry;
  const log = document.getElementById("debug-log");
  log.prepend(div);
  while (log.children.length > 40) log.lastChild.remove();
}

function ck(ok) { return ok ? "✓" : "✗"; }
function col(ok) { return ok ? "color:#0f0" : "color:#f44"; }

function refreshDebugOverlay() {
  const memB   = residentBytes();
  const memOk  = memB <= MEM_LIMIT;
  const memWrn = memB > MEM_WARN;
  const jsonOk = lastJsonBytes <= JSON_LIMIT;
  const bwKB   = rollingBwKBperMin();
  const views  = viewsInfo();
  const lang   = serverState ? serverState.device.language : "?";
  const mode   = serverState ? serverState.device.text_render_mode : "?";
  const changeId = serverState ? serverState.last_state_change_id : "?";
  const changeAt = serverState ? serverState.scenario_changed_at.substr(11, 8) : "?";

  const lines = [
    `<b style="color:#0cf">═══ DEBUG ═══════════════════════════</b>`,
    `<span style="${col(true)}">BUFFER  : 480×320 ✓</span>`,
    `<span style="${col(memOk && !memWrn)}">${memWrn ? "⚠" : ""}MEM     : ${(memB/1024).toFixed(0)}KB / 2048KB ${ck(memOk)}</span>`,
    `<span style="${col(jsonOk)}">JSON    : ${lastJsonBytes} B  ${ck(jsonOk)}</span>`,
    `DRAW    : ${drawTimeLast.toFixed(1)}ms last / ${drawTimeWorst.toFixed(1)}ms worst`,
    `BW      : ${bwKB.toFixed(1)} KB/min  (60s rolling)`,
    `<span style="${col(views.cached === views.total)}">VIEWS   : ${views.cached}/${views.total} cached ${ck(views.cached === views.total)}</span>`,
    `NETWORK : ${REALISTIC_NETWORK ? '<span style="color:#fa0">realistic mode ON</span>' : "direct (add ?realistic_network=1)"}`,
    `LANG    : ${lang} (${mode}) ✓`,
    `LAST CHG: id=${changeId} @ ${changeAt}`,
    `RGB565  : preview ${rgb565Preview ? '<span style="color:#fa0">ON (Q off)</span>' : "off (Q on)"}`,
    ``,
    `<b>FETCH LOG (last 5):</b>`,
    ...fetchLog.slice(0, 5).map(f =>
      `<span style="${f.ok ? "" : "color:#f44"}">  ${f.ts}  ${f.label.padEnd(22)} ${(f.bytes/1024).toFixed(1)}KB ${f.ok ? "" : "⚠"}</span>`
    ),
    `<b style="color:#0cf">══════════════════════════════════════</b>`,
  ];

  document.getElementById("debug-stats").innerHTML = lines.join("<br>");
}

// ── Boot ──────────────────────────────────────────────────────────────────────

document.title = `Device: ${PERSONA_ID}`;
addDebug(`BOOT: page loaded T+0ms — ${PERSONA_ID}`);
if (REALISTIC_NETWORK) addDebug("NETWORK: realistic mode ON (80ms ± 50ms jitter)");
renderBooting();
poll();
