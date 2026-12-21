// Pick & Place ABCD web demo: one shared robot. The 3D view is the live project's viewer (served from its
// checkout under /live/); this page adds the four stations and the command panel.
import * as THREE from "/live/vendor/three/three.module.min.js";
import { RoundedBoxGeometry } from "/live/vendor/three/RoundedBoxGeometry.js";
import { Viewer } from "/live/viewer3d.js";
import { createDrive } from "./drive.js";

const $ = (id) => document.getElementById(id);
const els = {
  view: $("view"), loading: $("loading"), legend: $("legend"), toast: $("toast"), status: $("status"),
  statusText: $("status-text"), form: $("instruct"), text: $("text"), send: $("send"), chips: $("chips"),
  newBlock: $("new-block"), steps: $("steps"), planSource: $("plan-source"), result: $("result"),
  history: $("history"), tally: $("tally"), plannerNote: $("planner-note"), resume: $("resume"),
};
const STEP_DETAIL = ["the block", "turn and grasp", "swing and set down", "arm home, hand clear"];
const PING_MS = 20000;
// ?quality=high|low fixes the 3D view's quality (the README's replay renders use high); otherwise it adapts.
const QUALITY = ["high", "low"].find((q) => q === new URLSearchParams(location.search).get("quality")) ?? "auto";
const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";

let ws = null, viewer = null, sceneKey = null, stationViz = new Map(), status = {}, retry = 0, pingTimer = null;
let tally = { done: 0, stopped: 0, refused: 0 };
const drive = createDrive({ send, toast, onChange: () => refreshStatus() });
const pending = { text: null };

// ------------------------------------------------------------------ connection
function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => {
    retry = 0;
    ws.send(JSON.stringify({ type: "hello", token, client: "abcd-web/1" }));
    clearInterval(pingTimer);
    pingTimer = setInterval(() => ws?.readyState === 1 && ws.send('{"type":"ping"}'), PING_MS);
  };
  ws.onmessage = (e) => {
    let msg;
    try { msg = JSON.parse(e.data); } catch { return; }
    dispatch(msg);
  };
  ws.onclose = (e) => {
    clearInterval(pingTimer);
    drive.disconnect();
    setControls(false);
    if (e.reason === "token") return setPill("bad", "Link not valid");
    if (e.reason === "idle") {           // no command for a while: stay closed so the app can scale to zero
      setPill("wait", "Paused while idle");
      els.resume.hidden = false;
      return;
    }
    if (e.code === 1013) setPill("bad", "Full: retrying…");
    else setPill("wait", "Reconnecting…");
    retry = Math.min(retry + 1, 6);
    setTimeout(connect, 500 * 2 ** retry);
  };
}

function send(msg) {
  if (ws?.readyState === 1) ws.send(JSON.stringify(msg));
}

// ------------------------------------------------------------------ messages
// Each message type names its handler explicitly; an unknown type is ignored.
function dispatch(msg) {
  switch (msg?.type) {
    case "scene": return on.scene(msg);
    case "state": return on.state(msg);
    case "status": return on.status(msg);
    case "command": return on.command(msg);
    case "plan": return on.plan(msg);
    case "step": return on.step(msg);
    case "result": return on.result(msg);
    case "block": return on.block(msg);
    case "manual": return drive.manual(msg);
    case "drive": return drive.you(!!msg.you);
    case "error": return on.error(msg);
    default: return undefined;   // pong and anything unknown
  }
}

