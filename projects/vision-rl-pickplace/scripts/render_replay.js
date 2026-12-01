// Re-render a recorded episode (browser_player.js --log) frame by frame in the 3D view, at full
// quality. The real page runs on a virtual clock, with a stand-in WebSocket that replays the log,
// so every frame may take as long as it needs: a machine without a GPU still makes smooth, sharp
// GIFs and videos of what really happened.
//
//   node scripts/browser_player.js "http://127.0.0.1:8000/?view=video" keyboard --log ep.json
//   node scripts/render_replay.js http://127.0.0.1:8000/ ep.json frames/ --device laptop --fps 24
//   ffmpeg -framerate 24 -i frames/%05d.png -vf "scale=640:-1:flags=lanczos,split[a][b];
//     [a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5" remote_laptop.gif
//
// An instruction's episode (browser_player.js --instruct "..." --log ep.json): add --from-instruction to start
// where the instruction is typed (the box filled in, then the plan and its steps), and --page to frame the whole
// page, plan panel included, instead of only the 3D view.
// --device laptop: a 1280x800 window at 2x; frames show the 3D view and its HUD (#video-box).
// --device phone: an iPhone 13 held upright; frames show the whole page, the touch pad moving with the
// recorded controls. The connection meters are hidden: a replay has no connection to measure.
// The server only serves the page and the robot model; nothing connects to its simulation.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const [URL_, LOG, OUT] = process.argv.slice(2);
const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const DEVICE = arg("--device", "laptop");
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const FPS = Number(arg("--fps", 24));
const LEAD_MS = 1000 * Number(arg("--lead", 0.4));   // before the episode's first move
const TAIL_MS = 1000 * Number(arg("--tail", 2.5));   // after it ends, for the result banner
const FROM_INSTRUCTION = process.argv.includes("--from-instruction");
const WHOLE_PAGE = process.argv.includes("--page");

// Runs in the page before its own scripts: a clock, animation frames and timers that only move when
// told to, and a WebSocket that replays messages instead of connecting.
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
    static CONNECTING = 0; static OPEN = 1; static CLOSING = 2; static CLOSED = 3;
    constructor() { this.readyState = 1; window.__socket = this; realSetTimeout(() => this.onopen?.(), 0); }
    send() {}
    close() { this.readyState = 3; }
  }
  window.WebSocket = ReplaySocket;
  window.__replay = {
    deliver(msg, t) { now = Math.max(now, t); window.__socket?.onmessage?.({ data: JSON.stringify(msg) }); },
    advance(t) {
      now = t;
      for (const [id, tm] of [...timers]) {
        if (tm.at > now) continue;
        if (tm.every) tm.at += tm.every; else timers.delete(id);
        tm.fn(...tm.a);
      }
      const due = [...frames.values()];
      frames.clear();
      for (const cb of due) cb(now);
    },
    pads(held) {                                          // the touch pad, as the recorded controls held it
      const dx = (held.includes("right") ? 1 : 0) - (held.includes("left") ? 1 : 0);
      const dy = (held.includes("back") ? 1 : 0) - (held.includes("forward") ? 1 : 0);
      const n = Math.hypot(dx, dy) || 1, r = 0.76 * 69;   // the player holds the stick at 0.76 of its radius
      const knob = document.getElementById("knob");
      if (knob) knob.style.transform = `translate(${((dx / n) * r).toFixed(1)}%, ${((dy / n) * r).toFixed(1)}%)`;
      const stick = document.getElementById("stick");
      if (stick) stick.dataset.active = String(Boolean(dx || dy));
      for (const btn of document.querySelectorAll("[data-control]")) {
        btn.dataset.active = String(held.includes(btn.dataset.control));
      }
    },
  };
};

