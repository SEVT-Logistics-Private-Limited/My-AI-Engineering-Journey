// Gate M, real browser: the same trip by keyboard, by touch on a phone and by gamepad.
//
//   HOUSE_STAGE=1 uvicorn --factory house_fetch.web.server:serve --port 8000 &        the trip knows the Stage 1 surfaces
//   node scripts/browser_drive_check.cjs [http://127.0.0.1:8000/] [folder for pictures] [runs]      about 4 minutes for each device
//   DEVICES=phone,gamepad picks some of the three
//
// The trip: take the controls, try every control, drive to all rooms, fetch the kitchen's block by hand, put it on a drop slot,
// hand back, and let the robot fetch the next block from a typed command. What the robot did is read from the poses the
// page receives, not from what the page prints: a control that lights up but moves nothing fails. Exit code 1 on any failed check.
const { chromium, devices } = require("playwright");

const [URL_ = "http://127.0.0.1:8000/", OUT = ".", RUNS = "1"] = process.argv.slice(2);
const FIRST_KEY_MS = 300;            // plan M2: the first key moves the robot within this time
const SLOT_M = 0.05;                 // the block's middle this near the slot's middle counts as on it
const ANSWER_MS = 2000;              // the robot answers a button within this time: what it does now, or why not
const failed = [];
const began = Date.now();
let total = 0;

const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));
const quarter = (a) => { const q = Math.PI / 2; return a - q * Math.round(a / q); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms, step = 20) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (fn()) return Date.now() - t0;
    await sleep(step);
  }
  return null;
}
function rotate([x, y, z, w], v) {
  const t = [2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0])];
  return [v[0] + w * t[0] + y * t[2] - z * t[1], v[1] + w * t[1] + z * t[0] - x * t[2], v[2] + w * t[2] + x * t[1] - y * t[0]];
}

/** Everything the page is told, as one picture of the robot. */
class Robot {
  constructor(page) {
    this.manual = { on: false };
    this.said = [];
    this.held = [];                                                // what the page says is held
    this.view = 0;
    page.on("websocket", (ws) => {
      ws.on("framesent", (f) => { const m = JSON.parse(f.payload); if (m.type === "controls") { this.view = m.view; this.held = m.held; } });
      ws.on("framereceived", (f) => {
        const m = JSON.parse(f.payload);
        if (m.type === "scene") { this.scene = m; this.wrist = m.parts.indexOf(m.wrist.part); }
        if (m.type === "state") { this.before = this.state; this.state = m; this.at = Date.now(); }
        if (m.type === "manual") { this.manual = m; if (m.message) this.said.push(m.message); this.answered ||= Boolean(!m.on || m.busy || m.message); }
        if (m.type === "result") this.result = m;
        if (m.type === "status") this.status = m;
      });
    });
  }
  get base() { return this.state.base; }
  get grip() {
    const p = this.state.parts[this.wrist], o = rotate(p.slice(3), this.scene.wrist.grip), a = rotate(p.slice(3), [1, 0, 0]), t = rotate(p.slice(3), [0, 0, -1]);
    return { x: p[0] + o[0], y: p[1] + o[1], z: p[2] + o[2], yaw: Math.atan2(a[1], a[0]), lean: [t[0], t[1]] };
  }
  block(i) {
    const p = this.state.blocks[i], q = p.slice(3);
    const flat = [[1, 0, 0], [0, 1, 0], [0, 0, 1]].map((v) => rotate(q, v)).sort((a, b) => Math.abs(a[2]) - Math.abs(b[2]))[0];
    return { x: p[0], y: p[1], z: p[2], yaw: Math.atan2(flat[1], flat[0]) };
  }
  get speed() {
    if (!this.before) return 0;
    const dt = (this.state.t - this.before.t) / 1000 || 1;
    return Math.hypot(this.base[0] - this.before.base[0], this.base[1] - this.before.base[1]) / dt;
  }
}

