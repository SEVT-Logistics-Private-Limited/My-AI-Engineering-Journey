"""What the check in a real browser does itself, without a browser: ``scripts/browser_drive_check.cjs`` presses a button and waits."""

import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/browser_drive_check.cjs"
PRESS = """
const { Driver, Robot } = require(process.argv[1]), late = JSON.parse(process.argv[2]);
const hear = {}, socket = { on: (kind, f) => { hear[kind] = f; } }, page = { on: (_, f) => f(socket) }, robot = new Robot(page);
const still = { type: "manual", on: true, busy: "", moving: false, message: "" };
const tell = (m) => hear.framereceived({ payload: JSON.stringify({ ...still, ...m }) });
const press = async () => {
  if (late === null) return;                                       // the tap got lost
  setTimeout(() => tell({ busy: "driving to bedroom 2" }), late);
  setTimeout(() => tell({ message: "In bedroom 2" }), late + 300);
};
tell({});
new Driver("test", page, robot, { hold: async () => {}, press }).press("go", "BEDROOM_2").then((said) => console.log(JSON.stringify(said)));
"""


@pytest.mark.parametrize(("late", "said"), [(0, "In bedroom 2"), (900, "In bedroom 2"), (None, "")])
def test_it_waits_for_the_answer_to_a_button_and_misses_a_lost_one(tmp_path, late, said):
    """H65: the robot plans its way before it says "driving to bedroom 2". The check took the silence for the end of the drive."""
    (tmp_path / "playwright").mkdir()
    (tmp_path / "playwright/index.js").write_text("module.exports = { devices: {} };")          # no browser is started here
    out = subprocess.run(["node", "-e", PRESS, str(SCRIPT), json.dumps(late)], capture_output=True, text=True, timeout=30,
                         env=os.environ | {"NODE_PATH": str(tmp_path)})
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == said
