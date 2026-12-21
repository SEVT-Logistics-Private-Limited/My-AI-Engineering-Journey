// Pick-and-place remote control: the scene in, control names out.
// Protocol v1 (src/pickplace/remote/protocol.py). Keyboard, touch and gamepad all
// send the same control names; the server turns them into robot motion.
// The page draws the scene itself in 3D (viewer3d.js) where WebGL 2 works, and
// falls back to the server's video frames otherwise (or with ?view=video).
// "Watch the AI": the trained policies can drive instead; the page then shows what
// they are doing, and the frames their camera sees. Moving or gripping takes over.

import { Instructions } from "./plan.js";

const PROTOCOL_VERSION = 1;
const HEARTBEAT_MS = 100;            // the held set is resent this often; the server stops the arm after 300 ms of silence
const PING_MS = 2000;
const BACKOFF_MIN_MS = 500;
const BACKOFF_MAX_MS = 8000;
const BUSY_BACKOFF_MS = 4000;        // first retry when the server or room is full
const STICK_DEADZONE = 0.22;         // touch stick, as a fraction of its radius
const GAMEPAD_DEADZONE = 0.15;
const SPEED_LEVELS = 3;
const CONTROL_ORDER = ["forward", "back", "left", "right", "up", "down"];
const KEYMAP = {
  KeyW: "forward", KeyS: "back", KeyA: "left", KeyD: "right", KeyE: "up", KeyQ: "down",
  ArrowUp: "forward", ArrowDown: "back", ArrowLeft: "left", ArrowRight: "right",
};
// Eight stick sectors, counter-clockwise from screen-right.
const SECTORS = [["right"], ["forward", "right"], ["forward"], ["forward", "left"], ["left"],
                 ["back", "left"], ["back"], ["back", "right"]];
const OUTCOMES = {
  SUCCESS: "Placed on the goal",
  RELEASED_TOO_HIGH: "Dropped from too high",
  TOPPLED: "The cube toppled over",
  LEFT_WORKSPACE: "The cube left the table",
  PICK_FAILED: "The pick didn't lift the cube",
  PLAN_FAILED: "The plan didn't work out",
  NOT_RELEASED: "Never let go of the cube",
  NOT_AT_REST: "The cube was still moving",
  MISSED_GOAL: "Set down off the goal",
  TIMEOUT: "Out of time",
};
const AI_PHASES = { pick: "picking up the cube", place: "placing it on the goal" };
const CAM_MODES = { seen: "Cube seen", in_hand: "Cube in hand", hidden: "Cube hidden" };
const ERRORS = {
  bad_token: "Wrong or missing token. Open the full link you were given.",
  token_required: "This server has no token, so it refuses connections through a tunnel. Its owner needs to restart it with TELEOP_TOKEN set.",
  version_mismatch: "This page is out of date. Reload it.",
  bad_room: "That room name is not valid (use a-z, 0-9 and -).",
  hello_required: "The server did not understand this page. Reload it.",
  server_full: "All robots are in use. Yours starts as soon as one is free.",
  reclaimed: "Your robot was handed to a new visitor after 2 minutes unused. Reload the page for a new one.",
  room_full: "This room is full.",
  too_many_connections: "Too many pages open from your network. Close one and this page reconnects.",
  worker_crashed: "The simulation stopped.",
  rate_limited: "Too many messages.",
  too_slow: "The connection is too slow.",
  silent: "The connection timed out.",
  hello_timeout: "The connection timed out.",
  server_shutdown: "The server is restarting.",
  replaced: "This page was opened again in another tab or window. Reload to drive from here.",
};
const FATAL_CLOSE = new Set([4400, 4401, 4409, 4410]);   // a retry cannot fix these (4410: handed on, unused)
const STATE_ACK_EVERY = 2;                         // 3D view: acknowledge every second state (cumulative)

