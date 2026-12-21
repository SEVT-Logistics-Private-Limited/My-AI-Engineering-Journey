// Manual control for the ABCD page: keyboard, touch and gamepad drive the arm between typed commands.
// The input mapping follows the live Vision-RL page (WASD/arrows, E/Q, Space, 1-3; an 8-sector stick; the
// standard gamepad layout), plus the crane turn (J/L, the turn buttons, LB/RB). Directions follow the camera:
// the page sends the camera's forward heading with the controls. The server takes control names only; every
// limit is enforced on the robot side.

const HEARTBEAT_MS = 100;            // held controls are resent this often (the robot stops after 300 ms of silence)
const STICK_DEADZONE = 0.22;
const PAD_DEADZONE = 0.15;
const SPEED_NAMES = ["slow", "medium", "fast"];
const WRIST_LIMIT_DEG = 90;
const CARRY_YAW_DEG = 45;
const LIFT_CM = 5;
const STORE_KEY = "abcd.onscreen";
// Eight sectors from screen-right, counter-clockwise: screen-up is "forward" (into the scene).
const SECTORS = [["right"], ["forward", "right"], ["forward"], ["forward", "left"], ["left"],
  ["back", "left"], ["back"], ["back", "right"]];
const KEYS = {
  KeyW: "forward", ArrowUp: "forward", KeyS: "back", ArrowDown: "back", KeyA: "left", ArrowLeft: "left",
  KeyD: "right", ArrowRight: "right", KeyE: "up", KeyQ: "down", KeyZ: "twist_left", KeyX: "twist_right",
};
const TURN_KEYS = { KeyJ: "left", KeyL: "right" };
const KEYCAP = { ArrowUp: "KeyW", ArrowDown: "KeyS", ArrowLeft: "KeyA", ArrowRight: "KeyD" };
const COARSE = matchMedia("(pointer: coarse)").matches;

/** The arm turn that moves the hand towards screen ``side`` ("left" | "right") seen from a camera looking along
 *  ``view`` (world radians) at an arm facing ``armYaw``: counter-clockwise (from above) moves the hand screen-left
 *  when the hand is on the far side of the robot from the camera, screen-right when it is on the near side. */
export function turnFor(side, view, armYaw) {
  const ccwIsLeft = Math.cos(armYaw - view) > 0;
  return (side === "left") === ccwIsLeft ? "turn_ccw" : "turn_cw";
}

