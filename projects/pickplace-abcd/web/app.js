// Pick & Place ABCD web demo: every visitor gets their own robot (a line forms when all are in use). The 3D view is the live project's viewer (served from its
// checkout under /live/); this page adds the four stations, an orbit camera, a live readout and the panel.
import * as THREE from "/live/vendor/three/three.module.min.js";
import { RoundedBoxGeometry } from "/live/vendor/three/RoundedBoxGeometry.js";
import { DriveViewer } from "./viewer.js";
import { createOrbit, linkYaw } from "./camera.js";
import { createDrive } from "./drive.js";

const $ = (id) => document.getElementById(id);
const els = {
  view: $("view"), loading: $("loading"), legend: $("legend"), toast: $("toast"), status: $("status"),
  statusText: $("status-text"), form: $("instruct"), text: $("text"), send: $("send"), chips: $("chips"),
  newBlock: $("new-block"), steps: $("steps"), planSource: $("plan-source"), result: $("result"),
  history: $("history"), tally: $("tally"), plannerNote: $("planner-note"), resume: $("resume"),
  loadingText: $("loading-text"), loadingBar: $("loading-bar"), views: $("views"), follow: $("follow"),
  resetView: $("reset-view"), orbitHint: $("orbit-hint"), hud: $("hud"), hudStation: $("hud-station"),
  hudHand: $("hud-hand"), hudWrist: $("hud-wrist"), hudGrip: $("hud-grip"),
};
const VIEW_CYCLE = ["front", "A", "B", "C", "D", "top"];
const TCP_OFFSET = 0.105;            // panda_hand -> the point between the fingertips (the URDF's grasp target)
const HAND_LINK = 8;                 // VISUAL_LINKS: panda_hand
const STEP_DETAIL = ["the block", "turn and grasp", "swing and set down", "arm home, hand clear"];
const PING_MS = 20000;
// ?quality=high|low fixes the 3D view's quality (the README's replay renders use high); otherwise it adapts.
const QUALITY = ["high", "low"].find((q) => q === new URLSearchParams(location.search).get("quality")) ?? "auto";
const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";

let ws = null, viewer = null, sceneKey = null, stationViz = new Map(), status = {}, retry = 0, pingTimer = null;
let queued = 0;                      // > 0: every robot is in use and this page is that number in line
let viewSettled = false;             // the 3D view draws smoothly: only then are the controls offered (F25)
let tally = { done: 0, stopped: 0, refused: 0 };
const orbit = createOrbit(() => viewer?.camera, els.view, { onChange: renderViewbar });
const drive = createDrive({
  send, toast, onChange: () => { refreshStatus(); renderHud(); },
  view: () => orbit.heading(), armYaw: () => orbit.armYaw,
});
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
    queued = 0;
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
    case "queue": return on.queue(msg);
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
  queue(msg) {
    const position = Number(msg.position) || 1;
    const robots = Number(msg.robots) || 0;
    queued = position;
    status = {};
    setPill("wait", `In line · number ${position}`);
    setControls(false);
    drive.enable(false, "Your robot starts as soon as one is free.");
    if (!viewer) {
      els.loading.hidden = false;
      els.loadingText.textContent = `All ${robots} robots are in use. You are number ${position} in line; `
        + "your own robot starts as soon as one is free.";
    }
  },
  scene(msg) {
    const key = JSON.stringify(msg.stations);
    if (viewer && key === sceneKey) return;
    sceneKey = key;
    viewer?.dispose();
    viewSettled = false;
    els.view.replaceChildren();
    els.loading.hidden = false;
    els.loading.classList.remove("failed");
    viewer = new DriveViewer(els.view, msg, {
      onFirstFrame: () => { els.loading.hidden = true; },
      onSettled: () => { viewSettled = true; refreshStatus(); },
      onDisplay: (state) => { orbit.setArm(state.links); live = state; renderHud(); },
      onRender: () => orbit.apply(),
      onFail: (err) => loadFailed(err),
    }, QUALITY);
    orbit.apply();
    viewer.load((f) => {
      els.loadingText.textContent = "Loading the robot…";
      els.loadingBar.style.transform = `scaleX(${Math.max(0.04, f)})`;
    }).then(() => addStations(msg.stations)).catch(loadFailed);
    orbit.setStations(msg.stations);
    drive.setStations(msg.stations.map((s) => ({ letter: s.letter, colour: `#${srgb(s.rgba).getHexString(THREE.SRGBColorSpace)}` })));
    buildLegend(msg.stations);
  },
  state(msg) { viewer?.push(msg); },
  status(msg) {
    status = msg;
    queued = 0;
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
    const turn = msg.turn;                 // the long way round is said, never left to look like a mistake
    if (turn?.long_way) {
      const li = [...items].find((_, i) => msg.steps[i]?.action === "PLACE");
      if (li) li.querySelector(".step-detail").textContent = `at ${letter(turn.to)} · long way`;
      toast(`${letter(turn.from)} to ${letter(turn.to)}: the arm turns ${turn.deg}° the long way round. `
        + `The short way (${turn.shortest_deg}°) passes behind the robot, where its base joint stops.`, "watch", 8000);
    }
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
  error(msg) { toast(msg.message, "watch"); },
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
    const word = document.createElement("span");
    word.className = "lw";
    word.textContent = "Station ";
    span.append(i, word, s.letter);
    return span;
  }));
}

