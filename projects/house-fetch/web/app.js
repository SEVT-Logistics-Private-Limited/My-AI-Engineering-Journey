// The House Fetch page: connects to its own robot, shows the house, takes sentences, and hands over the controls.
import { HouseView } from "./viewer.js";
import { createCamera } from "./camera.js";
import { createDrive } from "./drive.js";
import { createMap } from "./map.js";

const $ = (id) => document.getElementById(id);
const el = Object.fromEntries(["view", "loading", "loading-text", "loading-bar", "status", "status-text", "resume", "text", "send", "form", "examples",
  "reset", "again", "steps", "source", "result", "history", "tally", "views", "toast", "hint", "wrist", "wrist-name", "map", "why", "reader", "slots", "speedo"]
  .map((id) => [id.replace(/-(.)/g, (_, c) => c.toUpperCase()), $(id)]));
const PING_MS = 20000;
const DOUBLE_CLICK_MS = 500;           // the server takes no two commands closer together than 0.4 s
const STEP_NAMES = ["Go to the room", "Find the block", "Pick it up", "Carry it home", "Place it", "Done"];
const query = new URLSearchParams(location.search);
const QUALITY = ["high", "low"].find((q) => q === query.get("quality")) ?? "auto";
const token = new URLSearchParams(location.hash.slice(1)).get("token") ?? "";

let ws = null, view = null, map = null, house = null, ready = false, smooth = false, retry = 0, pinging = null, waiting = false;
let status = { busy: "", why: "", can_drive: false, slots: [], fetched: {} };
let help = false;                      // new blocks would help after the last answer
let command = null;                    // the running command: { text, room }
const tally = { done: 0, refused: 0, stopped: 0 };

const send = (msg) => ws?.readyState === 1 && ws.send(JSON.stringify(msg));
const camera = createCamera(el.view, { onChange: showViews });
const drive = createDrive({ send, toast, heading: camera.heading, onChange: refresh });

// -------------------------------------------------------------------------------------------------------------- connection
function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => {
    send({ type: "hello", token });
    clearInterval(pinging);
    pinging = setInterval(() => send({ type: "ping" }), PING_MS);
  };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    retry = 0;
    if (Object.hasOwn(on, msg.type)) on[msg.type](msg);
  };
  ws.onclose = (e) => {
    clearInterval(pinging);
    ready = false;
    drive.lost();
    refresh();
    if (e.reason === "token") return pill("bad", "This link is not valid. Ask for a new one");
    if (e.reason === "idle") {
      pill("wait", "Paused");
      el.resume.hidden = false;
      return;
    }
    pill("wait", e.reason === "full" ? "All places are taken. Trying again…" : "Connecting…");
    retry = Math.min(retry + 1, 5);
    setTimeout(connect, 500 * 2 ** retry);
  };
}
el.resume.addEventListener("click", () => {
  el.resume.hidden = true;
  pill("wait", "Connecting…");
  connect();
});