// ---------------------------------------------------------------------------------------- three ways to hold the same controls
const KEY = { forward: "KeyW", back: "KeyS", left: "KeyA", right: "KeyD", turn_left: "KeyJ", turn_right: "KeyL", up: "KeyE", down: "KeyQ",
              twist_left: "KeyZ", twist_right: "KeyX", gripper: "Space", mode: "Tab", done: "Escape", speed: ["Digit1", "Digit2", "Digit3"] };
class Keyboard {
  constructor(page) { this.page = page; this.now = new Set(); }
  async hold(controls) {
    for (const c of this.now) if (!controls.has(c)) await this.page.keyboard.up(KEY[c]);
    for (const c of controls) if (!this.now.has(c)) await this.page.keyboard.down(KEY[c]);
    this.now = new Set(controls);
  }
  async press(name, value) {
    if (name === "go") await this.page.click(`[data-event="go"][data-value="${value}"]`);
    else if (!KEY[name]) await this.page.click(`[data-event="${name}"]`);              // some things have only a button
    else await this.page.keyboard.press(value === undefined ? KEY[name] : KEY[name][value]);
  }
}
class Touch {
  constructor(page, cdp) { this.page = page; this.cdp = cdp; this.now = ""; this.down = []; this.places = {}; }
  /** Where a button is. Looked up once per mode: a thumb knows where it is, and asking each time took this driver up to 0.5 s. */
  async centre(selector) {
    if (!this.places[selector]) {
      const b = await this.page.locator(selector).boundingBox();
      this.places[selector] = { x: b.x + b.width / 2, y: b.y + b.height / 2, r: b.width / 2 };
    }
    return this.places[selector];
  }
  async hold(controls) {
    const text = [...controls].sort().join();
    if (text === this.now) return;
    this.now = text;
    const points = [];
    const x = controls.has("right") - controls.has("left"), y = controls.has("back") - controls.has("forward");
    if (x || y) {
      const c = await this.centre("#stick"), k = (0.8 * c.r) / Math.hypot(x, y);
      points.push({ x: c.x + x * k, y: c.y + y * k, id: 1 });
    }
    let id = 2;
    for (const c of controls) {
      if (["forward", "back", "left", "right"].includes(c)) continue;
      const b = await this.centre(`[data-hold="${c}"]`);
      points.push({ x: b.x, y: b.y, id: id++ });
    }
    if (this.down.length) await this.cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    if (points.length) await this.cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: points });
    this.down = points;
  }
  async press(name, value) {
    if (name !== "speed") this.places = {};                         // the other mode has other buttons
    await this.page.tap(`#drive-on [data-event="${name}"]${value === undefined ? "" : `[data-value="${value}"]`}`);
  }
}
const PAD = { turn_left: 4, turn_right: 5, down: 6, up: 7, gripper: 0, mode: 3, done: 9, go: { KITCHEN: 12, HALL: 13, BEDROOM_1: 14, BEDROOM_2: 15 } };
class Gamepad {
  constructor(page, robot) { this.page = page; this.robot = robot; }
  static script = () => {
    window.pad = { connected: true, axes: [0, 0, 0, 0], buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0 })) };
    navigator.getGamepads = () => [window.pad];
  };
  async set(axes, buttons) {
    await this.page.evaluate(([a, b]) => { window.pad.axes = a; window.pad.buttons.forEach((x, i) => { x.pressed = b.includes(i); }); }, [axes, buttons]);
  }
  async hold(c) {
    const text = [...c].sort().join();
    if (text === this.now) return;
    this.now = text;
    await this.set([c.has("right") - c.has("left"), c.has("back") - c.has("forward"), c.has("twist_right") - c.has("twist_left"), 0],
      [...c].filter((k) => PAD[k] !== undefined).map((k) => PAD[k]));
  }
  async press(name, value) {
    if (name === "speed") {                                         // one button goes round: slow, medium, fast
      for (let i = 0; i < 3 && this.robot.manual.speed !== value; i += 1) { await this.push(2); await sleep(250); }
    } else if (PAD[name] === undefined) await this.page.click(`[data-event="${name}"]`);
    else await this.push(name === "go" ? PAD.go[value] : PAD[name]);
  }
  async push(i) {
    this.now = null;
    await this.set([0, 0, 0, 0], [i]);
    await sleep(150);
    await this.set([0, 0, 0, 0], []);
    await sleep(50);
  }
}

