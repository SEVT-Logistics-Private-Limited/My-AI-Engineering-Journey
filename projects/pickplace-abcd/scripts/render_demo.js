// Re-render a recorded web-demo session (scripts/record_demo.py) frame by frame through the real ABCD page, for
// the README's GIF. The page runs on a virtual clock with a stand-in WebSocket that replays the log, so every frame
// may take as long as it needs: a machine without a GPU still makes a smooth, sharp GIF of what really happened.
// The same approach as the live project's render_replay.js, written for this page.
//
//   node scripts/render_demo.js http://127.0.0.1:8000/ demo.json frames/ --speed 2 --fps 14
//   ffmpeg -framerate 14 -i frames/%05d.png -vf "scale=960:-1:flags=lanczos,split[a][b];
//     [a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5" abcd-demo.gif
//
// --speed 2 shows the session at twice real time (the GIF's caption says so); --fps is the output frame rate.
// Each instruction is typed into the box letter by letter over --type seconds before it was sent (a replay has
// no keyboard); --lead seconds of the opening scene come first. The server only serves the page and the robot
// model: nothing connects to its simulation.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [URL_, LOG, OUT] = process.argv.slice(2);
const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? Number(process.argv[i + 1]) : fallback;
};
const SPEED = arg("--speed", 2);
const FPS = arg("--fps", 14);
const TYPE_MS = 1000 * arg("--type", 2.4);
const LEAD_MS = 1000 * arg("--lead", 1.0);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Runs in the page before its own scripts: a clock, animation frames and timers that only move when told to,
// and a WebSocket that replays messages instead of connecting.
const STAGE = () => {
  let now = 0;
  const realSetTimeout = window.setTimeout.bind(window);
  const timers = new Map();
  const frames = new Map();
  let nextId = 1e6;
  performance.now = () => now;
  window.requestAnimationFrame = (cb) => { frames.set(++nextId, cb); return nextId; };
  window.cancelAnimationFrame = (id) => frames.delete(id);
  window.setTimeout = (fn, ms = 0, ...a) => {
    if (!(ms > 0)) return realSetTimeout(fn, 0, ...a);     // zero-delay work (loaders, promises) runs as usual
    timers.set(++nextId, { at: now + ms, fn, a });
    return nextId;
  };
  window.setInterval = (fn, ms, ...a) => { timers.set(++nextId, { at: now + ms, fn, a, every: ms }); return nextId; };
  window.clearTimeout = window.clearInterval = (id) => timers.delete(id);
  class ReplaySocket {
    constructor() { this.readyState = 1; window.__socket = this; realSetTimeout(() => this.onopen?.(), 0); }
    send() {}
    close() { this.readyState = 3; }
  }
  window.WebSocket = ReplaySocket;
  window.__replay = {
    deliver(msg, t) { now = Math.max(now, t); window.__socket?.onmessage?.({ data: JSON.stringify(msg) }); },
    advance(t) {
      now = Math.max(now, t);
      for (const [id, tm] of [...timers]) {
        if (tm.at > now) continue;
        if (tm.every) tm.at += tm.every; else timers.delete(id);
        tm.fn(...tm.a);
      }
      const due = [...frames.values()];
      frames.clear();
      for (const cb of due) cb(now);
    },
    type(text) {
      const box = document.getElementById("text");
      if (box.value === text) return;
      box.value = text;
      if (text && document.activeElement !== box) box.focus({ preventScroll: true });
      if (!text) box.blur();
    },
  };
};

(async () => {
  if (!URL_ || !LOG || !OUT || !(SPEED > 0) || !(FPS > 0)) {
    console.error("usage: node render_demo.js <url> <demo.json> <out_dir> [--speed 2] [--fps 14] [--type 2.4] [--lead 1]");
    process.exit(2);
  }
  const { log: items, results } = JSON.parse(fs.readFileSync(LOG, "utf8"));
  const typed = items.filter((i) => i.out?.type === "instruct");
  if (!typed.length) throw new Error("the log has no instruction: record one with scripts/record_demo.py");
  const t0 = typed[0].t - TYPE_MS - LEAD_MS, t1 = items.at(-1).t;
  const virtual = (t) => t + 1000;                        // virtual ms: positive, the log's own spacing

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1.5 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.error("page error:", e.message));
  await page.addInitScript(STAGE);
  const u = new URL(URL_);
  u.searchParams.set("quality", "high");                  // a fixed quality: no stepping down mid-replay
  await page.goto(u.toString());

  let next = 0;
  const deliverUpTo = async (t) => {
    const batch = [];
    while (next < items.length && items[next].t <= t) {
      const it = items[next++];
      if (it.in) batch.push([it.in, virtual(it.t)]);
    }
    // The box fills in letter by letter before each instruction is sent, and empties as it is sent.
    const typing = typed.find((i) => t >= i.t - TYPE_MS && t < i.t);
    const text = typing
      ? typing.out.text.slice(0, Math.ceil(Math.min(1, (t - (typing.t - TYPE_MS)) / (TYPE_MS - 300)) * typing.out.text.length))
      : "";
    await page.evaluate(([b, v, s]) => {
      for (const [m, at] of b) __replay.deliver(m, at);
      __replay.type(s);
      __replay.advance(v);
    }, [batch, virtual(t), text]);
  };

  // The scene and the first pose, then wait (in real time) for the robot model to load and draw.
  const firstPose = items.find((i) => i.in?.type === "state" && i.in.links);
  await deliverUpTo(firstPose.t);
  const loadBy = Date.now() + 180000;
  while (!(await page.evaluate(() => document.getElementById("loading").hidden))) {
    if (Date.now() > loadBy) throw new Error("the 3D view did not load");
    await page.evaluate((v) => __replay.advance(v), virtual(firstPose.t));
    await sleep(200);
  }
  for (let t = firstPose.t; t < t0; t += 100) await deliverUpTo(t);   // history: the view and panel catch up

  fs.mkdirSync(OUT, { recursive: true });
  const step = (1000 * SPEED) / FPS;
  let k = 0;
  for (let t = t0; t <= t1; t += step, k += 1) {
    await deliverUpTo(t);
    await page.screenshot({ path: path.join(OUT, `${String(k).padStart(5, "0")}.png`) });
  }
  const shown = (results || []).map((r) => `${r.text}: ${r.refused ? "refused" : r.outcome}`);
  console.log(`${k} frames (${((t1 - t0) / 1000).toFixed(1)} s of session at ${SPEED}x, ${FPS} fps) in ${OUT}`);
  console.log(shown.join("\n"));
  await browser.close();
})().catch((e) => { console.error(e.message || e); process.exit(2); });