const on = {
  scene(msg) {
    const key = JSON.stringify(msg.stations);
    if (viewer && key === sceneKey) return;
    sceneKey = key;
    viewer?.dispose();
    els.view.replaceChildren();
    els.loading.hidden = false;
    viewer = new Viewer(els.view, msg, {
      onFirstFrame: () => { els.loading.hidden = true; },
      onFail: (err) => { els.loading.hidden = false; els.loading.textContent = `3D view unavailable: ${err.message}`; },
    }, QUALITY);
    viewer.load((f) => { els.loading.textContent = `Loading the robot… ${Math.round(f * 100)}%`; })
      .then(() => addStations(msg.stations))
      .catch((err) => { els.loading.textContent = `3D view unavailable: ${err.message}`; });
    buildLegend(msg.stations);
  },
  state(msg) { viewer?.push(msg); },
  status(msg) {
    status = msg;
    const p = msg.planner || {};
    refreshStatus();
    highlight(msg.block_at, null);
    els.plannerNote.textContent = p.mode === "service"
      ? (p.healthy ? `Sentences are read by the planner service${p.version ? ` v${p.version}` : ""}.`
        : "Planner service unavailable: the robot's built-in rules read sentences (labelled “fallback”).")
      : "Sentences are read by the robot's built-in rule planner.";
  },
  command(msg) {
    resetSteps();
    els.result.hidden = true;
    els.planSource.textContent = "planning…";
    els.planSource.dataset.tone = "";
    pending.text = msg.text;
    toast(`“${msg.text}”`);
  },
  plan(msg) {
    if (!msg.steps?.length) {
      els.planSource.textContent = `${msg.source} · refused`;
      return;
    }
    const place = msg.steps.find((s) => s.action === "PLACE");
    els.planSource.textContent = `${msg.source === "planner" ? "planner" : msg.source}${msg.source === "fallback" ? " (rules)" : ""} · ${Math.round(msg.seconds * 1000)} ms`;
    els.planSource.dataset.tone = msg.source === "fallback" ? "watch" : "ok";
    const items = els.steps.children;
    msg.steps.forEach((s, i) => {
      if (!items[i]) return;
      items[i].dataset.status = s.status || "pending";
      if (s.action === "PLACE" && s.station) items[i].querySelector(".step-detail").textContent = `at ${letter(s.station)}`;
    });
    if (place) highlight(status.block_at, place.station);
  },
  step(msg) {
    const li = els.steps.children[msg.index];
    if (li) li.dataset.status = msg.status;
  },
  result(msg) {
    const ok = msg.outcome === "success";
    const refused = msg.refused;
    els.result.hidden = false;
    els.result.dataset.tone = ok ? "ok" : refused ? "watch" : "bad";
    els.result.replaceChildren();
    const head = ok
      ? `Done: the block is at ${letter(msg.destination)}.`
      : refused ? "Not moved: the instruction was refused." : `Stopped (${msg.stage}).`;
    els.result.append(head);
    const small = document.createElement("small");
    small.textContent = ok
      ? `Found at ${letter(msg.found_at)} · ${msg.robot_seconds.toFixed(1)} s of robot time`
      : (msg.reason || "");
    els.result.append(small);
    if (refused && els.planSource.textContent === "planning…") els.planSource.textContent = "refused";
    if (ok) tally.done += 1; else if (refused) tally.refused += 1; else tally.stopped += 1;
    els.tally.textContent = `${tally.done} done · ${tally.refused} refused · ${tally.stopped} stopped`;
    addHistory(msg, ok, refused);
    highlight(msg.block_at, null);
  },
  block(msg) {
    highlight(msg.station, null);
    if (msg.reason !== "new") toast(`The world was reset (${msg.reason}). The block is at ${letter(msg.station)}.`);
  },
  error(msg) { toast(msg.message); },
};

// ------------------------------------------------------------------ the scene's stations
function srgb(rgba) { return new THREE.Color().setRGB(rgba[0], rgba[1], rgba[2], THREE.SRGBColorSpace); }

function labelSprite(text, colour) {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  g.fillStyle = "rgba(12,14,17,0.78)";
  g.beginPath(); g.arc(64, 64, 54, 0, Math.PI * 2); g.fill();
  g.lineWidth = 6; g.strokeStyle = colour; g.stroke();
  g.fillStyle = "#e9ebef"; g.font = "600 64px system-ui, sans-serif";
  g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(text, 64, 68);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthWrite: false, transparent: true }));
  s.scale.set(0.085, 0.085, 1);
  return s;
}

function addStations(stations) {
  const world = viewer?.world;
  if (!world) return;
  stationViz.clear();
  for (const s of stations) {
    const colour = srgb(s.rgba);
    const outline = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints(s.box.map(([x, y]) => new THREE.Vector3(x, y, 0.0008))),
      new THREE.LineBasicMaterial({ color: colour.clone().lerp(new THREE.Color(0x5d6b7d), 0.55), transparent: true, opacity: 0.7 }));
    world.add(outline);
    const area = new THREE.Mesh(
      new THREE.ShapeGeometry(new THREE.Shape(s.box.map(([x, y]) => new THREE.Vector2(x, y)))),
      new THREE.MeshStandardMaterial({ color: 0x323b47, roughness: 0.85, transparent: true, opacity: 0.35 }));
    area.position.z = 0.0005;
    area.receiveShadow = true;
    world.add(area);
    const [w, h] = s.drop.size;
    const tile = new THREE.Mesh(new RoundedBoxGeometry(w, h, 0.003, 2, 0.0015),
      new THREE.MeshStandardMaterial({ color: colour.clone().multiplyScalar(0.8), roughness: 0.5,
                                       emissive: colour, emissiveIntensity: 0.06 }));
    tile.position.set(s.drop.center[0], s.drop.center[1], 0);
    tile.rotation.z = s.drop.yaw;
    tile.receiveShadow = true;
    world.add(tile);
    const label = labelSprite(s.letter, `#${colour.getHexString(THREE.SRGBColorSpace)}`);
    label.position.set(s.label[0], s.label[1], 0.05);
    world.add(label);
    stationViz.set(s.name, { outline, tile, colour });
  }
  highlight(status.block_at, null);
}

