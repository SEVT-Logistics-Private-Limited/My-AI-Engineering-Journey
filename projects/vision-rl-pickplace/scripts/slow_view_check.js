// Held keys on a device without a GPU: the page in headless Chromium (software WebGL, frames of 300 ms or more at
// the sharpest picture), the robot model held back as over the internet. As soon as the page offers the view, W is
// held for 2.5 s; every held-key message is timed inside the page. The arm stops 300 ms after the last one.
//
//   python scripts/serve_remote.py --task place                    # in another terminal
//   node scripts/slow_view_check.js http://127.0.0.1:8000/ 2500     # the model held back 2.5 s (0, 2500, 6000 ...)
//   node scripts/slow_view_check.js https://<app>/ 0               # the live link
//
// Passes when: the first held-key message leaves within 150 ms of the key going down, no gap between held-key
// messages exceeds 250 ms, and by the end frames are within the 60 ms budget or the picture is already at its
// lowest (0.5x: the most the page can do; a slower machine is then simply too slow). Exit code 1 otherwise.
const { chromium } = require("playwright");

const URL = process.argv[2] || "http://127.0.0.1:8000/";
const MODEL_DELAY_MS = Number(process.argv[3] || 0);
const HOLD_MS = 2500;
const FIRST_MAX_MS = 150;
const GAP_MAX_MS = 250;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 820 } });
  await page.addInitScript(() => {
    window.__sent = [];
    window.__frames = [];
    const send = WebSocket.prototype.send;
    WebSocket.prototype.send = function (d) {
      if (typeof d === "string" && d.includes('"controls"')) window.__sent.push([performance.now(), d.includes('"held":[]')]);
      return send.call(this, d);
    };
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => raf((t) => { window.__frames.push(t); cb(t); });
  });
  await page.route("**/panda.glb", async (r) => {
    await new Promise((res) => setTimeout(res, MODEL_DELAY_MS));
    await r.continue();
  });
  await page.goto(URL);
  await page.waitForSelector("#view3d canvas", { state: "attached", timeout: 120000 });
  const canvasAt = await page.evaluate(() => performance.now());
  await page.waitForFunction(() => document.getElementById("overlay")?.hidden, null, { timeout: 120000 });
  const offeredAt = await page.evaluate(() => performance.now());
  const downAt = await page.evaluate(() => performance.now());
  await page.keyboard.down("KeyW");
  await page.waitForTimeout(HOLD_MS);
  await page.keyboard.up("KeyW");
  await page.waitForTimeout(400);
  const { sent, frames, size, ratio } = await page.evaluate(() => {
    const c = document.querySelector("#view3d canvas");
    return { sent: window.__sent, frames: window.__frames, size: c ? `${c.width}x${c.height}` : "none",
             ratio: c && c.clientWidth ? c.width / c.clientWidth : null };
  });
  await browser.close();

  const held = sent.filter(([t, empty]) => !empty && t >= downAt).map(([t]) => t);
  const gaps = held.slice(1).map((t, i) => t - held[i]);
  const first = held.length ? held[0] - downAt : Infinity;
  const maxGap = Math.max(0, ...gaps);
  const lastFrames = frames.filter((t) => t > downAt + HOLD_MS - 1000);
  const frameGaps = lastFrames.slice(1).map((t, i) => t - lastFrames[i]);
  const frameMs = frameGaps.length ? frameGaps.reduce((a, b) => a + b, 0) / frameGaps.length : Infinity;
  const checks = [
    [`first held-key message ${Math.round(first)} ms after W (max ${FIRST_MAX_MS})`, first <= FIRST_MAX_MS],
    [`longest gap ${Math.round(maxGap)} ms over ${held.length} messages (max ${GAP_MAX_MS})`, held.length > 1 && maxGap <= GAP_MAX_MS],
    [`frames ${Math.round(frameMs)} ms apart in the last second at ${ratio?.toFixed(2)}x (max 60, or the lowest 0.5x)`,
     frameMs <= 60 || (ratio != null && ratio <= 0.51)],
  ];
  console.log(`model held back ${MODEL_DELAY_MS} ms; view offered ${Math.round(offeredAt - canvasAt)} ms after the canvas; picture ${size}`);
  for (const [text, ok] of checks) console.log(`${ok ? "PASS" : "FAIL"}  ${text}`);
  const passed = checks.filter(([, ok]) => ok).length;
  console.log(`${passed}/${checks.length} checks passed`);
  process.exit(passed === checks.length ? 0 : 1);
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