const on = {
  queue(m) {
    waiting = true;
    ready = false;
    pill("wait", `Number ${m.position} in line`);
    el.loadingText.textContent = `All ${m.robots} robots are in use. You are number ${m.position} in line; yours starts by itself.`;
    refresh();
  },
  async scene(m) {
    view?.dispose();
    smooth = waiting = false;
    answer("");
    refresh();
    el.loading.hidden = false;
    el.loadingText.textContent = "Loading the house…";
    camera.setHouse(m);
    house = m;
    map = createMap(el.map, m);
    view = new HouseView(el.view, m, {
      onFirstFrame: () => { el.loading.hidden = true; },
      onSettled: () => { smooth = true; refresh(); },
      onShow: shown,
      onFrame: (c) => camera.apply(c),
      onFail: failed,
    }, QUALITY);
    try {
      await view.load((f) => { el.loadingBar.style.transform = `scaleX(${Math.max(0.04, f)})`; });
      inset();
    } catch (e) { failed(e); }
  },
  ready(m) { ready = true; on.planner(m.planner); refresh(); },
  restarting(m) { ready = false; drive.lost(); toast(m.message, "watch"); refresh(); },
  planner(m) {
    el.reader.textContent = m.mode !== "service" ? "Sentences are read by the robot's own rules."
      : m.healthy === false ? "The planner does not answer. The robot's own rules read the sentences."
        : `Sentences are read by the planner${m.version ? ` ${m.version}` : ""}.`;
  },
  state(m) { view?.push(m); },
  status(m) {
    status = m;
    if (m.busy === "driving") answer("");                          // a person may move the blocks it speaks of
    refresh();
  },
  command(m) {
    command = { text: m.text };
    steps(null);
    answer(`On it: ${m.text}`);
    el.source.textContent = "reading…";
    camera.show("follow");
  },
  plan(m) {
    el.source.textContent = `${{ service: "planner", fallback: "own rules, planner not used", rules: "own rules" }[m.source]} · ${m.ms} ms`;
    el.source.dataset.tone = m.source === "fallback" ? "watch" : "";
    el.source.title = m.detail;                                      // why the planner was not used
    if (!m.steps.length) return;
    steps(m.steps);
    command.room = m.steps[0].location;
    map?.target(command.room);
  },
  step(m) {
    const items = [...el.steps.children];
    if (m.index === 5) for (const li of items.slice(0, 5)) if (!li.dataset.state) li.dataset.state = "skipped";     // nothing to fetch
    if (m.index < 3) for (const li of items.slice(m.index + 1)) delete li.dataset.state;                             // off to another place
    items[m.index].dataset.state = m.state;
    items[m.index].querySelector("small").textContent = m.text;
    if (m.index === 3) map?.target("HALL");
    if (m.at) ring(m.at);
    if (m.index > 1) ring(null);
    inset();
  },
  result(m) {
    const tone = { success: "ok", recovered: "ok", nothing: "watch", refused: "watch", stopped: "bad" }[m.kind];
    const [what, ...next] = m.message.split(". ");
    answer(what, tone, next.join(". "), m.seconds ? `${Math.round(m.seconds)} s of robot time${m.label ? ` · ${m.label}` : ""}` : "");
    help = m.kind === "nothing" || m.code === "PLAN_NOT_POSSIBLE";
    if (m.kind === "refused") el.source.textContent = "refused";
    tally[m.kind in tally ? m.kind : "done"] += 1;
    el.tally.textContent = `${tally.done} done · ${tally.refused} refused · ${tally.stopped} stopped`;
    remember(m, tone);
    map?.target(null);
    ring(null);
    command = null;
  },
  manual(m) {
    drive.heard(m);
    inset();
  },
  world(m) {
    view?.restart();
    if (!m.why) answer("");
    if (m.why) toast(`New blocks: ${m.why}`, "watch", 8000);
  },
  error(m) { toast(m.message, "watch"); refresh(); },
};

function failed(error) {
  el.loading.hidden = false;
  el.loading.classList.add("failed");
  el.loadingText.textContent = `No 3D picture: ${error.message}`;
  smooth = true;                                                   // never lock the controls behind a picture that will not come
  refresh();
}

// -------------------------------------------------------------------------------------------------------------- what shows
let before = null;
function shown(state) {
  camera.setRobot(state.base);
  map?.show(state);
  for (const b of el.examples.querySelectorAll("[data-room]")) {   // the block that lies in that room now, if there is one
    const [x0, y0, x1, y1] = house.rooms[b.dataset.room], i = state.blocks.findIndex(([x, y]) => x > x0 && x < x1 && y > y0 && y < y1);
    if (i < 0) delete b.dataset.block;
    else b.dataset.block = house.blocks[i].name;
  }
  if (before && state.t > before.t) {
    const v = Math.hypot(state.base[0] - before.base[0], state.base[1] - before.base[1]) / ((state.t - before.t) / 1000);
    speed += (v - speed) * 0.25;
    el.speedo.textContent = `${speed < 0.005 ? "0.00" : speed.toFixed(2)} m/s`;
  }
  before = state;
}
let speed = 0;

function ring(at) {
  view?.ring(at);
  map?.ring(at);
}

/** The picture of the camera above the room while the robot drives there. The wrist camera's, and the view from beside the arm, while
 *  the arm is out, by hand or on a command. */
function inset() {
  const running = [...el.steps.children].findIndex((li) => li.dataset.state === "running");
  const arm = drive.robot.mode === "arm" || (status.busy === "command" && [1, 2, 4].includes(running));
  const above = status.busy === "command" && running === 0 && command?.room ? command.room : null;
  el.wrist.hidden = !arm && !above;
  el.wristName.textContent = above ? "Ceiling camera" : "Wrist camera";
  camera.setArm(arm);
  if (view) {
    view.inset = arm || above ? el.wrist : null;
    view.above = above;
    view.aiming = drive.robot.mode === "arm";
  }
}

/** What the robot says, right under the text field: what happened, what to do now, and how long it took. */
function answer(text, tone = "", next = "", time = "") {
  const line = (textContent, className = "") => Object.assign(document.createElement("small"), { textContent, className });
  help = false;
  el.result.hidden = !text;
  el.result.dataset.tone = tone;
  el.result.replaceChildren(text, ...(next ? [line(next)] : []), ...(time ? [line(time, "quiet")] : []));
}

