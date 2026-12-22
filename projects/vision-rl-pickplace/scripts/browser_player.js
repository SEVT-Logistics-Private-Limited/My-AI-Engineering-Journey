// A scripted player for the browser remote control: completes pick-and-place through the real
// page the way a person would, reading only what the page receives (its state messages) and
// pressing keys, or touching the on-screen pad of a phone. It checks the plan's done-when
// end to end in a real browser, and its --log recordings, re-rendered by render_replay.js, are the
// demo GIFs in the README and docs/.
//
//   npm install playwright && npx playwright install chromium     # once
//   python scripts/serve_remote.py --task place                    # in another terminal
//   node scripts/browser_player.js http://127.0.0.1:8000/ keyboard
//   node scripts/browser_player.js http://127.0.0.1:8000/ touch --record out/   # phone, saves a .webm
//   node scripts/browser_player.js http://127.0.0.1:8000/ touch --portrait --screenshot phone.png
//
// A recording becomes a README GIF with ffmpeg, from where the episode starts (printed):
//   ffmpeg -ss <start> -i out/browser_player_keyboard.webm -vf "hqdn3d=3:3:8:8,fps=12,scale=640:-1:flags=lanczos,
//     split[a][b];[a]palettegen=stats_mode=diff:max_colors=128[p];[b][p]paletteuse=dither=none:diff_mode=rectangle"
//     remote_laptop.gif           # the phone (touch --portrait): fps=10, scale=300:-1, max_colors=96
//
// --screenshot saves one still mid-carry, the cube held above the goal (keyboard: a 1280x800
// laptop at 2x). --portrait holds the phone upright instead of sideways.
//
// --log <file.json> records the episode for scripts/render_replay.js, which re-renders it frame
// by frame in the 3D view: every message the page receives, the controls it sends, and when. A
// silent 3D watcher joins meanwhile, so the states carry every link's pose even when the page
// itself uses the (faster) video view: node scripts/browser_player.js <url>?view=video touch --log ep.json
//
// ai: watch the AI instead of driving. It drives a new page on arrival; the player records (--log) until
// it has ended --episodes episodes (default 3; the first may have begun before the page arrived), the
// frames of its camera inset included, and exits 0 when they all succeeded:
//   node scripts/browser_player.js "http://127.0.0.1:8000/?view=video" ai --log ai.json
//
// --instruct "<text>" gives an instruction through the page's own box instead (keyboard or touch), and
// checks the whole flow: the letters typed do not drive the arm, the plan appears (and says whose it is),
// each step ticks through running -> done, and the block ends up inside the named zone (from the scene
// message's zone and the state's cube position). Add --screenshot <file.png> for stills, mid-plan and at the end:
//   node scripts/browser_player.js http://127.0.0.1:8000/ keyboard --instruct "place the block in the green zone"
//   node scripts/browser_player.js http://127.0.0.1:8000/ touch --portrait --instruct "put the cube in the blue zone" --screenshot phone.png
//
// Exit code 0 when the episode ends in SUCCESS (the environment's own success rule).
// For HTTPS with a self-signed certificate set INSECURE=1.
const { chromium, devices } = require("playwright");
const fs = require("fs");

const [URL_, MODE = "keyboard"] = process.argv.slice(2);
const recordAt = process.argv.indexOf("--record");
const OUT = recordAt > 0 ? process.argv[recordAt + 1] || "." : null;
const shotAt = process.argv.indexOf("--screenshot");
const SHOT = shotAt > 0 ? process.argv[shotAt + 1] : null;
const PORTRAIT = process.argv.includes("--portrait");
const instrAt = process.argv.indexOf("--instruct");
const INSTRUCT = instrAt > 0 ? process.argv[instrAt + 1] : null;
const logAt = process.argv.indexOf("--log");
const LOG = logAt > 0 ? process.argv[logAt + 1] : null;
const episodesAt = process.argv.indexOf("--episodes");
const AI_EPISODES = episodesAt > 0 ? Number(process.argv[episodesAt + 1]) : 3;
// The operator camera's heading, from teleop.view_eye -> view_target in config/default.yaml.
const YAW = Math.atan2(0.0 - 0.25, 0.48 - 1.25);
const KEYS = { forward: "KeyW", back: "KeyS", left: "KeyA", right: "KeyD", up: "KeyE", down: "KeyQ" };
const XY = ["forward", "back", "left", "right"];
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const STALE_MS = 250;                                   // no state for this long: the view is stale (24 a second when live)
const flat = (e) => Math.hypot(e[0], e[1]);

