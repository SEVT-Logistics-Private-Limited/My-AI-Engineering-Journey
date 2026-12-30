// What the page says and shows, in a real browser: a laptop, a phone and a small phone, side by side.
//
//   uvicorn --factory house_fetch.web.server:serve --port 8000 &
//   node scripts/browser_answers_check.cjs [http://127.0.0.1:8000/] [folder for pictures]      about 5 minutes
//   DEVICES=laptop,phone picks some of the three
//
// A visitor empties one room after the other and in between does what testers do: the same room again, the same colour again, double
// clicks, a fourth block, Reset on the way. Every answer must be in sight: nothing in front of it, no scrolling. Where the blocks are
// is read from the poses the page receives. Exit code 1 on any failed check.
const { chromium } = require("playwright");

const [URL_ = "http://127.0.0.1:8000/", OUT = "."] = process.argv.slice(2);
const DEVICES = {
  laptop: { viewport: { width: 1280, height: 720 } },
  phone: { viewport: { width: 390, height: 664 }, isMobile: true, hasTouch: true },          // an iPhone 13 with the browser's bars
  "small phone": { viewport: { width: 360, height: 560 }, isMobile: true, hasTouch: true },
};
const ROOMS = { KITCHEN: "the kitchen", BEDROOM_1: "bedroom 1", BEDROOM_2: "bedroom 2" };
const FULL = "All 3 blocks are fetched. Press Reset for new blocks";
const failed = [], began = Date.now();
let total = 0;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class Visitor {
  constructor(name, page) {
    Object.assign(this, { name, page, got: {}, count: { command: 0, result: 0, world: 0, error: 0, manual: 0 } });
    page.on("pageerror", (e) => this.check("no error in the page", false, e.message));
    page.on("websocket", (ws) => ws.on("framereceived", (f) => {
      const m = JSON.parse(f.payload);
      this.got[m.type] = m;
      this.count[m.type] = (this.count[m.type] ?? 0) + 1;
    }));
  }
  check(what, ok, detail = "") {
    total += 1;
    if (!ok) failed.push(`${this.name}: ${what}  (${detail})`);
    console.log(`${ok ? "PASS" : "FAIL"} ${String(Math.round((Date.now() - began) / 1000)).padStart(4)} s  ${this.name}: ${what}${detail === "" ? "" : `  (${detail})`}`);
  }
  /** Does something, waits for the next message of this kind and until the page has drawn it. */
  async after(kind, act, ms = 20000) {
    const n = this.count[kind], end = Date.now() + ms;
    await act();
    while (this.count[kind] === n) {
      if (Date.now() > end) throw new Error(`no ${kind} within ${ms / 1000} s`);
      await sleep(20);
    }
    await this.drawn();
    return this.got[kind];
  }
  async drawn() {
    await sleep(100);                                              // what the robot says comes in two or three messages
    await this.page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  }
  colour(room) {
    const [x0, y0, x1, y1] = this.got.scene.rooms[room], i = this.got.state.blocks.findIndex(([x, y]) => x > x0 && x < x1 && y > y0 && y < y1);
    return i < 0 ? null : this.got.scene.blocks[i].name.toLowerCase().replace("_block", "");
  }
  chip(room) { return this.page.locator(`#examples [data-room="${room}"]`); }
  text(selector) { return this.page.locator(selector).innerText().then((t) => t.trim().replaceAll("\n", " | ")); }
  visible(selector) { return this.page.locator(selector).isVisible(); }
  /** Can a person see all of it now, with nothing in front? */
  inSight(selector) {
    return this.page.locator(selector).evaluate((e) => {
      const b = e.getBoundingClientRect(), at = [[0.03, 0.15], [0.5, 0.5], [0.97, 0.5], [0.03, 0.85]];
      return b.width > 0 && b.top >= 0 && b.bottom <= innerHeight && b.right <= innerWidth
        && at.every(([x, y]) => e.contains(document.elementFromPoint(b.x + x * b.width, b.y + y * b.height)));
    });
  }
  async says(when, words, reset) {
    const all = await this.text(".answer"), button = await this.visible("#again");
    this.check(when, words.every((w) => all.includes(w)), all);
    this.check(`${when}: in sight, ${reset ? "with" : "without"} Reset`, await this.inSight(".answer") && button === reset && (!reset || await this.inSight("#again")));
  }
  async silent(when) {
    const seen = [];
    for (const s of ["#result", "#why", "#again"]) if (await this.visible(s)) seen.push(await this.text(s));
    this.check(`${when}: no old answer`, !seen.length, seen.join(" | "));
  }
  async fetch(room) {
    const block = this.colour(room), n = this.count.result;
    await this.after("command", () => this.chip(room).click());
    await this.says(`on the way to ${ROOMS[room]}`, ["On it: bring the block from"], false);
    const out = await this.after("result", async () => { this.count.result = n; }, 200000);
    this.check(`the ${block} block from ${ROOMS[room]}`, out.kind === "success" && out.block === `${block.toUpperCase()}_BLOCK`, out.message);
    this.check("its button says fetched", (await this.text(`#examples [data-room="${room}"]`)).endsWith("fetched"));
    return block;
  }
  picture(what) { return this.page.screenshot({ path: `${OUT}/answers-${this.name.replace(" ", "-")}-${what}.png` }); }
}

