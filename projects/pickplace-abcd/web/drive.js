// Manual control for the ABCD page: keyboard, touch and gamepad drive the arm between typed commands.
// The input mapping follows the live Vision-RL page (WASD/arrows, E/Q, Space, 1-3; an 8-sector stick; the
// standard gamepad layout). The server takes control names only; every limit is enforced on the robot side.

const HEARTBEAT_MS = 100;            // held controls are resent this often (the robot stops after 300 ms of silence)
const STICK_DEADZONE = 0.22;
const PAD_DEADZONE = 0.15;
const SPEED_NAMES = ["slow", "medium", "fast"];
// Eight sectors from screen-right, counter-clockwise: screen-up is "forward" (into the scene).
const SECTORS = [["right"], ["forward", "right"], ["forward"], ["forward", "left"], ["left"],
  ["back", "left"], ["back"], ["back", "right"]];
const KEYS = {
  KeyW: "forward", ArrowUp: "forward", KeyS: "back", ArrowDown: "back", KeyA: "left", ArrowLeft: "left",
  KeyD: "right", ArrowRight: "right", KeyE: "up", KeyQ: "down", KeyZ: "twist_left", KeyX: "twist_right",
};

export function createDrive({ send, toast, onChange }) {
  const $ = (id) => document.getElementById(id);
  const els = {
    card: $("drive"), idle: $("drive-idle"), on: $("drive-on"), take: $("take"), note: $("drive-note"),
    status: $("drive-status"), stick: $("stick"), knob: $("knob"), grip: $("grip"), speed: $("speed"),
    go: $("go"), done: $("done"),
  };
  const sources = { keys: new Set(), stick: new Set(), buttons: new Set(), pad: new Set() };
  let mine = false, active = false, speed = 1, lastSent = "", beat = null, padFrame = 0, padPrev = [], wake = null;
  let manual = {};

  const held = () => [...new Set([...sources.keys, ...sources.stick, ...sources.buttons, ...sources.pad])].sort();

  function push(force = false) {
    if (!driving()) return;
    const h = held();
    const key = h.join(",");
    if (force || key !== lastSent) send({ type: "controls", held: h });   // changes now; the beat resends
    lastSent = key;
  }

  function releaseAll() {
    for (const s of Object.values(sources)) s.clear();
    els.knob.style.transform = "";
    for (const b of els.on.querySelectorAll("[data-hold]")) b.classList.remove("down");
    push(true);
  }

  const driving = () => mine && active;

  function event(name, value = null) {
    if (driving()) send({ type: "event", name, ...(value === null ? {} : { value }) });
  }
  function setSpeed(i) {
    speed = Math.max(0, Math.min(SPEED_NAMES.length - 1, i));
    event("speed", speed);
  }

  // ---------------------------------------------------------------- view
  function render() {
    els.idle.hidden = driving();
    els.on.hidden = !driving();
    document.body.classList.toggle("driving", driving());
    if (driving()) {
      const m = manual;
      els.status.replaceChildren(
        pill(`At ${(m.station || "?").replace("STATION_", "")}`),
        pill(m.gripper_closed ? "Gripper closed" : "Gripper open", m.gripper_closed ? "watch" : ""),
        pill(m.holding ? (m.lifted ? "Holding, lifted" : "Holding") : "Hand empty", m.holding ? "ok" : ""),
        pill(`Speed: ${SPEED_NAMES[m.speed ?? speed]}`),
        ...(m.clamped ? [pill("At the workspace edge", "watch")] : []));
      els.grip.textContent = m.gripper_closed ? "Open" : "Grip";
      els.speed.textContent = `Speed: ${SPEED_NAMES[m.speed ?? speed]}`;
      for (const b of els.go.querySelectorAll("button")) b.disabled = `STATION_${b.dataset.go}` === m.station;
    }
    onChange?.();
  }
  function pill(text, tone = "") {
    const s = document.createElement("span");
    s.className = "dpill";
    if (tone) s.dataset.tone = tone;
    s.textContent = text;
    return s;
  }

  // ---------------------------------------------------------------- keyboard
  const typing = (e) => e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
  window.addEventListener("keydown", (e) => {
    if (!driving() || typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
    const c = KEYS[e.code];
    if (c) {
      e.preventDefault();
      if (!sources.keys.has(c)) { sources.keys.add(c); push(); }
      return;
    }
    if (e.repeat) return;
    if (e.code === "Space") { e.preventDefault(); event("toggle_gripper"); }
    else if (/^Digit[1-3]$/.test(e.code)) setSpeed(Number(e.code.slice(5)) - 1);
    else if (e.code === "Escape") handBack();
  });
  window.addEventListener("keyup", (e) => {
    const c = KEYS[e.code];
    if (c && sources.keys.delete(c)) push(true);
  });
  window.addEventListener("blur", releaseAll);
  document.addEventListener("visibilitychange", () => { if (document.hidden) releaseAll(); });
  document.addEventListener("focusin", (e) => { if (typing(e)) releaseAll(); });

  // ---------------------------------------------------------------- touch stick and hold buttons
  let stickId = null;
  function stickMove(e) {
    const r = els.stick.getBoundingClientRect();
    const rad = r.width / 2;
    let x = (e.clientX - r.left - rad) / rad, y = -(e.clientY - r.top - rad) / rad;
    const n = Math.hypot(x, y);
    if (n > 1) { x /= n; y /= n; }
    els.knob.style.transform = `translate(${x * rad * 0.55}px, ${-y * rad * 0.55}px)`;
    sources.stick.clear();
    if (Math.min(n, 1) >= STICK_DEADZONE) {
      const sector = Math.round(((Math.atan2(y, x) + 2 * Math.PI) % (2 * Math.PI)) / (Math.PI / 4)) % 8;
      for (const c of SECTORS[sector]) sources.stick.add(c);
    }
    push();
  }
  els.stick.addEventListener("pointerdown", (e) => {
    if (!driving() || stickId !== null) return;
    stickId = e.pointerId;
    els.stick.setPointerCapture(e.pointerId);
    stickMove(e);
  });
  els.stick.addEventListener("pointermove", (e) => { if (e.pointerId === stickId) stickMove(e); });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    els.stick.addEventListener(type, (e) => {
      if (e.pointerId !== stickId) return;
      stickId = null;
      sources.stick.clear();
      els.knob.style.transform = "";
      push(true);
    });
  }
  for (const b of els.on.querySelectorAll("[data-hold]")) {
    const c = b.dataset.hold;
    const up = () => { b.classList.remove("down"); if (sources.buttons.delete(c)) push(true); };
    b.addEventListener("pointerdown", (e) => {
      if (!driving()) return;
      e.preventDefault();
      b.setPointerCapture(e.pointerId);
      b.classList.add("down");
      sources.buttons.add(c);
      push();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) b.addEventListener(type, up);
    b.addEventListener("contextmenu", (e) => e.preventDefault());
  }
  els.grip.addEventListener("click", () => event("toggle_gripper"));
  els.speed.addEventListener("click", () => setSpeed(((manual.speed ?? speed) + 1) % SPEED_NAMES.length));
  els.go.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || b.disabled || !driving()) return;
    releaseAll();
    send({ type: "go", station: `STATION_${b.dataset.go}` });
  });
  els.take.addEventListener("click", () => { els.take.disabled = true; send({ type: "drive", on: true }); });
  els.done.addEventListener("click", handBack);
  function handBack() {
    if (!driving()) return;
    releaseAll();
    send({ type: "drive", on: false });
  }

  // ---------------------------------------------------------------- gamepad (standard layout)
  function pollPad() {
    padFrame = 0;
    if (!driving()) return;
    const pad = [...(navigator.getGamepads?.() || [])].find((g) => g && g.connected);
    sources.pad.clear();
    if (pad) {
      const b = (i) => !!pad.buttons[i]?.pressed;
      const [ax = 0, ay = 0, rx = 0] = pad.axes;
      if (Math.hypot(ax, ay) >= PAD_DEADZONE) {
        if (ay < -PAD_DEADZONE) sources.pad.add("forward");
        if (ay > PAD_DEADZONE) sources.pad.add("back");
        if (ax < -PAD_DEADZONE) sources.pad.add("left");
        if (ax > PAD_DEADZONE) sources.pad.add("right");
      }
      if (b(12)) sources.pad.add("forward");
      if (b(13)) sources.pad.add("back");
      if (b(14)) sources.pad.add("left");
      if (b(15)) sources.pad.add("right");
      if (b(7)) sources.pad.add("up");
      if (b(6)) sources.pad.add("down");
      if (rx < -0.5) sources.pad.add("twist_left");
      if (rx > 0.5) sources.pad.add("twist_right");
      const edge = (i) => b(i) && !padPrev[i];
      if (edge(0)) event("toggle_gripper");
      if (edge(4)) setSpeed((manual.speed ?? speed) - 1);
      if (edge(5)) setSpeed((manual.speed ?? speed) + 1);
      if (edge(9)) handBack();
      padPrev = pad.buttons.map((x) => x.pressed);
    }
    push();
    padFrame = requestAnimationFrame(pollPad);
  }

  // ---------------------------------------------------------------- lifecycle
  async function lockScreen(on) {
    try {
      if (on && !wake && navigator.wakeLock) wake = await navigator.wakeLock.request("screen");
      if (!on && wake) { await wake.release(); wake = null; }
    } catch { wake = null; }
  }
  function startStop() {
    clearInterval(beat);
    cancelAnimationFrame(padFrame);
    if (driving()) {
      beat = setInterval(() => { if (held().length) push(true); }, HEARTBEAT_MS);
      padFrame = requestAnimationFrame(pollPad);
      lockScreen(true);
    } else {
      for (const s of Object.values(sources)) s.clear();
      els.knob.style.transform = "";
      lockScreen(false);
    }
    render();
  }

  return {
    get mine() { return mine; },
    get active() { return active; },
    you(isMine) {                     // the server's answer to this page: it has (or no longer has) the controls
      mine = isMine;
      if (!mine) active = false;
      startStop();
    },
    manual(msg) {                     // every page: manual control's status
      if (msg.on) {
        manual = msg;
        if (Number.isInteger(msg.speed)) speed = msg.speed;
        const was = active;
        active = true;
        if (msg.message && mine) toast(msg.message);
        if (!was) startStop(); else render();
        return;
      }
      active = false;
      manual = {};
      const where = msg.block_at ? ` The block is at ${msg.block_at.replace("STATION_", "")}.` : "";
      if (msg.stopped) toast(`Manual control stopped (${msg.stopped}): ${msg.reason}`);
      else if (msg.reset) toast(`Handed back (${msg.reason}). The world was reset: ${msg.reset}.`);
      else toast(`Handed back (${msg.reason}).${where}`);
      startStop();
    },
    enable(canTake, note) {           // idle view: whether this page may take the controls now, and why not
      els.take.disabled = !canTake;
      els.note.textContent = note;
    },
    disconnect() { mine = false; active = false; startStop(); },
  };
}
