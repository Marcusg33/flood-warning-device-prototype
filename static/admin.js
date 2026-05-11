const PERSONAS = [
  { id: "persona_en_lowground",  label: "Alex (English, low ground)" },
  { id: "persona_zh_lowground",  label: "Mei (Chinese, low ground)" },
  { id: "persona_vi_midground",  label: "Linh (Vietnamese, mid ground)" },
  { id: "persona_blind_en",      label: "Sam (English, blind mode)" },
  { id: "persona_en_highground", label: "Jordan (English, high ground)" },
];

let currentScenario = null;

function log(msg) {
  const ts = new Date().toISOString().substr(11, 8);
  const el = document.getElementById("log");
  const div = document.createElement("div");
  div.textContent = `[${ts}] ${msg}`;
  el.prepend(div);
  if (el.children.length > 40) el.lastChild.remove();
}

function setActive(scenario_id) {
  document.querySelectorAll(".scenario-btn").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.id === scenario_id);
  });
  document.getElementById("current-scenario").textContent = scenario_id.toUpperCase().replace(/_/g, " ");
  currentScenario = scenario_id;
}

async function trigger(scenario_id) {
  try {
    const resp = await fetch("/api/admin/trigger", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario: scenario_id }),
    });
    const data = await resp.json();
    setActive(scenario_id);
    document.getElementById("change-id").textContent = `Change ID: ${data.change_id}`;
    document.getElementById("changed-at").textContent = `Changed: ${new Date().toLocaleTimeString()}`;
    log(`Triggered: ${scenario_id} (change ${data.change_id})`);
  } catch (e) {
    log(`ERROR: ${e.message}`);
  }
}

async function pollState() {
  try {
    const resp = await fetch("/api/state?device_id=persona_en_lowground");
    const data = await resp.json();
    if (data.scenario !== currentScenario) setActive(data.scenario);
    document.getElementById("change-id").textContent = `Change ID: ${data.last_state_change_id}`;
  } catch (e) {}
  setTimeout(pollState, 3000);
}

// Setup buttons
document.querySelectorAll(".scenario-btn").forEach(btn => {
  btn.addEventListener("click", () => trigger(btn.dataset.id));
});

// Render device links
const linksEl = document.getElementById("device-links");
PERSONAS.forEach(p => {
  const a = document.createElement("a");
  a.href = `/device?id=${p.id}`;
  a.target = "_blank";
  a.textContent = `${p.label}  →  /device?id=${p.id}`;
  linksEl.appendChild(a);
});

log("Admin panel ready");
pollState();