// --------------------------------------------------------------------------------------------- driving as a person does: by eye
class Driver {
  constructor(name, page, robot, input) { Object.assign(this, { name, page, r: robot, in: input }); }
  check(what, ok, detail = "") {
    total += 1;
    if (!ok) failed.push(`${this.name}: ${what} ${detail}`);
    console.log(`${ok ? "PASS" : "FAIL"} ${String(Math.round((Date.now() - began) / 1000)).padStart(4)} s  ${this.name}: ${what}${detail === "" ? "" : `  (${detail})`}`);
    return ok;
  }
  keys(dx, dy, near) {
    const c = Math.cos(this.r.view), s = Math.sin(this.r.view), ahead = c * dx + s * dy, left = -s * dx + c * dy, big = Math.max(Math.abs(ahead), Math.abs(left));
    const out = new Set();
    if (big < near) return out;
    if (Math.abs(ahead) > 0.38 * big && Math.abs(ahead) > 0.6 * near) out.add(ahead > 0 ? "forward" : "back");
    if (Math.abs(left) > 0.38 * big && Math.abs(left) > 0.6 * near) out.add(left > 0 ? "left" : "right");
    return out;
  }
  async press(name, value, ms = 60000) {
    await this.in.hold(new Set());
    this.r.said.length = 0;
    this.r.answered = false;
    await this.in.press(name, value);
    await until(() => this.r.answered, ANSWER_MS);                 // before a drive it plans the whole way first: up to 0.8 s (H65)
    await until(() => !this.r.manual.on || (!this.r.manual.busy && !this.r.manual.moving), ms);
    await sleep(120);
    return this.r.said.at(-1) ?? "";
  }
  async speed(n) { if (this.r.manual.speed !== n) await this.press("speed", n); }
  /** Hold one control for a while; returns what `measure` changed by. Timed from when the page hears it: three pages drawn
   *  without a graphics card can be late, and how fast the first control works has its own check. */
  async nudge(control, ms, measure) {
    const before = measure();
    await this.in.hold(new Set([control]));
    await until(() => this.r.held.includes(control), 2000);
    await sleep(ms);
    await this.in.hold(new Set());
    await until(() => !this.r.held.length, 2000);
    await until(() => !this.r.manual.moving && this.r.speed < 1e-3, 2000);
    await sleep(120);
    return [before, measure()];
  }
  /** Bring the grip point to a place on the map. */
  async handTo(goal, near = 0.005, seconds = 45) {
    const end = Date.now() + seconds * 1000;
    let quiet = 0;
    while (Date.now() < end && this.r.manual.on) {
      const g = this.r.grip, dx = goal.x - g.x, dy = goal.y - g.y, dz = goal.z - g.z, far = Math.max(Math.hypot(dx, dy), Math.abs(dz));
      const held = this.keys(dx, dy, near);
      if (Math.abs(dz) > near) held.add(dz > 0 ? "up" : "down");
      const off = goal.yaw === undefined ? 0 : quarter(goal.yaw - g.yaw);
      if (Math.abs(off) > 0.05) held.add(off > 0 ? "twist_left" : "twist_right");
      if (!held.size) {
        await this.in.hold(held);
        if ((quiet += 1) > 6) return true;
        await sleep(50);
        continue;
      }
      quiet = 0;
      if (far < 0.09 && this.r.manual.speed !== 0) await this.speed(0);
      else if (far > 0.16 && this.r.manual.speed !== 1) await this.speed(1);
      await this.in.hold(held);
      await sleep(30);
      if (far < 0.02 && Math.abs(off) < 0.12) {                     // tap, look, tap: the picture is a moment behind the hand
        await this.in.hold(new Set());
        await sleep(220);
      }
    }
    await this.in.hold(new Set());
    return false;
  }
}