function toView([ex, ey, ez]) {                         // robot frame -> as the camera shows it
  const c = Math.cos(YAW), s = Math.sin(YAW);
  return [c * ex + s * ey, -s * ex + c * ey, ez];
}

function controlsFor(err, thr = 0.005) {               // controls follow the camera: forward = into the screen
  const v = toView(err), held = [];
  if (v[0] > thr) held.push("forward"); else if (v[0] < -thr) held.push("back");
  if (v[1] > thr) held.push("left"); else if (v[1] < -thr) held.push("right");
  if (v[2] > thr) held.push("up"); else if (v[2] < -thr) held.push("down");
  return held;
}

(async () => {
  if (!URL_ || !["keyboard", "touch", "ai"].includes(MODE) || !(AI_EPISODES >= 1)) {
    console.error("usage: node browser_player.js <url> keyboard|touch|ai [--portrait] [--record <dir>] [--screenshot <file.png>] [--log <file.json>] [--episodes <n>]");
    process.exit(2);
  }
  const browser = await chromium.launch();
  const device = MODE === "touch" ? devices[PORTRAIT ? "iPhone 13" : "iPhone 13 landscape"]
    : { viewport: { width: 1280, height: 800 }, deviceScaleFactor: SHOT ? 2 : 1 };
  const ctx = await browser.newContext({
    ...device, ignoreHTTPSErrors: Boolean(process.env.INSECURE),
    ...(OUT ? { recordVideo: { dir: OUT, size: device.viewport } } : {}),
  });
  const page = await ctx.newPage();
  const videoStart = Date.now();
  let state = null, ended = null, scene = null, plan = null, planEnd = null;
  let stateAt = 0, asked = { level: 0, at: 0 };        // when the newest state arrived; the last speed key pressed
  const aiEnds = [];                                    // the AI's own episode ends (ai mode)
  const log = [];
  const messages = [];                                  // every JSON message the page received (--instruct)
  const sent = [];                                      // the controls, events and instructions the page sent
  page.on("websocket", (ws) => {
    ws.on("framereceived", (f) => {
      if (typeof f.payload !== "string") {
        // The AI's camera (0x02) is kept for render_replay.js, which shows it in the inset; video frames are not.
        if (LOG && f.payload[0] === 0x02) log.push({ t: Date.now() - videoStart, bin: f.payload.toString("base64") });
        return;
      }
      const m = JSON.parse(f.payload);
      if (m.type === "scene") scene = m;
      if (m.type === "plan") plan = m;
      if (m.type === "plan_done" || m.type === "plan_error") planEnd = m;
      if (m.type !== "state") messages.push(m);
      if (m.type === "state") { state = m; stateAt = Date.now(); }
      if (m.type === "episode_end" && m.driver !== "ai") ended = m;   // the AI's own episodes are not ours
      if (m.type === "episode_end" && m.driver === "ai") aiEnds.push(m);
      if (LOG) log.push({ t: Date.now() - videoStart, in: m });
    });
    ws.on("framesent", (f) => {
      if (typeof f.payload !== "string") return;
      const m = JSON.parse(f.payload);
      if (m.type === "controls" || m.type === "event" || m.type === "instruct") sent.push(m);
      if (LOG && (m.type === "controls" || m.type === "event" || m.type === "instruct")) log.push({ t: Date.now() - videoStart, out: m });
    });
  });
  await page.goto(URL_);
  while (!(state && state.ee && (await page.evaluate(() => document.getElementById("overlay").hidden)))) await sleep(100);
  const roleOk = await page.evaluate(() => document.getElementById("app").dataset.role === "controller");
  if (!roleOk) throw new Error("someone else is in control");
  const watcher = LOG ? watch3d(URL_) : null;
  // Saves the log (for render_replay.js) and the recording, and ends the run: exit code 0 when ok.
  async function finish(ok, name) {
    const video = OUT ? page.video() : null;
    // watchers: the silent 3D viewer counts as a watcher in the server's role messages; replays leave it out.
    if (LOG) fs.writeFileSync(LOG, JSON.stringify({ version: 1, mode: MODE, portrait: PORTRAIT, watchers: watcher ? 1 : 0, log }));
    watcher?.close();
    await ctx.close();
    if (video) fs.renameSync(await video.path(), `${OUT}/${name}${PORTRAIT ? "_portrait" : ""}.webm`);
    await browser.close();
    process.exit(ok ? 0 : 1);
  }
  if (MODE === "ai") return finish(await watchAi(), "browser_player_ai");
  if (INSTRUCT) return finish(await runInstruction(), `browser_player_instruct_${MODE}`);

  // Watch the AI (ai mode): it drives a new page on arrival. Waits until it has ended --episodes episodes
  // and reports each; true when it drove throughout and every one succeeded.
  async function watchAi() {
    const t0 = Date.now();
    while (state.driver !== "ai" && Date.now() - t0 < 30000) await sleep(50);
    if (state.driver !== "ai") { console.log("the AI is not driving"); return false; }
    aiEnds.length = 0;
    while (aiEnds.length < AI_EPISODES && state.driver === "ai" && Date.now() - t0 < 60000 * AI_EPISODES) await sleep(50);
    await sleep(2500);                                  // keep the last result banner in the log
    for (const e of aiEnds) console.log(`AI episode ${e.episode}: ${e.outcome} in ${e.seconds} s of robot time`);
    const ok = aiEnds.length === AI_EPISODES && aiEnds.every((e) => e.outcome === "SUCCESS");
    console.log(`ai: ${ok ? "ALL EPISODES SUCCEEDED" : "not every episode succeeded"} (${aiEnds.length}/${AI_EPISODES} recorded)`);
    return ok;
  }

  // One instruction, through the page's box (see the header). Returns true when everything checked out.
  async function runInstruction() {
    const problems = [];
    const check = (cond, what) => { if (!cond) { problems.push(what); console.log(`  FAIL ${what}`); } else console.log(`  ok   ${what}`); };
    const box = page.locator("#instruct-text");
    await page.waitForFunction(() => !document.getElementById("instruct").hidden, null, { timeout: 30000 });
    // Typing in the box must not drive the arm: the AI is driving now, and letters like w, a, s, d, p, n, i
    // are controls everywhere else on the page.
    await sleep(300);
    const mark = sent.length;
    if (MODE === "touch") await box.tap(); else await box.click();
    await page.keyboard.type(INSTRUCT, { delay: 12 });
    await sleep(400);
    // w, a, s, d, e, q, space, p, n, i, h and the digits are controls everywhere else on the page. Typing sent none of them.
    const leaked = sent.slice(mark).filter((m) => (m.type === "controls" && m.held.length) || m.type === "event");
    check(leaked.length === 0, `typing ${INSTRUCT.length} characters sent no control or event (${leaked.length} leaked${leaked.length ? `: ${JSON.stringify(leaked[0])}` : ""})`);
    check(!state.paused, "typing did not pause the simulation");
    check((await box.inputValue()) === INSTRUCT, "the box holds exactly what was typed");
    // Record every status each step shows, from inside the page: polling from here would miss FIND's quarter second.
    await page.evaluate(() => {
      window.__seen = [[], [], [], []];
      const list = document.getElementById("plan-steps");
      new MutationObserver(() => {
        list.querySelectorAll("li").forEach((li, i) => { if (window.__seen[i] && !window.__seen[i].includes(li.dataset.status)) window.__seen[i].push(li.dataset.status); });
      }).observe(list, { childList: true, subtree: true, attributes: true });
    });
    const t0 = Date.now();
    plan = planEnd = null;                              // only what the server says from here on is about this instruction
    if (MODE === "touch") await page.locator("#instruct-send").tap(); else await page.keyboard.press("Enter");
    // The plan appears, with its source, and its steps are listed.
    while (!plan && Date.now() - t0 < 30000) await sleep(20);
    await page.waitForFunction(() => document.querySelectorAll("#plan-steps li").length > 0, null, { timeout: 30000 });
    check(sent.filter((m) => m.type === "instruct").length === 1 && sent.at(-1).type !== undefined, "exactly one instruction was sent");
    check(plan && plan.steps.map((s) => s.action).join() === "FIND,PICK,PLACE,END", `a plan arrived: ${plan?.steps?.map((s) => s.action).join(" ")} -> ${plan?.zone} (${plan?.source})`);
    const labels = await page.locator("#plan-steps li .step-text").allTextContents();
    check(labels.length === 4 && /^Find the red block/.test(labels[0]) && /^Place it in the \w+ zone/.test(labels[2]), `the plan panel reads: ${labels.join(" | ")}`);
    check(await page.locator("#plan-tag").isHidden() === (plan?.source !== "fallback"), "the fallback label shows exactly when the planner's answer was not used");
    if (SHOT) await page.screenshot({ path: SHOT.replace(/(\.png)?$/, "_plan.png") });
    // Each step ticks through running -> done, in order, read from the page's own list.
    let shotMid = false;
    while (!planEnd && Date.now() - t0 < 120000) {
      if (SHOT && !shotMid && (await page.locator("#plan-steps li").nth(1).getAttribute("data-status")) === "running") {
        shotMid = true;
        await page.screenshot({ path: SHOT.replace(/(\.png)?$/, "_running.png") });
      }
      await sleep(40);
    }
    const seen = await page.evaluate(() => window.__seen);
    check(planEnd?.type === "plan_done" && planEnd.success === true, `the plan finished: ${JSON.stringify(planEnd)}`);
    await sleep(500);
    const final = await page.locator("#plan-steps li").evaluateAll((els) => els.map((e) => e.dataset.status));
    check(final.length === 4 && final.every((s) => s === "done"), `every step shows done: ${final.join(",")}`);
    check([0, 1, 2].every((i) => seen[i].includes("running") && seen[i].at(-1) === "done" && seen[i].indexOf("running") < seen[i].indexOf("done")),
          `FIND, PICK and PLACE were each shown running, then done: ${seen.map((s) => s.join(">")).join(" | ")}`);
    check(/Done in [\d.]+ s/.test(await page.locator("#plan-note").textContent()), `the note says: ${await page.locator("#plan-note").textContent()}`);
    // The block is inside the zone the plan named.
    const zone = scene.zones.find((z) => z.name === plan.zone);
    const cube = state.cube;
    const inside = Math.abs(cube[0] - zone.center[0]) <= zone.size[0] / 2 && Math.abs(cube[1] - zone.center[1]) <= zone.size[1] / 2;
    check(inside, `the block is inside ${plan.zone}: cube (${cube[0]}, ${cube[1]}) vs centre (${zone.center}) half-size ${zone.size[0] / 2}`);
    const end = messages.find((m) => m.type === "episode_end" && m.driver === "plan");
    check(end?.outcome === "SUCCESS", `the episode ended as a plan success: ${JSON.stringify(end)}`);
    // Phone: the box sits above the controls.
    if (MODE === "touch") {
      const [b, p] = await Promise.all([page.locator("#instruct").boundingBox(), page.locator(".pad-move").boundingBox()]);
      check(PORTRAIT ? b.y + b.height <= p.y + 1 : true, `the instruction box is above the controls (box bottom ${Math.round(b.y + b.height)}, pad top ${Math.round(p.y)})`);
    }
    if (SHOT) await page.screenshot({ path: SHOT.replace(/(\.png)?$/, "_done.png") });
    await sleep(2500);                                  // keep the result in a recording
    console.log(`${MODE} instruct: ${problems.length ? `${problems.length} problem(s)` : "ALL CHECKS PASSED"} in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
    return problems.length === 0;
  }

  // Input: the same control names, through keys or through the touch pad (one finger at a time).
  const pressed = new Set();
  let pointer = null;
  const stick = MODE === "touch" ? await page.locator("#stick").boundingBox() : null;
  const centre = (b) => [b.x + b.width / 2, b.y + b.height / 2];
  async function lift() { if (pointer) { await page.mouse.up(); pointer = null; } }
  async function hold(controls) {
    if (MODE === "keyboard") {
      for (const c of controls) if (!pressed.has(c)) { await page.keyboard.down(KEYS[c]); pressed.add(c); }
      for (const c of [...pressed]) if (!controls.includes(c)) { await page.keyboard.up(KEYS[c]); pressed.delete(c); }
      return;
    }
    const xy = controls.filter((c) => XY.includes(c));
    const z = controls.find((c) => c === "up" || c === "down");
    if (xy.length) {
      if (pointer?.kind !== "stick") {
        await lift();
        await page.mouse.move(...centre(stick));
        await page.mouse.down();
        pointer = { kind: "stick" };
      }
      let dx = (xy.includes("right") ? 1 : 0) - (xy.includes("left") ? 1 : 0);
      let dy = (xy.includes("back") ? 1 : 0) - (xy.includes("forward") ? 1 : 0);
      const n = Math.hypot(dx, dy); dx /= n; dy /= n;
      const [cx, cy] = centre(stick);
      await page.mouse.move(cx + dx * stick.width * 0.38, cy + dy * stick.height * 0.38, { steps: 2 });
    } else if (z) {
      if (pointer?.kind !== "button" || pointer.control !== z) {
        await lift();
        await page.mouse.move(...centre(await page.locator(`[data-control="${z}"]`).boundingBox()));
        await page.mouse.down();
        pointer = { kind: "button", control: z };
      }
    } else {
      await lift();
    }
  }
  async function gripper(want) {                        // "open" or "closed": toggle only if needed, like reading the HUD
    if (state.gripper === want) return;
    await hold([]);
    if (MODE === "touch") await page.locator("#grip").tap(); else await page.keyboard.press("Space");
    for (let i = 0; i < 40 && state.gripper !== want; i++) await sleep(25);
  }
  async function speed(level) {                         // 1 fine, 2 normal, 3 fast
    if (state.speed === level) return;
    if (MODE === "touch") {
      await lift();
      const before = state.speed;
      await page.locator("#speed-btn").tap();          // cycles 1 -> 2 -> 3 -> 1
      for (let i = 0; i < 20 && state.speed === before; i++) await sleep(25);
    } else if (asked.level !== level || Date.now() - asked.at > 600) {   // once, then give the state time to show it
      asked = { level, at: Date.now() };
      await page.keyboard.press(`Digit${level}`);
    }
  }
  async function stillAndLow() {                       // before letting go: hands off, and see the hand stop where it is
    await hold([]);                                     // (a busy browser can act on a released key for a while)
    let last = null;
    for (const t0 = Date.now(); Date.now() - t0 < 2000; await sleep(120)) {
      if (Date.now() - stateAt > STALE_MS) continue;
      const ee = state.ee;
      if (last && Math.hypot(ee[0] - last[0], ee[1] - last[1], ee[2] - last[2]) < 0.001) return state.release_ok && state.height < 0.012;
      last = ee;
    }
    return false;
  }
  async function newEpisode() {
    const episode = state.episode;
    if (MODE === "touch") await page.locator('[data-event="reset"]').tap(); else await page.keyboard.press("KeyN");
    while (!(state.episode > episode)) await sleep(20);   // states come with frames, every 2nd step: don't wait for a given step
  }
  const tookOver = state.driver === "ai";               // "Watch the AI" greets a new session: take the wheel first
  if (tookOver) {
    if (MODE === "touch") await page.locator(".ai-pad-btn").tap(); else await page.keyboard.press("KeyI");
    while (state.driver === "ai") await sleep(20);
    console.log("took the wheel from the AI");
  }
  if (OUT || LOG) {                                     // record from a fresh episode
    await sleep(2000);                                  // let the page's delay and fps meters settle
    await newEpisode();
    console.log(`recording: the episode starts ${((Date.now() - videoStart) / 1000).toFixed(1)} s in`);
    await sleep(800);
  } else if (tookOver) {
    await newEpisode();                                 // the AI may have moved the cube already
  }

  // The task, phase by phase, as a careful person would do it.
  ended = null;                                         // a result from before this episode is not ours either
  const t0 = Date.now();
  let phase = "approach", until = 0, attempts = 1, shot = false;
  while (Date.now() - t0 < 150000) {
    if (ended) {
      if (ended.outcome === "SUCCESS") break;
      console.log(`attempt ${attempts}: ${ended.outcome} (phase ${phase}); trying again`);
      ended = null; phase = "approach"; attempts += 1;
      await hold([]);
      await sleep(3500);                                // the next episode starts by itself
      continue;
    }
    // Like a person when the picture freezes: let go and wait for a fresh state instead of steering on an old one
    // (pressing on regardless floods the headless browser with key events, which then stops sending acks).
    if (Date.now() - stateAt > STALE_MS) {
      await hold([]);
      await sleep(40);
      continue;
    }
    const s = state, ee = s.ee, cube = s.cube, goal = s.goal, was = phase;
    let err = [0, 0, 0], thr = 0.005;
    if (phase === "approach") {                         // above the cube, hand open
      await gripper("open");
      err = [cube[0] - ee[0], cube[1] - ee[1], cube[2] + 0.07 - ee[2]];
      await speed(flat(err) > 0.08 ? 3 : flat(err) > 0.025 ? 2 : 1);
      if (flat(err) < 0.006 && Math.abs(err[2]) < 0.02) phase = "descend";
    } else if (phase === "descend") {
      err = [cube[0] - ee[0], cube[1] - ee[1], cube[2] - ee[2]];
      await speed(Math.abs(err[2]) > 0.035 ? 2 : 1);
      if (Math.abs(err[2]) < 0.006) { await hold([]); await sleep(350); await gripper("closed"); phase = "grasp"; until = Date.now() + 1500; }
    } else if (phase === "grasp") {
      if (s.held || Date.now() > until) phase = "lift";
    } else if (phase === "lift") {
      err = [0, 0, 0.13 - cube[2]];
      await speed(2);
      if (!s.held && ee[2] - cube[2] > 0.03) {          // missed the grasp: open up and try again
        await gripper("open"); phase = "approach";
      } else if (cube[2] > 0.10) phase = "carry";
    } else if ((phase === "carry" || phase === "lower") && !s.held && cube[2] < 0.03) {
      await gripper("open"); phase = "approach";        // dropped on the way: pick it up again
    } else if (phase === "carry") {                     // over the goal
      err = [goal[0] - cube[0], goal[1] - cube[1], 0.12 - cube[2]];
      if (SHOT && !shot && flat(err) < 0.03) { shot = true; await page.screenshot({ path: SHOT }); }
      await speed(flat(err) > 0.08 ? 3 : flat(err) > 0.025 ? 2 : 1);
      if (flat(err) < 0.006) phase = "lower";
    } else if (phase === "lower") {                     // down until the HUD says "let go"
      err = [goal[0] - cube[0], goal[1] - cube[1], goal[2] - cube[2]];
      thr = 0.004;
      await speed(cube[2] - goal[2] > 0.04 ? 2 : 1);
      if (flat(err) > 0.02) phase = "carry";            // drifted off the goal (a late picture): back up and line up again
      else if (flat(err) < 0.012 && s.release_ok && s.height < 0.012 && await stillAndLow()) {
        await gripper("open"); phase = "retreat"; until = Date.now() + 700;
      }
    } else if (phase === "retreat") {
      err = Date.now() < until ? [0, 0, 0.05] : [0, 0, 0];
      if (Date.now() > until + 2500) phase = "approach";  // no result: the cube rests off the goal, so pick it again
    }
    await hold(phase === was ? controlsFor(err, thr) : []);   // a new phase steers from the next state
    await sleep(MODE === "touch" ? 50 : 40);
  }
  await hold([]);
  const ok = ended?.outcome === "SUCCESS";
  console.log(`${MODE}: ${ok ? `SUCCESS in ${ended.seconds} s of episode time` : "no success"}, attempts ${attempts}`);
  await sleep(ok ? 2500 : 500);                         // keep the result banner in the recording
  await finish(ok, `browser_player_${MODE}`);
})().catch((e) => { console.error(e.message || e); process.exit(2); });

// A silent 3D viewer next to the page (Node's own WebSocket): while one is connected, the server puts
// every robot link's pose in each state, which the page's log then holds. It acknowledges states like
// the page does, and never controls anything: it connects after the page, so it only watches.
function watch3d(pageUrl) {
  const u = new URL(pageUrl);
  const token = new URLSearchParams(u.hash.slice(1)).get("token") ?? u.searchParams.get("token");
  const room = u.searchParams.get("room") ?? "main";
  const ws = new WebSocket(`${u.protocol === "https:" ? "wss" : "ws"}://${u.host}/ws?room=${encodeURIComponent(room)}`);
  let states = 0;
  ws.onopen = () => ws.send(JSON.stringify({ v: 1, type: "hello", token, client: "player-watcher/1.0", acks: true,
                                             view: "3d" }));
  ws.onmessage = (e) => {
    if (typeof e.data !== "string") return;
    const m = JSON.parse(e.data);
    if (m.type === "state" && ++states % 2 === 0) ws.send(JSON.stringify({ type: "ack", seq: m.seq, of: "state" }));
  };
  return ws;
}
