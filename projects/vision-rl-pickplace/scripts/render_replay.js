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
// as the instruction is typed (letter by letter over the --lead time, then the plan and its steps), and --page
// to frame the whole page, plan panel included, instead of only the 3D view.
// --episode <k> renders the k-th episode the log saw end (default 1), --through <m> carries on to the end of
// the m-th: the AI's episodes (browser_player.js ai --log ai.json), its camera inset included, are
// --episode 2 --through 3 (the first may have begun before the recording did).
// The lead (--lead) opens on the replay's first scene: on the episode's opening pose when the log has nothing of
// that episode before it, never on a loading screen or the last episode's end.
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
const EPISODE = Number(arg("--episode", 1));
const THROUGH = Number(arg("--through", EPISODE));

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
    deliverBinary(base64, t) {                            // the AI's camera: what the inset shows
      now = Math.max(now, t);
      window.__socket?.onmessage?.({ data: Uint8Array.from(atob(base64), (c) => c.charCodeAt(0)).buffer });
    },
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
  if (!URL_ || !LOG || !OUT || !["laptop", "phone"].includes(DEVICE)
      || !Number.isInteger(EPISODE) || EPISODE < 1 || !Number.isInteger(THROUGH)) {
    console.error("usage: node render_replay.js <url> <log.json> <out_dir> [--device laptop|phone] [--fps 24] " +
                  "[--lead 0.4] [--tail 2.5] [--episode 1] [--through 1] [--from-instruction] [--page]");
    process.exit(2);
  }
  const recording = JSON.parse(fs.readFileSync(LOG, "utf8"));
  const items = recording.log;
  const tools = recording.watchers ?? 0;                   // the recorder's own silent viewer: not a person
  const shown = (msg) => (msg.type === "role" && typeof msg.viewers === "number"
    ? { ...msg, viewers: Math.max(0, msg.viewers - tools) } : msg);
  const typed = items.find((i) => i.out?.type === "instruct");
  if (FROM_INSTRUCTION && !typed) throw new Error("the log has no instruction: record it with browser_player.js --instruct");
  // The episodes the log saw end; for an instruction, those after it was sent (the AI may have ended one before).
  const ends = items.filter((i) => i.in?.type === "episode_end" && (!FROM_INSTRUCTION || i.t > typed.t));
  const start = ends[EPISODE - 1], end = ends[THROUGH - 1];
  if (!start || !end || THROUGH < EPISODE) {
    throw new Error(`the log saw ${ends.length} episode(s) end: no episode ${EPISODE}${THROUGH > EPISODE ? ` through ${THROUGH}` : ""}`);
  }
  const first = items.find((i) => i.in?.type === "state" && i.in.episode === start.in.episode && i.in.links);
  if (!first) throw new Error("no states with poses in that episode: record it with browser_player.js --log");
  const scene = items.find((i) => i.in?.type === "scene")?.in;
  const role = shown(items.find((i) => i.in?.type === "role" && i.in.role === "controller")?.in);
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

  // The lead opens on the scene the replay starts from, never on a loading screen (the recording began with it)
  // or on the last episode's end (a reset is coming): without poses of that episode in the history, the states
  // before its first one are left out and that one is held from the first frame, its tick moved back by the lead so the
  // view's clock still matches the states that follow; under the AI, with its camera's first picture.
  const isPose = (i) => i.in?.type === "state" && i.in.links && i.in.tick != null;
  const opening = FROM_INSTRUCTION ? items.find((i) => i.t >= t0 && isPose(i)) : first;
  const hold = opening && !items.some((i) => i.t >= t0 - 2000 && i.t < t0 && isPose(i) && i.in.episode === opening.in.episode);
  let primed = [];
  if (hold) {
    const later = items.filter((i) => isPose(i) && i.in.episode === opening.in.episode).at(-1);
    const msPerTick = later.in.tick > opening.in.tick ? (later.t - opening.t) / (later.in.tick - opening.in.tick) : 1000 / 24;
    primed.push(["json", shown({ ...opening.in, tick: opening.in.tick - Math.round((opening.t - t0) / msPerTick) }), virtual(t0)]);
    const picture = items.find((i) => i.bin && i.t >= t0);
    if (opening.in.driver === "ai" && picture) primed.push(["bin", picture.bin, virtual(t0)]);
  }

  // History first (the HUD and the pose buffer catch up), then one picture per frame.
  let next = items.findIndex((i) => i.t >= t0 - 2000);
  let held = [];
  let text = "";
  const deliverUpTo = async (t) => {
    const batch = t >= t0 ? primed.splice(0) : [];
    while (next < items.length && items[next].t <= t) {
      const it = items[next++];
      if (hold && it.t < opening.t && ["state", "episode_end"].includes(it.in?.type)) continue;
      if (it.in && it.in.type !== "scene") batch.push(["json", shown(it.in), virtual(it.t)]);
      if (it.bin) batch.push(["bin", it.bin, virtual(it.t)]);
      if (it.out?.type === "controls") held = it.out.held;
    }
    // The box fills in letter by letter over the lead, finished just before it is sent (a replay has no keyboard).
    if (typed && t >= typed.t - LEAD_MS) {
      const done = Math.min(1, (t - (typed.t - LEAD_MS)) / Math.max(1, LEAD_MS - 250));
      text = typed.out.text.slice(0, Math.ceil(done * typed.out.text.length));
    }
    await page.evaluate(([b, h, v, s]) => {
      for (const [kind, m, at] of b) kind === "bin" ? __replay.deliverBinary(m, at) : __replay.deliver(m, at);
      __replay.pads(h);
      const box = document.getElementById("instruct-text");
      if (box && s && box.value !== s) {
        box.value = s;
        if (document.activeElement !== box) box.focus({ preventScroll: true });
      }
      __replay.advance(v);
    }, [batch, held, virtual(t), text]);
    if (batch.some(([kind]) => kind === "bin")) await sleep(30);   // the inset decodes its picture off the clock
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
  const outcomes = ends.slice(EPISODE - 1, THROUGH).map((e) => `episode ${e.in.episode}: ${e.in.outcome} in ${e.in.seconds} s`);
  console.log(`${k} frames (${((t1 - t0) / 1000).toFixed(1)} s at ${FPS} fps) in ${OUT}; ${outcomes.join(", ")}`);
  await browser.close();
})().catch((e) => { console.error(e.message || e); process.exit(2); });