const $ = (id) => document.getElementById(id);
const ui = {
  app: $("app"), statusText: $("status-text"), canvas: $("video"), overlay: $("overlay"),
  overlayText: $("overlay-text"), gripper: $("hud-gripper"), speed: $("hud-speed"), lifted: $("hud-lifted"),
  goal: $("hud-goal"), height: $("hud-height"), paused: $("hud-paused"), limit: $("hud-limit"), banner: $("banner"),
  bannerTitle: $("banner-title"), bannerSub: $("banner-sub"), ping: $("m-ping"), delay: $("m-delay"),
  fps: $("m-fps"), help: $("help"), helpBtn: $("help-btn"), helpClose: $("help-close"), stick: $("stick"),
  knob: $("knob"), grip: $("grip"), speedBtn: $("speed-btn"), view3d: $("view3d"),
  aiBar: $("ai-bar"), aiPhase: $("ai-phase"), aiMeta: $("ai-meta"), camToggle: $("cam-toggle"),
  robotCam: $("robot-cam"), camCanvas: $("robot-cam-canvas"), camMode: $("cam-mode"),
  aiButtons: document.querySelectorAll("[data-autopilot]"),
};
const ctx = ui.canvas.getContext("2d", { alpha: false });
const instructions = new Instructions({ send: (msg) => send(msg), canControl: () => canControl() });
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// ---------------------------------------------------------------- the link
const storage = {
  get(key) { try { return sessionStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { sessionStorage.setItem(key, value); } catch { /* storage blocked */ } },
};

// The token comes from the link: #token=... (never sent to any server) or ?token=...
// It is moved out of the address bar so it isn't shared by accident, and kept
// for this tab so a reload still works.
function privateRoom() {
  const kept = storage.get("room");
  if (kept && /^t-[a-z0-9]{12}$/.test(kept)) return kept;
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  const room = `t-${Array.from(bytes, (b) => "abcdefghijklmnopqrstuvwxyz0123456789"[b % 36]).join("")}`;
  storage.set("room", room);
  return room;
}

function readLink() {
  const hash = new URLSearchParams(location.hash.slice(1));
  const query = new URLSearchParams(location.search);
  let token = hash.get("token") ?? query.get("token");
  // Every tab gets its own robot: a private room kept for the tab (a reload resumes it). ?room=<name> or
  // #room=<name> shares one room between people on purpose.
  const room = hash.get("room") ?? query.get("room") ?? privateRoom();
  const view = hash.get("view") ?? query.get("view");
  const quality = hash.get("quality") ?? query.get("quality") ?? "auto";   // auto | high | low (3D view)
  if (token !== null) {
    storage.set("token", token);
    hash.delete("token");
    query.delete("token");
    const q = query.toString(), h = hash.toString();
    history.replaceState(null, "", location.pathname + (q ? `?${q}` : "") + (h ? `#${h}` : ""));
  } else {
    token = storage.get("token");
  }
  return { token, room, view, quality };
}

const params = readLink();

function webgl2Available() {
  try {
    return Boolean(document.createElement("canvas").getContext("webgl2"));
  } catch {
    return false;
  }
}

// One id per tab, kept across reloads and reconnects, so a dropped driver gets the seat back.
function tabId() {
  let id = storage.get("resume");
  if (!id) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));   // works on plain-http LAN pages too
    id = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    storage.set("resume", id);
  }
  return id;
}
const resumeId = tabId();
const session = {
  ws: null, attempt: 0, retryTimer: 0, retryAt: 0, closeReason: "", lastError: null,
  role: null, viewers: 0, position: null, turnEndsAt: null,
  seq: 0, speed: 2, bannerEpisode: null, bannerTimer: 0, rttMs: null, hasFrame: false,
  view: params.view !== "video" && webgl2Available() ? "3d" : "video",
  statesSinceAck: 0, loading3d: null, viewSettled: false,
  task: "place", driver: "human", aiAvailable: false, aiText: "",
  // The AI's camera inset: open by default where there is room for it; the choice is kept for the tab.
  cameraWanted: (storage.get("camera") ?? (matchMedia("(min-width: 700px)").matches ? "1" : "0")) === "1",
  cameraOn: false,                                     // what this connection asked the server for
};
let viewer = null;                                     // the 3D view, once its model has loaded
ui.app.dataset.view = session.view;

function connect() {
  clearTimeout(session.retryTimer);
  setLink("connecting", "Connecting…");
  const scheme = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${scheme}//${location.host}/ws?room=${encodeURIComponent(params.room)}`);
  ws.binaryType = "arraybuffer";
  session.ws = ws;
  session.lastError = null;
  session.hasFrame = false;
  session.cameraOn = false;                            // a new connection starts without the camera
  // acks: the server keeps at most three frames in flight, so a slow link lowers fps instead of adding lag.
  session.statesSinceAck = 0;
  ws.onopen = () => ws.send(JSON.stringify({ v: PROTOCOL_VERSION, type: "hello", token: params.token,
                                             client: "web/1.0", acks: true, resume: resumeId,
                                             view: session.view }));
  ws.onmessage = (e) => {
    if (typeof e.data === "string") onJson(JSON.parse(e.data));
    else if (e.data.byteLength && new Uint8Array(e.data, 0, 1)[0] === 0x02) onCamera(e.data);
    else onFrame(e.data);
  };
  ws.onclose = (e) => onClose(ws, e);
}

