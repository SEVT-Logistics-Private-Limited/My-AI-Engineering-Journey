// Driving by hand: keyboard, touch and gamepad. The page only sends which controls are held (every 100 ms) and which buttons
// were pressed; every rule and limit is on the robot's side (manual.py), and the robot says why when it refuses.
// Follows projects/pickplace-abcd/web/drive.js at a2a03a3.

const BEAT_MS = 100;                 // the robot brakes after 300 ms of silence
const STICK_DEAD = 0.22, PAD_DEAD = 0.18;
const KEYS = {
  KeyW: "forward", ArrowUp: "forward", KeyS: "back", ArrowDown: "back", KeyA: "left", ArrowLeft: "left", KeyD: "right", ArrowRight: "right",
  KeyJ: "turn_left", KeyL: "turn_right", KeyE: "up", KeyQ: "down", KeyZ: "twist_left", KeyX: "twist_right",
};
const CAP = { ArrowUp: "KeyW", ArrowDown: "KeyS", ArrowLeft: "KeyA", ArrowRight: "KeyD" };
const SECTORS = [["right"], ["forward", "right"], ["forward"], ["forward", "left"], ["left"], ["back", "left"], ["back"], ["back", "right"]];
const SPEEDS = { drive: ["0.15", "0.3", "0.5"], arm: ["0.06", "0.12", "0.24"] };
const PAD_BUTTONS = { 4: "turn_left", 5: "turn_right", 7: "up", 6: "down" };                 // LB RB RT LT
const PAD_EVENTS = { 0: ["gripper"], 3: ["mode"], 2: ["speed"], 9: ["done"], 12: ["go", "KITCHEN"], 14: ["go", "BEDROOM_1"],
                     15: ["go", "BEDROOM_2"], 13: ["go", "HALL"] };                          // A Y X Start and the D-pad
const TOUCH = matchMedia("(pointer: coarse)").matches;
const STORE = "house.onscreen";

