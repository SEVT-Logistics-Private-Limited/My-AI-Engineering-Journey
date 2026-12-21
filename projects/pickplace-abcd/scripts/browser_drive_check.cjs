// Drive the web demo in a real browser with real key presses and check the robot really moves (F24).
//
//   ABCD_PUBLIC=1 uvicorn --factory pickplace_abcd.web.server:serve --port 8765 &
//   node scripts/browser_drive_check.cjs http://127.0.0.1:8765/ /tmp/shots
//
// The robot's motion is read from the state stream the page receives (the hand link's pose, link 1's heading),
// not from what the page prints, so a control that lights its key but moves nothing fails. Exit code 1 on any
// failed check; every check is printed.
const { chromium, devices } = require("playwright");

const URL = process.argv[2] || "http://127.0.0.1:8765/";
const OUT = process.argv[3] || ".";
const GLIDE_MAX_MS = 5000;           // let go of a turn: back on a station, every control working, within 5 s
const results = [];
function check(name, ok, detail = "") {
  results.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  " + detail : ""}`);
}

const yawOf = (q) => Math.atan2(2 * (q[3] * q[2] + q[0] * q[1]), 1 - 2 * (q[1] * q[1] + q[2] * q[2]));
const deg = (r) => (r * 180) / Math.PI;
const wrap = (d) => ((((d + 180) % 360) + 360) % 360) - 180;

function tracker(page) {
  const t = { hand: null, handYaw: 0, heading: 0, block: null, base: null, manual: {}, manuals: [], ticks: 0 };
  page.on("websocket", (ws) => ws.on("framereceived", (f) => {
    let m;
    try { m = JSON.parse(f.payload); } catch { return; }
    if (m.type === "state" && Array.isArray(m.links)) {
      const h = m.links[8], l1 = m.links[1];             // VISUAL_LINKS: 8 = panda_hand, 1 = link1
      t.hand = h.slice(0, 3);
      t.handYaw = deg(yawOf(h.slice(3, 7)));
      t.heading = deg(yawOf(l1.slice(3, 7)));
      t.base = m.links[0].slice(0, 3);
      if (Array.isArray(m.cube_pose)) t.block = m.cube_pose.slice(0, 3);
      t.ticks++;
    } else if (m.type === "manual") {
      t.manual = { ...t.manual, ...m };
      t.manuals.push(m);
    }
  }));
  return t;
}
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

async function waitFor(fn, ms, step = 50) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (fn()) return Date.now() - t0;
    await new Promise((r) => setTimeout(r, step));
  }
  return null;
}

async function holdKey(page, key, ms) {
  await page.keyboard.down(key);
  await page.waitForTimeout(ms);
  await page.keyboard.up(key);
  await page.waitForTimeout(250);
}

// Every hand control moves the robot: each move key changes the hand position, each wrist key the hand's yaw,
// Space the gripper.
async function allKeysWork(page, t, label) {
  for (const [key, opposite] of [["KeyW", "KeyS"], ["KeyA", "KeyD"], ["KeyE", "KeyQ"]]) {
    for (const k of [key, opposite]) {
      const before = t.hand.slice();
      await holdKey(page, k, 700);
      const moved = dist(before, t.hand);
      check(`${label}: ${k} moves the hand`, moved > 0.004, `${(moved * 1000).toFixed(1)} mm`);
    }
  }
  for (const k of ["KeyZ", "KeyX"]) {
    const before = t.handYaw;
    await holdKey(page, k, 700);
    const turned = Math.abs(wrap(t.handYaw - before));
    check(`${label}: ${k} turns the wrist`, turned > 2, `${turned.toFixed(1)} deg`);
  }
  for (const want of [true, false]) {
    await page.keyboard.press("Space");
    const ms = await waitFor(() => t.manual.gripper_closed === want, 3000);
    check(`${label}: Space ${want ? "closes" : "opens"} the gripper`, ms !== null, ms !== null ? `${ms} ms` : "no change");
  }
}

