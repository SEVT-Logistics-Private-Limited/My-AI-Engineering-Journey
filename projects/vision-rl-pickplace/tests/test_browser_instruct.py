"""B5/B6: the instruction box in a real browser, driven by the scripted player (scripts/browser_player.js --instruct).

Skipped where Node, Playwright or Chromium are not installed (the Python CI job): the player needs
``npm install playwright`` and a Chromium. It starts the real server (real simulation process, the built-in rule
planner) on a free port and checks, in the page itself: typing sends no control, the plan appears and says whose it
is, each step ticks running -> done, and the block ends inside the zone the instruction named. It also plays a whole
pick-and-place with held keys (the player's own task, no instruction), which run alongside the rest of the suite is
the loaded machine on which the player used to steer on stale states (docs/engineering-challenges.md #15).
"""

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
PLAYER = PROJECT / "scripts" / "browser_player.js"


def _node_can_play() -> bool:
    node = shutil.which("node")
    if node is None:
        return False
    probe = subprocess.run([node, "-e", "const {chromium}=require('playwright'); chromium.executablePath()"],
                           capture_output=True, timeout=60)
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not _node_can_play(), reason="needs node with the playwright package and a Chromium")


@pytest.fixture(scope="module")
def server():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "PLANNER_URL": ""}
    proc = subprocess.Popen([sys.executable, str(PROJECT / "scripts" / "serve_remote.py"), "--task", "place",
                             "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}/"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            if urllib.request.urlopen(url + "healthz", timeout=2).status == 200:
                break
        except OSError:
            time.sleep(0.3)
    else:
        proc.kill()
        pytest.fail("the server did not start")
    yield url
    proc.terminate()
    proc.wait(10)


def play(url: str, mode: str, instruction: str, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(["node", str(PLAYER), url, mode, "--instruct", instruction, *extra],
                          capture_output=True, text=True, timeout=240, cwd=PROJECT)


def test_a_typed_instruction_runs_to_success_in_the_page_with_the_keyboard(server):
    out = play(server, "keyboard", "place the block in the green zone")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "ALL CHECKS PASSED" in out.stdout and "FAIL" not in out.stdout
    assert "sent no control or event" in out.stdout and "inside GREEN_ZONE" in out.stdout


def test_a_typed_instruction_runs_to_success_on_a_phone_with_the_box_above_the_controls(server):
    time.sleep(7)                       # the previous page's seat is held for 5 s after it closes
    out = play(server, "touch", "put the cube on the blue pad", "--portrait")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "ALL CHECKS PASSED" in out.stdout and "above the controls" in out.stdout and "inside BLUE_ZONE" in out.stdout


def test_the_player_finishes_pick_and_place_with_held_keys(server):
    time.sleep(7)                       # the previous page's seat is held for 5 s after it closes
    out = subprocess.run(["node", str(PLAYER), server, "keyboard"], capture_output=True, text=True, timeout=240,
                         cwd=PROJECT)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "keyboard: SUCCESS" in out.stdout