function send(msg) {
  const ws = session.ws;
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
}

function onClose(ws, e) {
  if (ws !== session.ws) return;                       // a socket we already gave up on
  session.ws = null;
  setRole(null);
  const reason = ERRORS[session.lastError] ?? "Connection lost.";
  if (FATAL_CLOSE.has(e.code)) {
    setLink("fatal", reason);
    return;
  }
  const first = e.code === 4503 ? BUSY_BACKOFF_MS : BACKOFF_MIN_MS;
  const delay = Math.min(BACKOFF_MAX_MS, first * 2 ** session.attempt) * (0.8 + Math.random() * 0.4);
  session.attempt += 1;
  session.closeReason = reason;
  session.retryAt = performance.now() + delay;
  session.retryTimer = setTimeout(connect, delay);
  setLink("closed", retryText());
}

function retryText() {
  const s = Math.max(1, Math.ceil((session.retryAt - performance.now()) / 1000));
  return `${session.closeReason} Reconnecting in ${s} s…`;
}

function onJson(msg) {
  switch (msg.type) {
    case "scene": instructions.onScene(msg); return onScene(msg);
    case "role": return onRole(msg);
    case "state": return onState(msg);
    case "episode_end": return onEpisodeEnd(msg);
    case "pong": session.rttMs = performance.now() - msg.t; return;
    case "plan_wait": case "plan": case "step": case "plan_done": case "plan_error": instructions.onMessage(msg); return;
    case "error":
      session.lastError = msg.code;
      if (!(msg.code in ERRORS)) console.warn("server:", msg.code, msg.detail ?? "");
      return;
    default: return;
  }
}

// ------------------------------------------------------------------- roles
function onRole(msg) {
  session.attempt = 0;
  setRole(msg.role);
  session.viewers = msg.viewers ?? 0;
  session.position = msg.position ?? null;
  session.reconnecting = Boolean(msg.reconnecting);
  session.turnEndsAt = msg.turn_left_s != null ? performance.now() + msg.turn_left_s * 1000 : null;
  setLink("open");
}

function setRole(role) {
  if (role !== session.role) {
    releaseAll();                                      // nothing held carries over a change of role
    latency.reset();
  }
  session.role = role;
  instructions.setRole(role);
  ui.app.dataset.role = role ?? "none";
  keepAwake(role === "controller");
  renderAiButtons();
  renderStatus();
}

function canControl() {
  return session.role === "controller" && session.ws?.readyState === WebSocket.OPEN;
}

function setLink(state, text = "") {
  ui.app.dataset.link = state;
  session.linkText = text;
  renderStatus();
}