export function createDrive({ send, toast, onChange, view = () => Math.PI, armYaw = () => 0 }) {
  const $ = (id) => document.getElementById(id);
  const els = {
    card: $("drive"), idle: $("drive-idle"), on: $("drive-on"), take: $("take"), note: $("drive-note"),
    status: $("drive-status"), stick: $("stick"), knob: $("knob"), grip: $("grip"), speed: $("speed"),
    go: $("go"), why: $("go-why"), tip: $("tip"), done: $("done"), keymap: $("keymap"), padToggle: $("pad-toggle"),
    tag: $("drive-tag"),
  };
  const sources = { keys: new Set(), stick: new Set(), buttons: new Set(), pad: new Set() };
  const latched = new Map();          // key code / button / pad index -> the turn name latched when pressed
  const down = new Set();             // key codes held now
  let mine = false, active = false, speed = 1, lastSent = "", beat = null, padFrame = 0, padPrev = [], wake = null;
  let manual = {};
  let onscreen = COARSE;
  try { const v = localStorage.getItem(STORE_KEY); if (v !== null) onscreen = v === "1"; } catch { /* private mode */ }

  const held = () => [...new Set([...sources.keys, ...sources.stick, ...sources.buttons, ...sources.pad])].sort();
  const driving = () => mine && active;
  const letter = (s) => (s || "?").replace("STATION_", "");

  function push(force = false) {
    if (!driving()) return;
    const h = held();
    const key = h.join(",");
    if (force || key !== lastSent) {                      // changes now; the beat resends (with the camera)
      send({ type: "controls", held: h, view: Math.round(view() * 1e4) / 1e4 });
    }
    lastSent = key;
  }

  function releaseAll() {
    for (const s of Object.values(sources)) s.clear();
    latched.clear();
    down.clear();
    els.knob.style.transform = "";
    for (const b of els.on.querySelectorAll(".hold")) b.classList.remove("down");
    for (const k of els.keymap.querySelectorAll("kbd.on")) k.classList.remove("on");
    push(true);
  }

  function event(name, value = null) {
    if (driving()) send({ type: "event", name, ...(value === null ? {} : { value }) });
  }
  function setSpeed(i) {
    speed = Math.max(0, Math.min(SPEED_NAMES.length - 1, i));
    renderSpeed(speed);
    event("speed", speed);
  }
  const latchTurn = (id, side) => {
    const name = turnFor(side, view(), armYaw());
    latched.set(id, name);
    return name;
  };

  // ---------------------------------------------------------------- view
  function goState(station) {
    // Why a "Go to" button cannot be used now (the robot refuses the same cases; this only explains them).
    const m = manual;
    if (m.mode === "turn") return { ok: true, why: `Glide to ${station}` };
    if (`STATION_${station}` === m.station) return { ok: false, why: "You are here" };
    if (m.holding) {
      if (!m.lifted) return { ok: false, why: `Lift the block ${LIFT_CM} cm to carry it` };
      if (Math.abs(m.wrist_deg ?? 0) > CARRY_YAW_DEG) return { ok: false, why: `Square the wrist (within ${CARRY_YAW_DEG}°) to carry` };
      return { ok: true, why: `Carry the block to ${station}` };
    }
    if (m.touching) return { ok: false, why: "Let go of the block first" };
    return { ok: true, why: `Turn to ${station}` };
  }

  function render() {
    els.idle.hidden = driving();
    els.on.hidden = !driving();
    document.body.classList.toggle("driving", driving());
    document.body.classList.toggle("onscreen", onscreen);
    els.padToggle.checked = onscreen;
    els.tag.textContent = driving() ? (COARSE ? "touch · gamepad" : "keyboard · gamepad") : "keyboard · touch · gamepad";
    if (driving()) {
      const m = manual;
      const turning = m.mode === "turn";
      const wristAtLimit = Math.abs(m.wrist_deg ?? 0) >= WRIST_LIMIT_DEG - 0.5;
      els.status.replaceChildren(
        pill(turning ? (m.goal ? `Gliding onto ${letter(m.goal)}` : "Turning the arm") : `At ${letter(m.station)}`,
          turning ? "watch" : ""),
        pill(m.gripper_closed ? "Gripper closed" : "Gripper open", m.gripper_closed ? "watch" : ""),
        pill(m.holding ? (m.lifted ? "Holding, lifted" : "Holding") : "Hand empty", m.holding ? "ok" : ""),
        ...(m.clamped ? [pill("At the workspace edge", "watch")] : []),
        ...(wristAtLimit ? [pill("Wrist at its limit", "watch")] : []));
      els.grip.textContent = m.gripper_closed ? "Open gripper" : "Grip";
      els.grip.classList.toggle("closed", !!m.gripper_closed);
      els.grip.disabled = turning;
      renderSpeed(m.speed ?? speed);
      const hints = [];
      for (const b of els.go.querySelectorAll("button")) {
        const s = goState(b.dataset.go);
        b.disabled = !s.ok;
        b.title = s.why;
        b.classList.toggle("here", `STATION_${b.dataset.go}` === m.station && !turning);
        if (!s.ok && s.why !== "You are here") hints.push(s.why);
      }
      els.keymap.classList.toggle("turning", turning);
      els.why.textContent = turning
        ? (m.goal ? `Gliding onto ${letter(m.goal)}: the hand keys work again when it gets there.`
          : "Let go and the arm glides onto the nearest station. Or press Go to.")
        : hints.length ? hints[0] : "";
      const turnKeys = COARSE && onscreen ? "hold ↶ ↷" : "hold J / L";
      els.tip.textContent = m.holding && !m.lifted ? `Lift ${LIFT_CM} cm, then Go to (or ${turnKeys} to turn).`
        : m.holding ? `Go to carries the block. Or ${turnKeys} to turn with it.`
          : `To carry: grip → lift → Go to, or ${turnKeys} to turn.`;
    }
    onChange?.();
  }
  function renderSpeed(i) {
    for (const b of els.speed.querySelectorAll("button")) {
      const on = Number(b.dataset.speed) === i;
      b.setAttribute("aria-checked", on ? "true" : "false");
      b.classList.toggle("on", on);
    }
  }
  function pill(text, tone = "") {
    const s = document.createElement("span");
    s.className = "dpill";
    if (tone) s.dataset.tone = tone;
    s.textContent = text;
    return s;
  }
  function keycap(code, on) {
    els.keymap.querySelector(`kbd[data-code="${KEYCAP[code] || code}"]`)?.classList.toggle("on", on);
  }

  // ---------------------------------------------------------------- keyboard
  const typing = (e) => e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
  window.addEventListener("keydown", (e) => {
    if (!driving() || typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
    const c = KEYS[e.code];
    if (c) {
      e.preventDefault();
      down.add(e.code);
      keycap(e.code, true);
      if (!sources.keys.has(c)) { sources.keys.add(c); push(); }
      return;
    }
    const side = TURN_KEYS[e.code];
    if (side) {
      e.preventDefault();
      keycap(e.code, true);
      if (!latched.has(e.code)) { sources.keys.add(latchTurn(e.code, side)); push(); }
      return;
    }
    if (e.code === "Space") e.preventDefault();      // a held Space repeats: never scroll the page or press a button
    if (e.repeat) return;
    if (e.code === "Space") {
      e.preventDefault();
      if (document.activeElement instanceof HTMLButtonElement) document.activeElement.blur();
      keycap("Space", true);
      event("toggle_gripper");
    }
    else if (/^Digit[1-3]$/.test(e.code)) { keycap(e.code, true); setSpeed(Number(e.code.slice(5)) - 1); }
    else if (e.code === "Escape") handBack();
  });
  window.addEventListener("keyup", (e) => {
    // Space on a focused button would also "click" it on keyup (Go to, Done, a speed): while driving, Space is
    // only the gripper.
    if (e.code === "Space" && driving() && !typing(e)) e.preventDefault();
    down.delete(e.code);
    const c = KEYS[e.code];
    // Another key for the same control (W and ArrowUp) may still be down: keep it (and its keycap) then.
    const still = c && [...down].some((k) => KEYS[k] === c);
    if (!still) keycap(e.code, false);
    if (c) {
      if (!still && sources.keys.delete(c)) push(true);
      return;
    }
    if (latched.has(e.code)) {
      sources.keys.delete(latched.get(e.code));
      latched.delete(e.code);
      push(true);
    }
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
  // Capture keeps a held control held when the finger slides off it. Some browsers refuse it (a pointer that
  // already ended); the control must still work, so a refusal is not allowed to abort the press.
  const capture = (el, id) => { try { el.setPointerCapture(id); } catch { /* still held until pointerup */ } };
  els.stick.addEventListener("pointerdown", (e) => {
    if (!driving() || stickId !== null) return;
    stickId = e.pointerId;
    capture(els.stick, e.pointerId);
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
  for (const b of els.on.querySelectorAll(".hold")) {
    const id = `button:${b.dataset.hold || b.dataset.turn}`;
    const up = () => {
      b.classList.remove("down");
      const c = latched.get(id) ?? b.dataset.hold;
      latched.delete(id);
      if (sources.buttons.delete(c)) push(true);
    };
    b.addEventListener("pointerdown", (e) => {
      if (!driving()) return;
      e.preventDefault();
      capture(b, e.pointerId);
      b.classList.add("down");
      sources.buttons.add(b.dataset.turn ? latchTurn(id, b.dataset.turn) : b.dataset.hold);
      push();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) b.addEventListener(type, up);
    b.addEventListener("contextmenu", (e) => e.preventDefault());
  }
  els.grip.addEventListener("click", () => event("toggle_gripper"));
  els.speed.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (b) setSpeed(Number(b.dataset.speed));
  });
  els.go.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || b.disabled || !driving()) return;
    releaseAll();
    send({ type: "go", station: `STATION_${b.dataset.go}` });
  });
  els.padToggle.addEventListener("change", () => {
    onscreen = els.padToggle.checked;
    try { localStorage.setItem(STORE_KEY, onscreen ? "1" : "0"); } catch { /* private mode */ }
    render();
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
      for (const [i, side] of [[4, "left"], [5, "right"]]) {     // LB / RB: the crane turn, latched while held
        const id = `pad:${i}`;
        if (b(i)) sources.pad.add(latched.get(id) ?? latchTurn(id, side));
        else latched.delete(id);
      }
      const edge = (i) => b(i) && !padPrev[i];
      if (edge(0)) event("toggle_gripper");
      if (edge(2)) setSpeed((manual.speed ?? speed) - 1);
      if (edge(3)) setSpeed((manual.speed ?? speed) + 1);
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
      latched.clear();
      els.knob.style.transform = "";
      lockScreen(false);
    }
    render();
  }
  queueMicrotask(render);             // after the page has its handle (onChange may use it)

  return {
    get mine() { return mine; },
    get active() { return active; },
    get status() { return manual; },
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
        if (msg.message && mine) toast(msg.message, msg.refused ? "watch" : "");
        if (!was) startStop(); else render();
        return;
      }
      active = false;
      manual = {};
      const where = msg.block_at ? ` The block is at ${letter(msg.block_at)}.` : "";
      if (msg.stopped) toast(`Manual control stopped (${msg.stopped}): ${msg.reason}`, "bad");
      else if (msg.reset) toast(`Handed back (${msg.reason}). The world was reset: ${msg.reset}.`, "watch");
      else toast(`Handed back (${msg.reason}).${where}`);
      startStop();
    },
    enable(canTake, note) {           // idle view: whether this page may take the controls now, and why not
      els.take.disabled = !canTake;
      els.note.textContent = note;
    },
    /** Station colours for the Go to buttons: [{letter, colour: "#rrggbb"}]. */
    setStations(list) {
      for (const s of list) {
        const b = els.go.querySelector(`[data-go="${s.letter}"]`);
        if (b) b.style.setProperty("--c", s.colour);
      }
    },
    disconnect() { mine = false; active = false; startStop(); },
  };
}
