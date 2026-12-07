"""The plan panel (web/plan.js) in a real browser: what stays on screen after a refusal.

Loads the page's instruction box and plan.js on their own (no server, no simulation) and plays the server's
messages to it. Skipped where Node, Playwright or Chromium are not installed (the Python CI job).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]

SCRIPT = r"""
const fs = require("fs"), path = require("path");
const { chromium } = require("playwright");
const WEB = process.argv[1];
const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const box = html.slice(html.indexOf('<section class="instruct"'), html.indexOf("</section>", html.indexOf('<section class="instruct"')) + 10);
const PAGE = `<!doctype html><div id="app">${box}</div><script type="module">
  import { Instructions } from "./plan.js";
  window.sent = [];
  const ins = new Instructions({ send: (m) => window.sent.push(m), canControl: () => true });
  ins.onScene({ zones: [{ name: "GREEN_ZONE", rgba: [0, 1, 0, 1] }, { name: "PURPLE_ZONE", rgba: [0.6, 0.2, 1, 1] }] });
  ins.setRole("controller");
  window.ins = ins;
</script>`;
const STEPS = [{ action: "FIND", object: "RED_BLOCK" }, { action: "PICK", object: "RED_BLOCK" },
               { action: "PLACE", location: "PURPLE_ZONE" }, { action: "END" }];
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.route("http://plan.test/**", (route) => {
    const name = new URL(route.request().url()).pathname.slice(1);
    if (name === "") return route.fulfill({ contentType: "text/html", body: PAGE });
    return route.fulfill({ contentType: "text/javascript", body: fs.readFileSync(path.join(WEB, name)) });
  });
  await page.goto("http://plan.test/");
  await page.waitForFunction(() => window.ins);
  const shown = () => page.evaluate(() => ({
    planHidden: document.getElementById("plan").hidden,
    steps: [...document.querySelectorAll("#plan-steps li")].map((li) => li.dataset.status),
    note: document.getElementById("plan-note").textContent,
  }));
  const out = {};
  await page.evaluate((steps) => { ins.onPlan({ steps, source: "planner" }); ins.onDone({ success: true, seconds: 1.3 }); }, STEPS);
  out.done = await shown();
  await page.evaluate(() => { ins.submit("make me tea"); ins.onError({ message: "I can only move the block into a coloured zone." }); });
  out.refused = await shown();
  out.sent = await page.evaluate(() => window.sent);
  await page.evaluate((steps) => {
    ins.onPlan({ steps, source: "planner" }); ins.onStep({ index: 0, status: "done" }); ins.onStep({ index: 1, status: "running" });
    ins.onError({ message: "The controls changed hands, so I dropped the instruction." });
  }, STEPS);
  out.cutShort = await shown();
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
"""


def _node_can_play() -> bool:
    node = shutil.which("node")
    if node is None:
        return False
    probe = subprocess.run([node, "-e", "const {chromium}=require('playwright'); chromium.executablePath()"],
                           capture_output=True, timeout=60, cwd=PROJECT)
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not _node_can_play(), reason="needs node with the playwright package and a Chromium")


@pytest.fixture(scope="module")
def shown() -> dict:
    run = subprocess.run(["node", "-e", SCRIPT, str(PROJECT / "web")], capture_output=True, text=True,
                         timeout=120, cwd=PROJECT)
    assert run.returncode == 0, run.stdout + run.stderr
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_a_finished_plan_stays_on_screen(shown):
    assert shown["done"] == {"planHidden": False, "steps": ["done"] * 4, "note": "Done in 1.3 s ✓"}


def test_a_refused_instruction_does_not_show_the_previous_plan(shown):
    assert shown["sent"] == [{"type": "instruct", "text": "make me tea"}]
    assert shown["refused"] == {"planHidden": True, "steps": [],
                                "note": "I can only move the block into a coloured zone."}


def test_a_plan_cut_short_shows_where_it_stopped(shown):
    assert shown["cutShort"]["planHidden"] is False
    assert shown["cutShort"]["steps"] == ["done", "stopped", "stopped", "stopped"]
    assert shown["cutShort"]["note"] == "The controls changed hands, so I dropped the instruction."