function clock(seconds) {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function renderStatus() {
  const link = ui.app.dataset.link;
  let status = session.linkText;
  let overlay = session.linkText;
  if (link === "closed") status = overlay = retryText();
  if (link === "open") {
    overlay = !session.hasFrame ? session.loading3d ?? "Starting the simulation…"
      : session.view === "3d" && !session.viewSettled ? "Getting the 3D view ready…" : null;
    const ai = session.driver === "ai";
    if (session.role === "controller") {
      const waiting = session.viewers;
      const left = session.turnEndsAt != null && waiting > 0 ? (session.turnEndsAt - performance.now()) / 1000 : null;
      status = ai ? "AI driving" : "You're in control";   // the AI bar says how to take over
      if (left != null) status += ` · ${clock(left)} left`;
      if (waiting > 0) status += ` · ${waiting} ${left != null ? "waiting" : "watching"}`;
    } else {
      status = ai ? "Watching the AI" : "Watching";
      if (session.position) status += ` · #${session.position} in line`;
      if (session.reconnecting) status += " · the driver is reconnecting";
    }
  }
  setText(ui.statusText, status);
  ui.overlay.hidden = overlay == null;
  if (overlay != null) setText(ui.overlayText, overlay);
}

// ---------------------------------------------------------------- 3D view
// The model loads once per page; reconnects reuse it. If anything about 3D fails, the page
// reconnects asking for video instead, so people always see the arm.
function onScene(scene) {
  session.task = scene.goal ? "place" : "lift";
  if (session.view !== "3d" || viewer || session.loading3d) return;
  session.loading3d = "Loading the 3D view…";
  renderStatus();
  import("./viewer3d.js")
    .then(async ({ Viewer }) => {
      const v = new Viewer(ui.view3d, scene, {
        onFirstFrame: () => { session.hasFrame = true; renderStatus(); },
        // Held keys need smooth frames: the view is offered once it draws them (at most 5 s after the first frame).
        onSettled: () => { session.viewSettled = true; renderStatus(); },
        onDisplay: (s) => latency.onFrame(s.input_seq ?? 0),
        onRender: () => fps.tick(),
        onFail: (e) => fallbackToVideo(e),
      }, ["high", "low"].includes(params.quality) ? params.quality : "auto", { pace: true });
      viewer = v;
      await v.load((share) => {
        session.loading3d = `Loading the 3D view… ${Math.round(share * 100)}%`;
        renderStatus();
      });
      session.loading3d = null;
      ui.view3d.hidden = false;
      renderStatus();
    })
    .catch((e) => fallbackToVideo(e));
}

function fallbackToVideo(error) {
  if (session.view !== "3d") return;
  console.warn("3D view unavailable, using video:", error);
  viewer?.dispose();
  viewer = null;
  session.view = ui.app.dataset.view = "video";
  session.loading3d = null;
  session.hasFrame = false;
  ui.view3d.hidden = true;
  const ws = session.ws;
  session.ws = null;                                   // its close event is ignored: we reconnect right away
  ws?.close(1000);
  connect();
}

// ------------------------------------------------------------------ frames
// Only the newest frame is decoded: a slow device shows fewer frames, never older ones.
const frames = { next: null, busy: false };

function onFrame(buf) {
  if (session.view !== "video" || buf.byteLength < 10) return;
  const view = new DataView(buf);
  if (view.getUint8(0) !== 0x01) return;
  send({ type: "ack", seq: view.getUint32(1) });         // on arrival: the server may send the next one
  frames.next = { buf, lastInputSeq: view.getUint32(5) };
  if (!frames.busy) drawFrames();
}

const decodeJpeg = "createImageBitmap" in window
  ? (blob) => createImageBitmap(blob)
  : (blob) => new Promise((resolve, reject) => {             // older Safari
    const url = URL.createObjectURL(blob), img = new Image();
    img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("bad frame")); };
    img.src = url;
  });

async function drawFrames() {
  frames.busy = true;
  while (frames.next) {
    const { buf, lastInputSeq } = frames.next;
    frames.next = null;
    try {
      const img = await decodeJpeg(new Blob([new Uint8Array(buf, 9)], { type: "image/jpeg" }));
      if (ui.canvas.width !== img.width || ui.canvas.height !== img.height) {
        ui.canvas.width = img.width;
        ui.canvas.height = img.height;
      }
      ctx.drawImage(img, 0, 0);
      img.close?.();
      latency.onFrame(lastInputSeq);
      fps.tick();
      if (!session.hasFrame) {
        session.hasFrame = true;
        renderStatus();
      }
    } catch { /* a damaged frame: skip it */ }
  }
  frames.busy = false;
}

// Delay from a key press (or release, or event) to the first frame that includes it.
const latency = {
  pending: [], samples: [],
  sent(seq) {
    this.pending.push([seq, performance.now()]);
    if (this.pending.length > 64) this.pending.shift();
  },
  onFrame(lastInputSeq) {
    const now = performance.now();
    while (this.pending.length && this.pending[0][0] <= lastInputSeq) {
      this.samples.push(now - this.pending.shift()[1]);
      if (this.samples.length > 60) this.samples.shift();
    }
  },
  median() {
    if (!this.samples.length) return null;
    const s = [...this.samples].sort((a, b) => a - b);
    return s[Math.floor(s.length / 2)];
  },
  reset() { this.pending.length = 0; },
};

const fps = {
  times: [],
  tick() { this.times.push(performance.now()); },
  value() {
    const cutoff = performance.now() - 2000;
    while (this.times.length && this.times[0] < cutoff) this.times.shift();
    return this.times.length / 2;
  },
};

// --------------------------------------------------------------------- HUD
function setText(el, text) { if (el.textContent !== text) el.textContent = text; }
function setData(el, key, value) { const v = String(value); if (el.dataset[key] !== v) el.dataset[key] = v; }