async function visit(name, browser) {
  const page = await (await browser.newContext(DEVICES[name])).newPage(), v = new Visitor(name, page);
  /** Two buttons pressed as quickly as a double click: the second must do nothing. */
  const both = (a, b) => page.evaluate((s) => { for (const x of s) document.querySelector(x).click(); }, [a, b]);
  const type = async (text) => { await page.fill("#text", text); await page.press("#text", "Enter"); };
  await page.goto(`${URL_}?quality=low`);
  await page.waitForFunction(() => !document.getElementById("send").disabled, null, { timeout: 120000 });
  await v.drawn();
  await v.silent("at first");
  const [first, second, third] = Object.keys(ROOMS).sort(() => Math.random() - 0.5);

  const one = await v.fetch(first), base = v.got.state.base;
  await v.says("fetched", [`Done: ${one} block from ${ROOMS[first]}, slot 1`], false);
  await v.picture("1-fetched");
  const others = Object.keys(ROOMS).filter((r) => r !== first).map((r) => ROOMS[r]).join(" or ");
  let out = await v.after("result", () => v.chip(first).click());
  await v.says("the same room again", [`You already fetched the ${one} block from ${ROOMS[first]}`, `Choose ${others}, or press Reset for new blocks`], true);
  v.check("the robot stays where it is", out.seconds === 0 && Math.hypot(v.got.state.base[0] - base[0], v.got.state.base[1] - base[1]) < 0.01);
  await v.picture("2-same-room");
  await sleep(600);

  await v.after("result", () => type(`bring the ${one} block from ${ROOMS[second]}`));
  await v.says("the same colour again", ["That block is already on the drop table", ...[second, third].map((r) => `he ${v.colour(r)} block is in ${ROOMS[r]}`)], true);
  await v.picture("3-same-colour");
  await sleep(600);

  let n = v.count.world;
  await v.after("result", () => both(`#examples [data-room="${first}"]`, "#again"));
  await sleep(700);
  v.check("a double click that ends on Reset resets nothing", v.count.world === n);

  await v.fetch(second);
  const last = await v.fetch(third);
  await v.says("the table is full", [`Done: ${last} block from ${ROOMS[third]}, slot 3`, FULL], true);
  await v.picture("4-full");
  await v.after("error", () => v.chip(second).click());
  v.check("a fetched room's button still says why", (await v.text("#toast")) === FULL, await v.text("#toast"));
  await sleep(600);

  n = [v.count.command, v.count.error];
  await v.after("world", () => both("#again", `#examples [data-room="${first}"]`));
  await sleep(700);
  v.check("a double click on Reset starts no command", v.count.command === n[0] && v.count.error === n[1]);
  await v.silent("after Reset");
  v.check("no room is marked", (await page.locator("#examples [data-fetched]").count()) === 0 && Object.keys(ROOMS).every((r) => v.colour(r)));
  await v.picture("5-reset");

  await v.after("command", () => v.chip(first).click());
  await sleep(2500);
  await v.after("world", () => page.locator("#reset").click());
  await v.silent("Reset on the way");
  v.check("and it is ready again", !v.got.status.busy && await v.chip(first).isEnabled(), v.got.result.message);
  await sleep(600);

  await page.evaluate(() => scrollTo(0, 0));
  await v.after("result", () => type("make me a coffee"));
  await v.says("something it cannot do", [v.got.result.message.split(". ")[0]], false);
  await v.picture("6-refused");
  await page.waitForFunction(() => !document.getElementById("take").disabled, null, { timeout: 60000 });
  await v.after("manual", () => page.locator("#take").click());
  await v.silent("driving by hand");
  await page.close();
}

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const names = process.env.DEVICES?.split(",") ?? Object.keys(DEVICES);
  await Promise.all(names.map((name) => visit(name, browser).catch((e) => { failed.push(`${name}: ${e.message}`); console.log(`FAIL ${name}: ${e.stack}`); })));
  await browser.close();
  console.log(failed.length ? `FAILED\n${failed.join("\n")}` : `PASSED ${total} of ${total} checks`);
  process.exit(failed.length ? 1 : 0);
})();