async function allControls(d) {
  const { r } = d;
  await d.speed(1);
  await sleep(600);                                                 // the camera has come to rest
  const from = r.base.slice(), t0 = Date.now();
  await d.in.hold(new Set(["back"]));
  const first = await until(() => Math.hypot(r.base[0] - from[0], r.base[1] - from[1]) > 0.0005, 3000, 5);
  d.check("the first control moves the robot within 0.3 s", first !== null && first <= FIRST_KEY_MS, first === null ? "nothing moved" : `${Date.now() - t0} ms`);
  await sleep(500);
  await d.in.hold(new Set());
  await sleep(500);
  for (const [control, way] of [["back", Math.PI], ["left", Math.PI / 2], ["right", -Math.PI / 2], ["forward", 0]]) {
    const [a, b] = await d.nudge(control, 500, () => r.base.slice());
    const far = Math.hypot(b[0] - a[0], b[1] - a[1]), off = Math.abs(wrap(Math.atan2(b[1] - a[1], b[0] - a[0]) - r.view - way));
    d.check(`${control} drives that way on the screen`, far > 0.03 && off < 0.3, `${Math.round(far * 1000)} mm, ${Math.round((off * 180) / Math.PI)}° off`);
  }
  for (const [control, sign] of [["turn_left", 1], ["turn_right", -1]]) {
    const [a, b] = await d.nudge(control, 500, () => r.base[2]);
    d.check(`${control} turns the robot`, wrap(b - a) * sign > 0.05, `${Math.round((wrap(b - a) * 180) / Math.PI)}°`);
  }
}

async function armControls(d) {
  const { r } = d;
  // From the look pose each time: at the edge of its box the hand slides along it instead, as it should.
  for (const [control, way] of [["back", Math.PI], ["left", Math.PI / 2], ["right", -Math.PI / 2], ["forward", 0]]) {
    await d.press("look");
    const [a, b] = await d.nudge(control, 400, () => r.grip);
    const far = Math.hypot(b.x - a.x, b.y - a.y), off = Math.abs(wrap(Math.atan2(b.y - a.y, b.x - a.x) - r.view - way));
    d.check(`${control} moves the hand that way on the screen`, far > 0.015 && off < 0.35, `${Math.round(far * 1000)} mm, ${Math.round((off * 180) / Math.PI)}° off`);
  }
  for (const [control, sign] of [["down", -1], ["up", 1]]) {
    const [a, b] = await d.nudge(control, 500, () => r.grip.z);
    d.check(`${control} moves the hand ${control}`, (b - a) * sign > 0.015, `${Math.round((b - a) * 1000)} mm`);
  }
  for (const [control, sign] of [["twist_left", 1], ["twist_right", -1]]) {
    const [a, b] = await d.nudge(control, 500, () => r.grip.yaw);
    d.check(`${control} turns the hand`, wrap(b - a) * sign > 0.05, `${Math.round((wrap(b - a) * 180) / Math.PI)}°`);
  }
}