function onState(s) {
  if (session.view === "3d") {
    if (s.seq != null && ++session.statesSinceAck >= STATE_ACK_EVERY) {   // on arrival, like frames
      session.statesSinceAck = 0;
      send({ type: "ack", seq: s.seq, of: "state" });
    }
    viewer?.push(s);
  }
  session.speed = s.speed;
  const closed = s.gripper === "closed";
  setText(ui.gripper, closed ? "Gripper closed" : "Gripper open");
  setData(ui.gripper, "on", closed);
  setData(ui.grip, "closed", closed);
  setText(ui.speed, `Speed ${s.speed}`);
  setText(ui.speedBtn, `Speed ${s.speed}`);
  setText(ui.lifted, s.lifted ? "Lifted ✓" : "Not lifted");
  setData(ui.lifted, "on", Boolean(s.lifted));
  ui.goal.hidden = s.dist_to_goal == null;
  if (s.dist_to_goal != null) setText(ui.goal, `Goal ${(s.dist_to_goal * 100).toFixed(1)} cm`);
  ui.height.hidden = s.height == null;
  if (s.height != null) {                                // the held cube's bottom, else the gripper
    const cm = (s.height * 100).toFixed(1);
    setText(ui.height, s.release_ok ? `Height ${cm} cm · let go` : `Height ${cm} cm`);
    setData(ui.height, "on", Boolean(s.release_ok));
  }
  ui.paused.hidden = !s.paused;
  ui.limit.hidden = !s.limit_hit;
  if (!s.ended && session.bannerEpisode != null && s.episode !== session.bannerEpisode) hideBanner();
  onAi(s);
}

// ------------------------------------------------------------------ the AI
function onAi(s) {
  const ai = s.ai ?? null;
  const driver = s.driver === "ai" ? "ai" : "human";
  const available = ai != null;
  if (driver !== session.driver || available !== session.aiAvailable) {
    session.driver = ui.app.dataset.driver = driver;
    session.aiAvailable = available;
    ui.aiBar.hidden = driver !== "ai";
    renderAiButtons();
    renderStatus();
    updateCamera();
  }
  if (driver !== "ai") return;
  const placed = session.task === "place" ? "placed" : "lifted";
  const following = s.plan_step != null;              // running your instruction, not the demo
  const tally = ai.episodes && !following ? ` · ${ai.successes}/${ai.episodes} ${placed}` : "";
  const text = `${following ? "following your instruction · " : ""}${AI_PHASES[ai.phase] ?? ""}|${ai.time_scale}× speed${tally}`;
  if (text !== session.aiText) {                       // a few changes per episode, not one per state
    session.aiText = text;
    const [phase, meta] = text.split("|");
    setText(ui.aiPhase, session.task === "lift" ? "lifting the cube" : phase);
    setText(ui.aiMeta, meta);
  }
}

function renderAiButtons() {
  const ai = session.driver === "ai";
  for (const btn of ui.aiButtons) {
    btn.hidden = !session.aiAvailable;
    btn.disabled = session.role !== "controller";
    btn.setAttribute("aria-pressed", String(ai));
    setText(btn, ai ? "Take over" : btn.classList.contains("ai-pad-btn") ? "Watch AI" : "Watch the AI");
  }
}

// The AI's camera: asked for only while the AI drives and the inset is open.
function updateCamera() {
  const show = session.driver === "ai" && session.cameraWanted;
  ui.robotCam.hidden = !show;
  ui.camToggle.setAttribute("aria-pressed", String(session.cameraWanted));
  const want = show && session.ws?.readyState === WebSocket.OPEN;
  if (want !== session.cameraOn) {
    session.cameraOn = want;
    send({ type: "camera", on: want });
  }
}

const camera = { next: null, busy: false, ctx: ui.camCanvas.getContext("2d", { alpha: false }) };

function onCamera(buf) {
  if (buf.byteLength < 8) return;
  const view = new DataView(buf);
  const seq = view.getUint32(1), n = view.getUint16(5);
  send({ type: "ack", seq, of: "camera" });            // on arrival: the server may send the next one
  let overlay;
  try {
    overlay = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 7, n)));
  } catch { return; }
  camera.next = { overlay, jpeg: new Uint8Array(buf, 7 + n) };
  if (!camera.busy) drawCamera();
}

async function drawCamera() {
  camera.busy = true;
  while (camera.next) {
    const { overlay, jpeg } = camera.next;
    camera.next = null;
    try {
      const img = await decodeJpeg(new Blob([jpeg], { type: "image/jpeg" }));
      paintCamera(img, overlay);
      img.close?.();
    } catch { /* a damaged frame: skip it */ }
  }
  camera.busy = false;
}