function loadFailed(err) {
  els.loading.hidden = false;
  els.loading.classList.add("failed");
  els.loadingText.textContent = `3D view unavailable: ${err.message}`;
  viewSettled = true;                  // nothing more to wait for: never lock the controls behind a failed view
  refreshStatus();
}

// ------------------------------------------------------------------ camera bar and live readout
function renderViewbar() {
  const cur = orbit.current();
  for (const b of els.views.querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.view === cur ? "true" : "false");
  els.follow.setAttribute("aria-pressed", orbit.follow ? "true" : "false");
}
els.views.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) orbit.view(b.dataset.view);
});
els.follow.addEventListener("click", () => orbit.setFollow(!orbit.follow));
els.resetView.addEventListener("click", () => orbit.reset());
window.addEventListener("keydown", (e) => {
  if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
  if (e.code === "KeyF") orbit.setFollow(!orbit.follow);
  else if (e.code === "KeyR") orbit.reset();
  else if (e.code === "KeyV") {
    const i = VIEW_CYCLE.indexOf(orbit.current());
    orbit.view(VIEW_CYCLE[(i + 1) % VIEW_CYCLE.length]);
  }
});
let hintShown = true;
try { hintShown = localStorage.getItem("abcd.orbited") !== "1"; } catch { /* private mode */ }
els.orbitHint.hidden = !hintShown;
els.view.addEventListener("pointerdown", () => {
  if (!hintShown) return;
  hintShown = false;
  els.orbitHint.classList.add("gone");
  try { localStorage.setItem("abcd.orbited", "1"); } catch { /* private mode */ }
}, { once: true });

let live = null;
function renderHud() {
  const m = drive.status;
  const on = !!m.on;
  els.hud.hidden = !on;
  if (!on) return;
  const yaw = THREE.MathUtils.radToDeg(orbit.armYaw);
  els.hudStation.textContent = m.mode !== "turn" ? `Station ${letter(m.station)}`
    : m.goal ? `Gliding onto ${letter(m.goal)} · ${Math.round(yaw)}°` : `Turning · ${Math.round(yaw)}°`;
  els.hudWrist.textContent = `${Math.round(m.wrist_deg ?? 0)}°`;
  els.hudGrip.textContent = m.holding ? "Holding the block" : m.gripper_closed ? "Closed" : "Open";
  els.hudGrip.dataset.tone = m.holding ? "ok" : m.gripper_closed ? "watch" : "";
  const hand = live?.links?.[HAND_LINK];
  if (hand) {
    const q = new THREE.Quaternion(hand[3], hand[4], hand[5], hand[6]);
    const tip = new THREE.Vector3(0, 0, TCP_OFFSET).applyQuaternion(q).add(new THREE.Vector3(hand[0], hand[1], hand[2]));
    els.hudHand.textContent = `reach ${Math.round(Math.hypot(tip.x, tip.y) * 100)} · height ${Math.max(0, Math.round(tip.z * 100))} cm`;
  }
}

// ------------------------------------------------------------------ panel
const letter = (station) => (station ? station.replace("STATION_", "") : "?");

function setPill(tone, text) {
  els.status.dataset.tone = tone;
  els.statusText.textContent = text;
}

function refreshStatus() {
  const msg = status;
  if (ws?.readyState !== 1 || queued) return;
  if (!msg.ready) setPill("wait", "Starting your robot…");
  else if (drive.mine) setPill("busy", "You are driving");
  else if (msg.busy) setPill("busy", "Robot working");
  else setPill("ok", "Ready · your own robot");
  setControls(!!msg.ready && !msg.busy);
  const note = !msg.ready ? "Your robot is starting."
    : drive.mine ? ""
      : msg.busy ? "The robot is busy with a command; take the controls when it is done."
        : !viewSettled ? "The 3D view is getting ready; you can take the controls in a moment."
          : "Take the controls to move the arm yourself. Typed commands wait until you hand back.";
  drive.enable(!!msg.ready && !msg.busy && !msg.driving && viewSettled, note);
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
function toast(text, tone = "", ms = 3200) {
  els.toast.textContent = text;
  els.toast.dataset.tone = tone;
  els.toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => els.toast.classList.remove("show"), ms);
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
renderViewbar();