export function createDrive({ send, toast, heading, onChange }) {
  const $ = (id) => document.getElementById(id);
  const el = { idle: $("drive-idle"), on: $("drive-on"), take: $("take"), note: $("drive-note"), pills: $("drive-pills"), stick: $("stick"),
               knob: $("knob"), grip: $("grip"), mode: $("mode"), speed: $("speed"), keys: $("keymap"), pad: $("pad-toggle"), done: $("done") };
  const from = { keys: new Set(), stick: new Set(), buttons: new Set(), gamepad: new Set() };
  const down = new Set();
  let on = false, robot = {}, lastSent = "", beat = null, polling = 0, padWas = [], wake = null, onscreen = TOUCH;
  try { onscreen = (localStorage.getItem(STORE) ?? (TOUCH ? "1" : "0")) === "1"; } catch { /* private window */ }

  const held = () => [...new Set(Object.values(from).flatMap((s) => [...s]))].sort();
  function push(always = false) {
    if (!on) return;
    const h = held(), text = h.join();
    if (always || text !== lastSent) send({ type: "controls", held: h, view: Math.round(heading() * 1e4) / 1e4 });
    lastSent = text;
  }
  function letGo() {
    for (const s of Object.values(from)) s.clear();
    down.clear();
    el.knob.style.transform = "";
    for (const e of el.on.querySelectorAll(".down")) e.classList.remove("down");
    push(true);
  }
  function press(name, value) {
    if (!on) return;
    if (name === "go" || name === "done") letGo();                 // held keys would stop the drive it starts
    send({ type: "event", name, ...(value === undefined ? {} : { value }) });
  }

  // ------------------------------------------------------------------------------------------------------------ keyboard
  const typing = (e) => e.target instanceof HTMLInputElement && e.target.type !== "checkbox";
  const cap = (code, lit) => el.keys.querySelector(`[data-code="${CAP[code] ?? code}"]`)?.classList.toggle("down", lit);
  window.addEventListener("keydown", (e) => {
    if (!on || typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
    const control = KEYS[e.code];
    if (control) {
      e.preventDefault();
      down.add(e.code);
      cap(e.code, true);
      if (!from.keys.has(control)) { from.keys.add(control); push(); }
      return;
    }
    const button = { Space: ["gripper"], Tab: ["mode"], Escape: ["done"], Digit1: ["speed", 0], Digit2: ["speed", 1], Digit3: ["speed", 2] }[e.code];
    if (!button) return;
    e.preventDefault();                                            // Space must not press a focused button, nor Tab move the focus
    if (e.repeat) return;
    cap(e.code, true);
    press(...button);
  });
  window.addEventListener("keyup", (e) => {
    if (on && e.code === "Space" && !typing(e)) e.preventDefault();
    down.delete(e.code);
    const control = KEYS[e.code];
    if (control && [...down].some((k) => KEYS[k] === control)) return;                       // W and the arrow both held
    cap(e.code, false);
    if (control && from.keys.delete(control)) push(true);
  });
  window.addEventListener("blur", letGo);
  document.addEventListener("visibilitychange", () => document.hidden && letGo());
  document.addEventListener("focusin", (e) => typing(e) && letGo());

  // --------------------------------------------------------------------------------------------------------------- touch
  const capture = (e, id) => { try { e.setPointerCapture(id); } catch { /* still held until pointerup */ } };
  let finger = null;
  function stick(e) {
    const r = el.stick.getBoundingClientRect(), half = r.width / 2;
    let x = (e.clientX - r.left - half) / half, y = (r.top + half - e.clientY) / half;
    const n = Math.hypot(x, y);
    if (n > 1) { x /= n; y /= n; }
    el.knob.style.transform = `translate(${x * half * 0.55}px, ${-y * half * 0.55}px)`;
    from.stick.clear();
    if (n >= STICK_DEAD) for (const c of SECTORS[Math.round(((Math.atan2(y, x) + 2 * Math.PI) % (2 * Math.PI)) / (Math.PI / 4)) % 8]) from.stick.add(c);
    push();
  }
  el.stick.addEventListener("pointerdown", (e) => {
    if (!on || finger !== null) return;
    finger = e.pointerId;
    capture(el.stick, finger);
    stick(e);
  });
  el.stick.addEventListener("pointermove", (e) => e.pointerId === finger && stick(e));
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    el.stick.addEventListener(type, (e) => {
      if (e.pointerId !== finger) return;
      finger = null;
      from.stick.clear();
      el.knob.style.transform = "";
      push(true);
    });
  }
  for (const b of el.on.querySelectorAll("[data-hold]")) {
    b.addEventListener("pointerdown", (e) => {
      if (!on) return;
      e.preventDefault();
      capture(b, e.pointerId);
      b.classList.add("down");
      from.buttons.add(b.dataset.hold);
      push();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      b.addEventListener(type, () => {
        b.classList.remove("down");
        if (from.buttons.delete(b.dataset.hold)) push(true);
      });
    }
    b.addEventListener("contextmenu", (e) => e.preventDefault());
  }
  for (const b of el.on.querySelectorAll("[data-event]")) {
    b.addEventListener("click", () => press(b.dataset.event, b.dataset.value === undefined ? undefined
      : b.dataset.event === "speed" ? Number(b.dataset.value) : b.dataset.value));
  }
  el.pad.addEventListener("change", () => {
    onscreen = el.pad.checked;
    try { localStorage.setItem(STORE, onscreen ? "1" : "0"); } catch { /* private window */ }
    render();
  });
  el.take.addEventListener("click", () => {
    el.take.disabled = true;
    el.take.blur();
    send({ type: "drive", on: true });
  });

  // ------------------------------------------------------------------------------------------- gamepad (standard layout)
  function poll() {
    if (!on) return;
    polling = requestAnimationFrame(poll);
    const pad = [...(navigator.getGamepads?.() ?? [])].find((g) => g?.connected);
    from.gamepad.clear();
    if (pad) {
      const [x = 0, y = 0, turn = 0] = pad.axes, is = (i) => Boolean(pad.buttons[i]?.pressed);
      if (Math.hypot(x, y) >= PAD_DEAD) {
        for (const c of SECTORS[Math.round(((Math.atan2(-y, x) + 2 * Math.PI) % (2 * Math.PI)) / (Math.PI / 4)) % 8]) from.gamepad.add(c);
      }
      for (const [i, c] of Object.entries(PAD_BUTTONS)) if (is(i)) from.gamepad.add(c);
      if (Math.abs(turn) > 0.5) from.gamepad.add(turn < 0 ? "twist_left" : "twist_right");
      for (const [i, event] of Object.entries(PAD_EVENTS)) if (is(i) && !padWas[i]) press(...event);
      padWas = pad.buttons.map((b) => b.pressed);
    }
    push();
  }

  // ---------------------------------------------------------------------------------------------------------------- view
  function pill(text, tone = "") {
    const s = document.createElement("span");
    s.className = "pill small";
    s.dataset.tone = tone;
    s.textContent = text;
    return s;
  }
  const words = (s) => s.toLowerCase().replaceAll("_", " ");
  function render() {
    el.idle.hidden = on;
    el.on.hidden = !on;
    document.body.classList.toggle("driving", on);
    document.body.classList.toggle("onscreen", onscreen);
    el.pad.checked = onscreen;
    if (on) {
      const mode = robot.mode ?? "drive";
      document.body.dataset.mode = mode;
      el.pills.replaceChildren(
        pill(robot.busy ? robot.busy[0].toUpperCase() + robot.busy.slice(1) : mode === "drive" ? "Drive mode" : "Arm mode", robot.busy ? "watch" : ""),
        pill(robot.holding ? `Holding the ${words(robot.holding)}` : "Hand empty", robot.holding ? "ok" : ""),
        ...(robot.near ? [pill(`At the ${words(robot.near)}`)] : []));
      el.mode.textContent = mode === "drive" ? "Use the arm" : "Fold and drive";
      el.grip.textContent = robot.holding ? "Let go" : "Grip";
      el.speed.querySelectorAll("button").forEach((b, i) => {
        b.setAttribute("aria-checked", String(i === robot.speed));
        b.querySelector("small").textContent = SPEEDS[mode][i];
      });
    } else delete document.body.dataset.mode;
    onChange();
  }
  async function keepScreenOn(yes) {
    try {
      if (yes) wake = await navigator.wakeLock?.request("screen");
      else { await wake?.release(); wake = null; }
    } catch { wake = null; }
  }
  function turn(state) {
    on = state;
    clearInterval(beat);
    cancelAnimationFrame(polling);
    for (const s of Object.values(from)) s.clear();
    lastSent = "";
    padWas = [];
    if (on) {
      beat = setInterval(() => held().length && push(true), BEAT_MS);
      polling = requestAnimationFrame(poll);
    }
    keepScreenOn(on);
    render();
  }

  return {
    get on() { return on; },
    get robot() { return on ? robot : {}; },
    heard(msg) {                       // "manual": what the robot does, or how the turn at the controls ended
      if (msg.on) {
        robot = msg;
        if (on) render(); else turn(true);
        if (msg.message) toast(msg.message, msg.refused ? "watch" : "");
        return;
      }
      robot = {};
      turn(false);
      if (msg.label) toast(`Stopped safely (${msg.label}): ${msg.reason}`, "bad", 8000);
      else if (msg.reset) toast(`New blocks: ${msg.reset}`, "watch", 8000);
      else toast(msg.reason === "handed back" ? "Ready for a command" : `Handed back: ${msg.reason}`);
    },
    offer(possible, note) {
      el.take.disabled = !possible;
      el.note.textContent = note;
    },
    lost() { robot = {}; if (on) turn(false); },
    render,
  };
}