// The frame as the detector saw it, with what it found: the cube's outline (solid when the estimate
// trusts it, dashed when the arm hides part of it) and the estimate itself, a cross-hair.
function paintCamera(img, o) {
  const c = ui.camCanvas, g = camera.ctx;
  const k = c.width / (o.size?.[0] ?? img.width);
  g.drawImage(img, 0, 0, c.width, c.height);
  g.lineWidth = 3;
  g.lineJoin = "round";
  if (o.box) {
    g.strokeStyle = o.cube === "seen" ? css("--ok") : css("--watch");
    g.setLineDash(o.cube === "seen" ? [] : [10, 8]);
    g.beginPath();
    o.box.forEach(([u, v], i) => (i ? g.lineTo(u * k, v * k) : g.moveTo(u * k, v * k)));
    g.closePath();
    g.stroke();
    g.setLineDash([]);
  }
  if (o.estimate_px) {
    const [x, y] = [o.estimate_px[0] * k, o.estimate_px[1] * k], r = 9;
    g.strokeStyle = css("--ai");
    g.beginPath();
    g.arc(x, y, r, 0, 2 * Math.PI);
    g.moveTo(x - 2 * r, y); g.lineTo(x - r, y); g.moveTo(x + r, y); g.lineTo(x + 2 * r, y);
    g.moveTo(x, y - 2 * r); g.lineTo(x, y - r); g.moveTo(x, y + r); g.lineTo(x, y + 2 * r);
    g.stroke();
  }
  setText(ui.camMode, CAM_MODES[o.cube] ?? "");
  setData(ui.camMode, "mode", o.cube ?? "");
}

ui.camToggle.addEventListener("click", () => {
  session.cameraWanted = !session.cameraWanted;
  storage.set("camera", session.cameraWanted ? "1" : "0");
  updateCamera();
});
for (const btn of ui.aiButtons) btn.addEventListener("click", () => sendEvent("autopilot"));

function onEpisodeEnd(m) {
  const outcome = OUTCOMES[m.outcome] ?? String(m.outcome).replaceAll("_", " ").toLowerCase();
  const title = m.driver === "ai" ? `AI · ${outcome}` : m.driver === "plan" ? `Instruction · ${outcome}` : outcome;
  setText(ui.bannerTitle, m.outcome === "SUCCESS" ? `${title} ✓` : title);
  const tally = m.ai ? ` · ${m.ai.successes}/${m.ai.episodes} ${session.task === "place" ? "placed" : "lifted"}` : "";
  const time = m.driver === "human" ? `${Number(m.seconds).toFixed(1)} s` : `${Number(m.seconds).toFixed(1)} s of robot time`;
  setText(ui.bannerSub, `Episode ${m.episode} · ${time}${tally} · the next one starts shortly`);
  ui.banner.dataset.outcome = m.outcome;
  ui.banner.hidden = false;
  session.bannerEpisode = m.episode;
  clearTimeout(session.bannerTimer);
  session.bannerTimer = setTimeout(hideBanner, 6000);
  if (m.outcome === "SUCCESS") navigator.vibrate?.([20, 40, 20]);
}

function hideBanner() {
  ui.banner.hidden = true;
  session.bannerEpisode = null;
}

setInterval(() => {                                    // metrics and countdowns
  const med = latency.median();
  setText(ui.ping, session.rttMs == null ? "ping —" : `ping ${Math.round(session.rttMs)} ms`);
  setText(ui.delay, med == null ? "delay —" : `delay ${Math.round(med)} ms`);
  setText(ui.fps, `${fps.value().toFixed(0)} fps`);
  renderStatus();
}, 500);

// ------------------------------------------------------------------ inputs
const held = { keyboard: new Set(), stick: new Set(), buttons: new Set(), gamepad: new Set() };
let sentKey = "";

function currentHeld() {
  const all = new Set([...held.keyboard, ...held.stick, ...held.buttons, ...held.gamepad]);
  return CONTROL_ORDER.filter((c) => all.has(c));
}

function nextSeq() {
  session.seq = (session.seq + 1) >>> 0;
  return session.seq;
}