function pill(tone, text) {
  el.status.dataset.tone = tone;
  el.statusText.textContent = text;
}

function refresh() {
  inset();
  for (const b of el.examples.querySelectorAll("[data-room]")) b.toggleAttribute("data-fetched", b.dataset.room in status.fetched);
  el.again.hidden = !ready || Boolean(status.busy) || !(help || status.why);
  if (ws?.readyState !== 1 && !ready) return controls(false);
  if (!ready) {
    if (!waiting) pill("wait", "Starting your robot…");
    drive.offer(false, "Your robot is starting.");
    return controls(false);
  }
  if (status.busy === "driving") pill("busy", "You are driving");
  else if (status.busy) pill("busy", "Working");
  else if (status.stopped) pill("bad", status.can_drive ? "Stopped safely. Take over or reset" : "Stopped safely. Press Reset");
  else pill("ok", status.why || "Ready for a command");
  controls(!status.why, !status.busy);
  el.why.textContent = status.busy ? "" : status.why;
  drive.offer(status.can_drive && smooth, status.busy === "command" ? "The robot is busy with a command."
    : status.stopped && !status.can_drive ? "The robot stopped safely. Press Reset first."
      : smooth ? "Drive the robot, move its arm and carry blocks yourself." : "The picture is getting ready.");
  el.slots.replaceChildren(...[0, 1, 2].map((i) => {
    const s = document.createElement("span"), b = status.slots[i];
    s.textContent = i + 1;
    s.title = b ? `Slot ${i + 1}: ${b.toLowerCase().replace("_", " ")}` : `Slot ${i + 1}: free`;
    if (b) s.dataset.block = b;
    return s;
  }));
}
/** `answers`: the button of a room that was fetched still says so, also when no command can start now. */
function controls(enabled, answers = enabled) {
  el.text.disabled = el.send.disabled = !enabled;
  for (const b of el.examples.querySelectorAll("button")) b.disabled = !(enabled || (answers && b.hasAttribute("data-fetched")));
  el.reset.disabled = !ready;
}

function steps(plan) {
  [...el.steps.children].forEach((li, i) => {
    delete li.dataset.state;
    li.querySelector("b").textContent = STEP_NAMES[i];
    li.querySelector("small").textContent = "";
  });
  if (plan) {
    const words = (s) => s.toLowerCase().replace("_", " ");
    el.steps.children[0].querySelector("b").textContent = `Go to ${plan[0].location === "KITCHEN" ? "the kitchen" : words(plan[0].location)}`;
    el.steps.children[1].querySelector("b").textContent = `Find ${plan[1].object === "ANY_BLOCK" ? "a block" : `the ${words(plan[1].object)}`}`;
  }
}

function remember(m, tone) {
  el.history.querySelector(".empty")?.remove();
  const li = document.createElement("li");
  li.dataset.tone = tone;
  li.append(Object.assign(document.createElement("b"), { textContent: m.text }), Object.assign(document.createElement("small"), { textContent: m.message }));
  el.history.prepend(li);
  while (el.history.children.length > 20) el.history.lastChild.remove();
}

function showViews() {
  for (const b of el.views.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.view === camera.view && !(camera.view === "follow" && camera.turned)));
}

let hiding = null;
function toast(text, tone = "", ms = 3500) {
  el.toast.textContent = text;
  el.toast.dataset.tone = tone;
  el.toast.classList.add("show");
  clearTimeout(hiding);
  hiding = setTimeout(() => el.toast.classList.remove("show"), ms);
}

// ------------------------------------------------------------------------------------------------------------------ input
// A double click counts once. An answer moves the buttons below it, so the second click could even land on another button.
let clicked = -Infinity;
for (const area of [el.form, el.reset]) {
  area.addEventListener("click", (e) => {
    if (e.timeStamp - clicked > DOUBLE_CLICK_MS) clicked = e.timeStamp;
    else {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  }, true);
}
function ask(text) {
  send({ type: "instruct", text });
  controls(false);                                                 // until the robot answers
}
el.form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = el.text.value.trim();
  if (!text) return;
  ask(text);
  el.text.value = "";
});
el.examples.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) ask(b.dataset.say);
});
for (const b of [el.reset, el.again]) b.addEventListener("click", () => send({ type: "reset" }));
el.views.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) camera.show(b.dataset.view);
});
window.addEventListener("keydown", (e) => {
  if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
  if (e.code === "KeyF") camera.show("follow");
  if (e.code === "KeyM") camera.show(camera.view === "top" ? "follow" : "top");
});
el.view.addEventListener("pointerdown", () => el.hint.classList.add("gone"), { once: true });

connect();
drive.render();
showViews();