function highlight(blockAt, target) {
  for (const [name, v] of stationViz) {
    const on = name === target;
    v.tile.material.emissiveIntensity = on ? 0.5 : 0.06;
    v.outline.material.opacity = on ? 1 : 0.7;
  }
  for (const span of els.legend.children) {
    span.dataset.role = span.dataset.name === target ? "target" : span.dataset.name === blockAt ? "block" : "";
  }
}

function buildLegend(stations) {
  els.legend.replaceChildren(...stations.map((s) => {
    const span = document.createElement("span");
    span.dataset.name = s.name;
    const i = document.createElement("i");
    i.style.background = `#${srgb(s.rgba).getHexString(THREE.SRGBColorSpace)}`;
    span.append(i, `Station ${s.letter}`);
    return span;
  }));
}

// ------------------------------------------------------------------ panel
const letter = (station) => (station ? station.replace("STATION_", "") : "?");

function setPill(tone, text) {
  els.status.dataset.tone = tone;
  els.statusText.textContent = text;
}

function refreshStatus() {
  const msg = status;
  if (ws?.readyState !== 1) return;
  if (!msg.ready) setPill("wait", "Robot starting…");
  else if (drive.mine) setPill("busy", "You are driving");
  else if (msg.driving) setPill("busy", "Someone is driving");
  else if (msg.busy) setPill("busy", "Robot working");
  else setPill("ok", `Ready · ${msg.viewers} watching`);
  setControls(!!msg.ready && !msg.busy);
  const note = !msg.ready ? "The robot is starting."
    : drive.mine ? ""
      : msg.driving ? "Someone else is driving. You can take the controls when they hand back."
        : msg.busy ? "The robot is busy with a command; take the controls when it is done."
          : "Take the controls to move the arm yourself. Typed commands wait until you hand back.";
  drive.enable(!!msg.ready && !msg.busy && !msg.driving, note);
}

function setControls(enabled) {
  els.text.disabled = els.send.disabled = !enabled;
  for (const b of els.chips.querySelectorAll("button")) {
    b.disabled = !enabled || (b.dataset.to && `STATION_${b.dataset.to}` === status.block_at);
  }
}

function resetSteps() {
  [...els.steps.children].forEach((li, i) => {
    li.dataset.status = "pending";
    li.querySelector(".step-detail").textContent = STEP_DETAIL[i];
  });
}

function addHistory(msg, ok, refused) {
  els.history.querySelector(".empty")?.remove();
  const li = document.createElement("li");
  const mark = document.createElement("span");
  mark.className = `mark ${ok ? "ok" : refused ? "watch" : "bad"}`;
  mark.textContent = ok ? "✓" : refused ? "–" : "✕";
  const what = document.createElement("span");
  what.className = "what";
  what.textContent = msg.text || pending.text || "";
  what.title = msg.reason || "";
  const meta = document.createElement("span");
  meta.className = "meta";
  meta.textContent = ok ? `${letter(msg.found_at)}→${letter(msg.destination)} ${msg.robot_seconds.toFixed(0)}s`
    : refused ? (msg.error_code || "refused") : msg.stage;
  li.append(mark, what, meta);
  els.history.prepend(li);
  while (els.history.children.length > 30) els.history.lastChild.remove();
}

let toastTimer = null;
function toast(text) {
  els.toast.textContent = text;
  els.toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => els.toast.classList.remove("show"), 3200);
}

els.form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = els.text.value.trim();
  if (!text) return;
  send({ type: "instruct", text });
  els.text.value = "";
});
els.chips.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b || b.disabled) return;
  if (b === els.newBlock) send({ type: "new_block", station: null });
  else send({ type: "instruct", text: `move the block to station ${b.dataset.to}` });
});

els.resume.addEventListener("click", () => {
  els.resume.hidden = true;
  retry = 0;
  setPill("wait", "Connecting…");
  connect();
});
connect();