// Hold J (or L if J goes the wrong way) until link 1 faces `target` degrees, then let go.
async function turnTo(page, t, target, tol = 4) {
  let key = "KeyJ";
  await page.keyboard.down(key);
  let last = t.heading, flipped = false;
  const t0 = Date.now();
  while (Date.now() - t0 < 30000) {
    await page.waitForTimeout(80);
    const err = wrap(target - t.heading);
    if (Math.abs(err) < tol) break;
    const moving = wrap(t.heading - last);
    if (!flipped && Math.abs(moving) > 0.3 && Math.sign(moving) !== Math.sign(err)) {
      await page.keyboard.up(key);
      key = key === "KeyJ" ? "KeyL" : "KeyJ";
      await page.keyboard.down(key);
      flipped = true;
    }
    last = t.heading;
  }
  await page.keyboard.up(key);
  return t.heading;
}

async function laptop(browser) {
  const page = await browser.newPage({ viewport: { width: 1366, height: 820 } });
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(e.message));
  const t = tracker(page);
  await page.goto(URL);
  await page.waitForSelector("#take:not([disabled])", { timeout: 90000 });
  await page.click("#take");
  const started = await waitFor(() => t.manual.on === true && t.manual.mode === "station", 60000);
  check("laptop: take the controls", started !== null, t.manual.station || "");
  await waitFor(() => t.hand !== null, 5000);
  check("laptop: key guide shown, joystick hidden",
    await page.isVisible("#keymap") && !(await page.isVisible("#pad")));

  await allKeysWork(page, t, "laptop at the start station");

  // Space with a panel button focused toggles the gripper only: it never presses the button (Done, Go to, speed).
  await page.focus("#done");
  await page.keyboard.press("Space");
  await page.waitForTimeout(800);
  check("laptop: Space with Done focused toggles the gripper and does not hand back",
    t.manual.on === true && t.manual.gripper_closed === true);
  await page.keyboard.press("Space");
  await waitFor(() => t.manual.gripper_closed === false, 3000);

  // The user's video: slow speed, turn to 3 degrees (in front, between A and D), let go, keep pressing keys.
  await page.keyboard.press("Digit1");
  await page.waitForTimeout(300);
  const at = await turnTo(page, t, 3);
  check("laptop: turned to the front (between A and D), as in the video", Math.abs(wrap(at - 3)) < 6, `${at.toFixed(1)} deg`);
  await page.keyboard.down("KeyW");                     // a hand key held while it glides: acts on arrival
  const shot = page.screenshot({ path: `${OUT}/laptop-gliding.png` });   // taken alongside, not timed
  const glide = await waitFor(() => t.manual.mode === "station", GLIDE_MAX_MS + 2000);
  await shot;
  const pos0 = t.hand.slice();
  await page.waitForTimeout(700);
  await page.keyboard.up("KeyW");
  check("laptop: let go in front: back on a station within 5 s", glide !== null && glide <= GLIDE_MAX_MS,
    glide !== null ? `${glide} ms, at ${t.manual.station}` : "still turning");
  check("laptop: W held through the glide moves the hand on arrival", dist(pos0, t.hand) > 0.004,
    `${(dist(pos0, t.hand) * 1000).toFixed(1)} mm`);
  const said = t.manuals.some((m) => (m.message || "").includes("Gliding onto"));
  check("laptop: the glide is said on the page (never silent)", said);
  await allKeysWork(page, t, "laptop after the glide");

  // Into joint 1's guard at full speed, let go: it stops there, says so, and comes back to a station.
  await page.keyboard.press("Digit3");
  await page.keyboard.down("KeyJ");
  const guard = await waitFor(() => t.manuals.some((m) => (m.message || "").startsWith("That's as far")), 15000);
  if (guard === null) {                                 // J went the near way: the guard is the other way round
    await page.keyboard.up("KeyJ");
    await page.keyboard.down("KeyL");
    await waitFor(() => t.manuals.some((m) => (m.message || "").startsWith("That's as far")), 15000);
    await page.keyboard.up("KeyL");
  } else {
    await page.keyboard.up("KeyJ");
  }
  check("laptop: turning into the guard says so", t.manuals.some((m) => (m.message || "").startsWith("That's as far")));
  const back = await waitFor(() => t.manual.mode === "station", GLIDE_MAX_MS + 2000);
  check("laptop: let go at the guard: back on a station within 5 s", back !== null && back <= GLIDE_MAX_MS,
    back !== null ? `${back} ms, at ${t.manual.station}` : "still turning");
  await allKeysWork(page, t, "laptop after the guard");

  // Orbit the camera (drag), then W still moves the hand.
  const box = await page.locator("#view").boundingBox();
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.8, box.y + box.height * 0.45, { steps: 12 });
  await page.mouse.up();
  const before = t.hand.slice();
  await holdKey(page, "KeyW", 700);
  check("laptop: after orbiting the camera, W moves the hand", dist(before, t.hand) > 0.004,
    `${(dist(before, t.hand) * 1000).toFixed(1)} mm`);
  await page.screenshot({ path: `${OUT}/laptop.png` });

  // Done (Esc) hands back; a typed command then runs.
  await page.keyboard.press("Escape");
  const off = await waitFor(() => t.manual.on === false, 60000);
  check("laptop: Esc hands back", off !== null, t.manual.reason || "");
  await page.waitForSelector("#text:not([disabled])", { timeout: 60000 });
  // To a station the block is not at, so it is a real move (to its own station the planner rightly refuses).
  const STATIONS = { A: 45, B: 130, C: -130, D: -45 };
  const blockAt = Object.keys(STATIONS).reduce((best, k) => {
    const yaw = deg(Math.atan2(t.block[1] - t.base[1], t.block[0] - t.base[0]));
    return Math.abs(wrap(yaw - STATIONS[k])) < Math.abs(wrap(yaw - STATIONS[best])) ? k : best;
  }, "A");
  const dest = blockAt === "B" ? "D" : "B";
  await page.fill("#text", `move the block to station ${dest}`);
  await page.click("#send");
  await page.waitForSelector("#result:not([hidden])", { timeout: 180000 });
  const res = (await page.textContent("#result")).trim();
  check(`laptop: a typed command after driving (block at ${blockAt}, to ${dest})`, /^Done/i.test(res), res.slice(0, 80));
  check("laptop: no console errors", errors.length === 0, errors.slice(0, 3).join(" | "));
  await page.close();
}