(async () => {
  if (!URL_ || !LOG || !OUT || !["laptop", "phone"].includes(DEVICE)) {
    console.error("usage: node render_replay.js <url> <log.json> <out_dir> [--device laptop|phone] [--fps 24]");
    process.exit(2);
  }
  const recording = JSON.parse(fs.readFileSync(LOG, "utf8"));
  const items = recording.log;
  const tools = recording.watchers ?? 0;                   // the recorder's own silent viewer: not a person
  const shown = (msg) => (msg.type === "role" && typeof msg.viewers === "number"
    ? { ...msg, viewers: Math.max(0, msg.viewers - tools) } : msg);
  const end = items.find((i) => i.in?.type === "episode_end");
  if (!end) throw new Error("the log has no episode end");
  const first = items.find((i) => i.in?.type === "state" && i.in.episode === end.in.episode && i.in.links);
  if (!first) throw new Error("no states with poses in that episode: record it with browser_player.js --log");
  const scene = items.find((i) => i.in?.type === "scene")?.in;
  const role = shown(items.find((i) => i.in?.type === "role" && i.in.role === "controller")?.in);
  const typed = items.find((i) => i.out?.type === "instruct");
  if (FROM_INSTRUCTION && !typed) throw new Error("the log has no instruction: record it with browser_player.js --instruct");
  const t0 = (FROM_INSTRUCTION ? typed.t : first.t) - LEAD_MS, t1 = end.t + TAIL_MS;
  const virtual = (t) => t - t0 + 2000;                    // virtual ms: positive, with 2 s of history first

  const browser = await chromium.launch();
  const ctx = await browser.newContext(DEVICE === "phone" ? { ...devices["iPhone 13"] }
    : { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.error("page error:", e.message));
  await page.addInitScript(STAGE);
  const u = new URL(URL_);
  u.searchParams.set("quality", "high");                  // a fixed quality: no stepping down mid-replay
  u.searchParams.delete("view");
  await page.goto(u.toString());
  // Not an inline <style>: the page's CSP (style-src 'self') rightly refuses one. Element styles are fine.
  await page.evaluate(() => document.querySelectorAll(".metrics").forEach((el) => { el.style.visibility = "hidden"; }));
  await page.evaluate(([s, r]) => { __replay.deliver(s, 0); __replay.deliver(r, 0); }, [scene, role]);
  // Polled from here: Playwright's own waits and element screenshots run on the page's animation
  // frames and timers, which the replay holds still.
  const loadBy = Date.now() + 180000;
  while (!(await page.evaluate(() => !document.getElementById("view3d").hidden))) {
    if (Date.now() > loadBy) throw new Error("the 3D view did not load");
    await sleep(200);
  }

  // History first (the HUD and the pose buffer catch up), then one picture per frame.
  let next = items.findIndex((i) => i.t >= t0 - 2000);
  let held = [];
  let text = "";
  const deliverUpTo = async (t) => {
    const batch = [];
    while (next < items.length && items[next].t <= t) {
      const it = items[next++];
      if (it.in && it.in.type !== "scene") batch.push([shown(it.in), virtual(it.t)]);
      if (it.out?.type === "controls") held = it.out.held;
    }
    // The box shows what was typed from the moment of sending (a replay has no keyboard).
    if (typed && t >= typed.t - LEAD_MS) text = typed.out.text;
    await page.evaluate(([b, h, v, s]) => {
      for (const [msg, t] of b) __replay.deliver(msg, t);
      __replay.pads(h);
      const box = document.getElementById("instruct-text");
      if (box && s && box.value !== s) box.value = s;
      __replay.advance(v);
    }, [batch, held, virtual(t), text]);
  };
  for (let t = t0 - 2000; t < t0; t += 1000 / FPS) await deliverUpTo(t);
  fs.mkdirSync(OUT, { recursive: true });
  const clip = DEVICE === "phone" || WHOLE_PAGE ? undefined : await page.evaluate(() => {
    const r = document.getElementById("video-box").getBoundingClientRect();
    return { x: r.x, y: r.y, width: r.width, height: r.height };
  });
  let k = 0;
  for (let t = t0; t <= t1; t += 1000 / FPS, k += 1) {
    await deliverUpTo(t);
    await page.screenshot({ path: path.join(OUT, `${String(k).padStart(5, "0")}.png`), clip });
  }
  console.log(`${k} frames (${((t1 - t0) / 1000).toFixed(1)} s at ${FPS} fps) in ${OUT}; episode ${end.in.episode}: ` +
              `${end.in.outcome} in ${end.in.seconds} s`);
  await browser.close();
})().catch((e) => { console.error(e.message || e); process.exit(2); });