async function trip(d, shot) {
  const { r, page } = d;
  const words = (id) => ({ KITCHEN: "the kitchen", BEDROOM_1: "bedroom 1", BEDROOM_2: "bedroom 2", HALL: "the hall" })[id];
  for (const room of ["BEDROOM_2", "BEDROOM_1", "KITCHEN"]) {      // first the way that takes longest to plan
    const said = await d.press("go", room), [x0, y0, x1, y1] = r.scene.rooms[room];
    d.check(`Go to ${words(room)}`, said.startsWith(`In ${words(room)}`) && r.base[0] > x0 && r.base[0] < x1 && r.base[1] > y0 && r.base[1] < y1, said);
  }
  d.check("Arm mode over the table", (await d.press("mode")).startsWith("Arm mode"), r.manual.near ?? "");
  d.check("the wrist camera's picture shows", await page.isVisible("#wrist"));
  await armControls(d);

  const [x0, y0, x1, y1] = r.scene.rooms.KITCHEN;
  const i = r.state.blocks.findIndex((b) => b[0] > x0 && b[0] < x1 && b[1] > y0 && b[1] < y1), b = r.block(i), name = r.scene.blocks[i].name;
  const lean = r.grip.lean, over = 0.12;                            // come down along the hand's own direction
  await d.handTo({ x: b.x - lean[0] * over, y: b.y - lean[1] * over, z: b.z + 0.12, yaw: b.yaw }, 0.006);
  if (shot) await page.screenshot({ path: `${OUT}/${d.name}-reach.png` });
  const reached = await d.handTo({ x: b.x, y: b.y, z: b.z + 0.034 }, 0.005);          // the grip point stays 5 cm above every surface
  const said = await d.press("gripper");
  d.check("grips the kitchen's block", r.manual.holding === name, reached ? said : `did not get there; ${said}`);
  const g = r.grip;
  await d.handTo({ x: g.x, y: g.y, z: g.z + 0.11 }, 0.01);
  d.check("lifts it", r.block(i).z > b.z + 0.08, `${Math.round(1000 * (r.block(i).z - b.z))} mm`);
  await d.press("mode");
  d.check("drives to the drop table with it", (await d.press("go", "HALL")).startsWith("In the hall") && r.manual.holding === name, r.said.at(-1));
  await d.press("mode");
  const slot = r.scene.slots[1], held = r.block(i), hand = r.grip;
  await d.handTo({ x: hand.x + slot[0] - held.x, y: hand.y + slot[1] - held.y, z: hand.z }, 0.005);
  await d.speed(1);
  await d.in.hold(new Set(["down"]));
  await until(() => r.block(i).z < r.scene.slot_height + r.scene.block_size / 2 + 0.012 || r.said.some((m) => m.includes("below")), 8000);
  await d.press("gripper");
  await sleep(500);
  const at = r.block(i), off = Math.hypot(at.x - slot[0], at.y - slot[1]);
  d.check("puts it on slot 2", !r.manual.holding && off < SLOT_M && Math.abs(at.z - r.scene.slot_height - r.scene.block_size / 2) < 0.004, `${Math.round(off * 1000)} mm from the middle`);
  await d.nudge("up", 900, () => r.grip.z);
  if (shot) await page.screenshot({ path: `${OUT}/${d.name}-placed.png` });
  await d.press("done");
  d.check("Done hands back", (await until(() => !r.manual.on, 20000)) !== null && r.manual.ok, r.manual.reason);

  // The robot takes over from exactly this state, and fetches the next block.
  await page.waitForSelector("#text:not([disabled])", { timeout: 10000 });
  await page.fill("#text", "bring the block from bedroom 1");
  await page.click("#send");
  await until(() => r.result, 120000, 200);
  d.check("a typed command works right after", r.result?.kind === "success", r.result?.message ?? "no result");
  if (shot) await page.screenshot({ path: `${OUT}/${d.name}-done.png` });
}