// Sent on every change and as a heartbeat: always the whole held set, never a delta.
function sendControls(heartbeat = false) {
  if (!canControl()) return;
  const list = currentHeld();
  const key = list.join(",");
  if (!heartbeat && key === sentKey) return;
  const seq = nextSeq();
  if (key !== sentKey) latency.sent(seq);
  sentKey = key;
  send({ type: "controls", seq, t: Date.now(), held: list });
}

function sendEvent(name, value) {
  if (!canControl()) return;
  const seq = nextSeq();
  latency.sent(seq);
  send(value === undefined ? { type: "event", seq, name } : { type: "event", seq, name, value });
  if (name === "toggle_gripper") navigator.vibrate?.(12);
}

function changeSpeed(step) {
  const level = Math.min(SPEED_LEVELS - 1, Math.max(0, session.speed - 1 + step));
  sendEvent("speed", level);
}

function releaseAll() {
  for (const set of Object.values(held)) set.clear();
  setStick(0, 0);
  for (const btn of document.querySelectorAll("[data-control]")) btn.dataset.active = "false";
  sendControls();
  sentKey = "";
}

setInterval(() => sendControls(true), HEARTBEAT_MS);
setInterval(() => {
  const ping = { type: "ping", t: performance.now() };
  if (session.rttMs != null) ping.rtt_ms = Math.min(60000, session.rttMs);
  const med = latency.median();
  if (med != null) ping.delay_ms = Math.min(60000, med);
  if (session.hasFrame) ping.fps = Math.min(240, fps.value());
  send(ping);
}, PING_MS);

// Keyboard ----------------------------------------------------------------
const typing = (e) => e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
addEventListener("keydown", (e) => {
  if (typing(e)) return;                              // the instruction box: letters are letters, not controls
  if (e.ctrlKey || e.metaKey || e.altKey) return;     // leave browser shortcuts alone
  if (e.code === "KeyH" || (e.code === "Escape" && !ui.help.hidden)) {
    e.preventDefault();
    if (!e.repeat) toggleHelp();
    return;
  }
  if (e.code === "Space") {
    e.preventDefault();                                // no page scroll, no button press
    if (!e.repeat) sendEvent("toggle_gripper");        // held down: still one toggle
    return;
  }
  const digit = /^Digit([1-9])$/.exec(e.code);
  if (digit && Number(digit[1]) <= SPEED_LEVELS) {
    if (!e.repeat) sendEvent("speed", Number(digit[1]) - 1);
    return;
  }
  if (e.code === "KeyN" || e.code === "KeyP" || e.code === "KeyI") {
    if (!e.repeat) sendEvent({ KeyN: "reset", KeyP: "pause", KeyI: "autopilot" }[e.code]);
    return;
  }
  const control = KEYMAP[e.code];
  if (!control) return;
  e.preventDefault();
  if (!held.keyboard.has(control)) {
    held.keyboard.add(control);
    sendControls();
  }
});
addEventListener("keyup", (e) => {
  if (typing(e)) return;
  if (e.code === "Space") e.preventDefault();
  const control = KEYMAP[e.code];
  if (control && held.keyboard.delete(control)) sendControls();
});
addEventListener("blur", releaseAll);                  // switching windows lets go of everything
addEventListener("focusin", (e) => { if (typing(e)) releaseAll(); });   // into the box: let go of anything held
document.addEventListener("visibilitychange", () => {
  if (document.hidden) releaseAll();
  else keepAwake(session.role === "controller");
});

// Touch stick: 8 directions, relative to the camera like the keys ----------
function stickControls(dx, dy, deadzone) {
  if (Math.hypot(dx, dy) < deadzone) return [];
  const sector = Math.round(Math.atan2(-dy, dx) / (Math.PI / 4));
  return SECTORS[(sector + 8) % 8];
}

function setStick(dx, dy) {
  ui.knob.style.transform = `translate(${(dx * 69).toFixed(1)}%, ${(dy * 69).toFixed(1)}%)`;
  held.stick = new Set(stickControls(dx, dy, STICK_DEADZONE));
}

let stickPointer = null;
function moveStick(e) {
  const r = ui.stick.getBoundingClientRect();
  const radius = r.width / 2;
  let dx = (e.clientX - r.left - radius) / radius;
  let dy = (e.clientY - r.top - radius) / radius;
  const m = Math.hypot(dx, dy);
  if (m > 1) { dx /= m; dy /= m; }
  setStick(dx, dy);
  sendControls();
}
ui.stick.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  stickPointer = e.pointerId;
  ui.stick.setPointerCapture(e.pointerId);
  ui.stick.dataset.active = "true";
  moveStick(e);
});
ui.stick.addEventListener("pointermove", (e) => { if (e.pointerId === stickPointer) moveStick(e); });
for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
  ui.stick.addEventListener(type, (e) => {
    if (e.pointerId !== stickPointer) return;
    stickPointer = null;
    ui.stick.dataset.active = "false";
    setStick(0, 0);
    sendControls();
  });
}