// F25: the robot model arrives late (as over the internet), so the 3D view starts drawing just before someone can
// take the controls. Without a GPU its first, sharpest frames took 300 ms or more; the held-key messages (every
// 100 ms) waited behind them and the robot stops 300 ms after the last one, so the first key pressed did nothing.
// The controls must be offered only once the view is drawn, the first key must move the hand, and held-key
// messages must never be more than HELD_GAP_MAX_MS apart. Timed inside the page (the send itself), not from
// the browser's network events, which the same busy thread delays.
const LATE_MODEL_MS = 2500;
const HELD_GAP_MAX_MS = 250;
async function lateView(browser) {
  const page = await browser.newPage({ viewport: { width: 1366, height: 820 } });
  await page.addInitScript(() => {
    window.__sent = [];
    const send = WebSocket.prototype.send;
    WebSocket.prototype.send = function (d) {
      if (typeof d === "string" && d.includes('"controls"')) window.__sent.push([performance.now(), d]);
      return send.call(this, d);
    };
  });
  await page.route("**/panda.glb", async (r) => { await new Promise((res) => setTimeout(res, LATE_MODEL_MS)); await r.continue(); });
  const t = tracker(page);
  await page.goto(URL);
  await page.waitForSelector("#take:not([disabled])", { timeout: 90000 });
  check("late 3D view: the controls are offered only once the robot is drawn", await page.isVisible("#view canvas"));
  await page.click("#take");
  await waitFor(() => t.manual.on === true && t.manual.mode === "station", 60000);
  await waitFor(() => t.hand !== null, 5000);
  const before = t.hand.slice();
  await page.evaluate(() => { window.__sent.length = 0; });
  await holdKey(page, "KeyW", 700);
  const moved = dist(before, t.hand);
  check("late 3D view: the first W pressed moves the hand", moved > 0.004, `${(moved * 1000).toFixed(1)} mm`);
  const sent = await page.evaluate(() => window.__sent);
  const held = sent.filter(([, d]) => d.includes("forward"));
  const times = [...held.map(([ms]) => ms), ...sent.filter(([ms, d]) => ms > (held.at(-1)?.[0] ?? 0) && !d.includes("forward")).slice(0, 1).map(([ms]) => ms)];
  const gaps = times.slice(1).map((ms, i) => ms - times[i]);
  const worst = gaps.length ? Math.max(...gaps) : Infinity;
  check(`late 3D view: held-key messages at most ${HELD_GAP_MAX_MS} ms apart`, worst <= HELD_GAP_MAX_MS,
    `${held.length} sent, longest gap ${Number.isFinite(worst) ? Math.round(worst) : "none"} ms`);
  await page.click("#done").catch(() => {});
  await page.close();
}