async function run(name, browser, options, makeInput, extra) {
  const context = await browser.newContext(options), page = await context.newPage(), errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(e.message));
  if (name === "gamepad") await page.addInitScript(Gamepad.script);
  const robot = new Robot(page);
  await page.goto(URL_);
  const input = await makeInput(page, robot, context), d = new Driver(name, page, robot, input);
  try {
    await page.waitForSelector("#take:not([disabled])", { timeout: 60000 });
    if (name === "phone") await page.tap("#take"); else await page.click("#take");
    d.check("Take the controls", (await until(() => robot.manual.on, 5000)) !== null);
    await sleep(400);
    await extra?.(d);
    await allControls(d);
    if (name === "laptop") await laptopOnly(d);
    await trip(d, true);
  } catch (e) {
    d.check("no step breaks off", false, e.message.split("\n")[0]);
    await page.screenshot({ path: `${OUT}/${name}-broken.png` }).catch(() => {});
  }
  d.check("no errors on the page", errors.length === 0, errors[0] ?? "");
  await context.close();
}

async function laptopOnly(d) {
  const { r, page } = d;
  await page.focus("#done");
  await page.keyboard.press("Space");
  await sleep(400);
  d.check("Space on a focused Done does not press it", r.manual.on, r.said.at(-1) ?? "");
  // The window loses its focus with a key down: the robot stops by itself.
  await page.keyboard.down("KeyS");
  await sleep(400);
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  const stopped = await until(() => r.speed < 1e-3, 3000);
  d.check("stops when the window loses its focus", stopped !== null && stopped < 1300, `${stopped} ms`);
  await page.keyboard.up("KeyS");
  await d.nudge("forward", 400, () => 0);
  // After looking around, "forward" is still away from the camera.
  const box = await page.locator("#view").boundingBox();
  await page.mouse.move(box.x + 300, box.y + 300);
  await page.mouse.down();
  await page.mouse.move(box.x + 520, box.y + 320, { steps: 10 });
  await page.mouse.up();
  await sleep(300);
  const [a, b] = await d.nudge("forward", 500, () => r.base.slice());
  const off = Math.abs(wrap(Math.atan2(b[1] - a[1], b[0] - a[0]) - r.view));
  d.check("after looking around, forward still goes into the screen", Math.hypot(b[0] - a[0], b[1] - a[1]) > 0.03 && off < 0.3, `${Math.round((off * 180) / Math.PI)}° off`);
  await page.click('[data-view="follow"]');
  await page.evaluate(() => document.activeElement.blur());
}

const DEVICES = {
  laptop: [{ viewport: { width: 1366, height: 820 } }, async (page) => new Keyboard(page), async (d) => {
    d.check("shows the key guide, no joystick", (await d.page.isVisible("#keymap")) && !(await d.page.isVisible("#pad")));
  }],
  phone: [devices["iPhone 13"], async (page, _, context) => new Touch(page, await context.newCDPSession(page)), async (d) => {
    d.check("shows the joystick, no key guide", !(await d.page.isVisible("#keymap")) && (await d.page.isVisible("#pad")));
    const size = await d.page.evaluate(() => [document.documentElement.scrollWidth - innerWidth, document.querySelector("#drive").getBoundingClientRect().bottom - innerHeight]);
    d.check("everything fits the phone's screen", size[0] <= 0 && size[1] <= 0, size.map(Math.round).join(", "));
  }],
  gamepad: [{ viewport: { width: 1366, height: 820 } }, async (page, robot) => new Gamepad(page, robot)],
};

async function main() {
  const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader"] });
  const only = process.env.DEVICES?.split(",") ?? Object.keys(DEVICES);
  for (let n = 1; n <= Number(RUNS); n += 1) {
    if (Number(RUNS) > 1) console.log(`-- run ${n} of ${RUNS}`);
    for (const name of only) await run(name, browser, ...DEVICES[name]);         // one at a time: a page drawn without a graphics card needs the whole machine
  }
  await browser.close();
  console.log(failed.length ? `\nFAILED ${failed.length} of ${total} checks:\n${failed.join("\n")}` : `\nall ${total} checks passed`);
  process.exit(failed.length ? 1 : 0);
}

if (require.main === module) main(); else module.exports = { Driver, Robot };          // tests/test_browser_check.py