// Hold buttons (up / down): held while any finger is on them ---------------
for (const btn of document.querySelectorAll("[data-control]")) {
  const control = btn.dataset.control;
  const pointers = new Set();
  const update = () => {
    const on = pointers.size > 0;
    btn.dataset.active = String(on);
    if (on) held.buttons.add(control); else held.buttons.delete(control);
    sendControls();
  };
  btn.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    btn.setPointerCapture(e.pointerId);
    pointers.add(e.pointerId);
    update();
  });
  const end = (e) => { if (pointers.delete(e.pointerId)) update(); };
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) btn.addEventListener(type, end);
}

ui.grip.addEventListener("pointerdown", (e) => { e.preventDefault(); sendEvent("toggle_gripper"); });
ui.speedBtn.addEventListener("click", () => sendEvent("speed", session.speed % SPEED_LEVELS));
for (const btn of document.querySelectorAll("[data-event]")) {
  btn.addEventListener("click", () => sendEvent(btn.dataset.event));
}
for (const el of document.querySelectorAll(".pad")) el.addEventListener("contextmenu", (e) => e.preventDefault());

// Gamepad: polled each animation frame while one is connected ---------------
const padPrev = new Map();
let padLoop = 0;

function pollGamepads() {
  padLoop = 0;
  const next = new Set();
  let any = false;
  for (const gp of navigator.getGamepads?.() ?? []) {
    if (!gp || !gp.connected) continue;
    any = true;
    const on = (i) => Boolean(gp.buttons[i]?.pressed || (gp.buttons[i]?.value ?? 0) > 0.3);
    for (const c of stickControls(gp.axes[0] ?? 0, gp.axes[1] ?? 0, GAMEPAD_DEADZONE)) next.add(c);
    if (on(12)) next.add("forward");
    if (on(13)) next.add("back");
    if (on(14)) next.add("left");
    if (on(15)) next.add("right");
    if (on(7)) next.add("up");                         // right trigger
    if (on(6)) next.add("down");                       // left trigger
    const prev = padPrev.get(gp.index) ?? [];
    const pressed = (i) => on(i) && !prev[i];          // fire on press, not while held
    if (pressed(0)) sendEvent("toggle_gripper");
    if (pressed(3)) sendEvent("autopilot");            // Y (Xbox) / triangle
    if (pressed(4)) changeSpeed(-1);
    if (pressed(5)) changeSpeed(+1);
    if (pressed(8)) sendEvent("reset");
    if (pressed(9)) sendEvent("pause");
    padPrev.set(gp.index, gp.buttons.map((_, i) => on(i)));
  }
  const changed = next.size !== held.gamepad.size || [...next].some((c) => !held.gamepad.has(c));
  if (changed) {
    held.gamepad = next;
    sendControls();
  }
  if (any) padLoop = requestAnimationFrame(pollGamepads);
}
addEventListener("gamepadconnected", () => { if (!padLoop) padLoop = requestAnimationFrame(pollGamepads); });
addEventListener("gamepaddisconnected", () => { held.gamepad.clear(); sendControls(); });

// ---------------------------------------------------------------- the rest
function toggleHelp(open = ui.help.hidden) {
  ui.help.hidden = !open;
  ui.helpBtn.setAttribute("aria-expanded", String(open));
  (open ? ui.helpClose : ui.helpBtn).focus({ preventScroll: true });
}
ui.helpBtn.addEventListener("click", () => toggleHelp());
ui.helpClose.addEventListener("click", () => toggleHelp(false));
ui.help.addEventListener("click", (e) => { if (e.target === ui.help) toggleHelp(false); });

let wakeLock = null;
async function keepAwake(on) {                        // phones: keep the screen on while driving
  try {
    if (on && !wakeLock && "wakeLock" in navigator && !document.hidden) {
      wakeLock = await navigator.wakeLock.request("screen");
      wakeLock.addEventListener("release", () => { wakeLock = null; });
    } else if (!on && wakeLock) {
      await wakeLock.release();
      wakeLock = null;
    }
  } catch { wakeLock = null; }
}

connect();