async function phone(browser) {
  const ctx = await browser.newContext({ ...devices["iPhone 13"] });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const t = tracker(page);
  await page.goto(URL);
  await page.waitForSelector("#take:not([disabled])", { timeout: 90000 });
  await page.tap("#take");
  await waitFor(() => t.manual.on === true && t.manual.mode === "station", 60000);
  await waitFor(() => t.hand !== null, 5000);
  check("phone: joystick shown, key guide hidden", await page.isVisible("#pad") && !(await page.isVisible("#keymap")));
  // Real touches through the browser's input pipeline (CDP), not synthetic DOM events: what a finger does.
  const cdp = await ctx.newCDPSession(page);
  const hold = async (sel, ms) => {
    const b = await page.locator(sel).first().boundingBox();
    const point = { x: b.x + b.width / 2, y: b.y + b.height / 2, id: 1 };
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [point] });
    await page.waitForTimeout(ms);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await page.waitForTimeout(250);
  };
  let before = t.hand.slice();
  await hold('#pad .hold[data-hold="up"]', 700);
  check("phone: ▲ moves the hand up", t.hand[2] - before[2] > 0.004, `${((t.hand[2] - before[2]) * 1000).toFixed(1)} mm`);
  // Turn with ↶ to the front of the arm's range and let go: it glides back onto a station.
  await page.tap('#speed button[data-speed="2"]');
  const h0 = t.heading;
  let turned = false;
  const seen = setInterval(() => { if (t.manual.mode === "turn") turned = true; }, 20);
  await hold('#pad .hold[data-turn="left"]', 1800);
  clearInterval(seen);
  check("phone: holding ↶ turns the arm", turned && Math.abs(t.heading - h0) > 5, `${(t.heading - h0).toFixed(1)} deg`);
  const glide = await waitFor(() => t.manual.mode === "station", GLIDE_MAX_MS + 2000);
  check("phone: let go of ↶: back on a station within 5 s", glide !== null && glide <= GLIDE_MAX_MS,
    glide !== null ? `${glide} ms, at ${t.manual.station}` : "still turning");
  before = t.hand.slice();
  await hold('#pad .hold[data-hold="down"]', 700);
  check("phone: ▼ moves the hand after the turn", before[2] - t.hand[2] > 0.004, `${((before[2] - t.hand[2]) * 1000).toFixed(1)} mm`);
  await page.tap("#grip");
  const g = await waitFor(() => t.manual.gripper_closed === true, 3000);
  check("phone: Grip closes the gripper", g !== null);
  await page.tap("#grip");
  await waitFor(() => t.manual.gripper_closed === false, 3000);
  await page.screenshot({ path: `${OUT}/phone.png` });
  await page.tap("#done");
  const off = await waitFor(() => t.manual.on === false, 60000);
  check("phone: Done hands back", off !== null);
  check("phone: no page errors", errors.length === 0, errors.slice(0, 3).join(" | "));
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader"] });
  try {
    await lateView(browser);
    await laptop(browser);
    await phone(browser);
  } catch (e) {
    check("no crash", false, String(e && e.stack || e).slice(0, 400));
  } finally {
    await browser.close();
  }
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
  process.exit(failed.length ? 1 : 0);
})();
