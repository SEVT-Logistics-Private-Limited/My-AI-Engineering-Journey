"""R0: the farm robot stands on House Fetch's code, in the same versions, and the guard notices a change there."""

import math
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from house_fetch import limits
from house_fetch.arm import TUCK
from house_fetch.base import go_to
from house_fetch.gates import ARRIVE_M, ARRIVE_RAD, Referee, gap
from house_fetch.kit import Kit
from house_fetch.robot import run

PROJECT = Path(__file__).resolve().parents[1]
HOUSE = PROJECT.parent / "house-fetch"


def test_house_fetchs_robot_drives_one_metre():
    kit = Kit()
    kit.world.reset(10000, arm=TUCK)
    kit.robot.reset()
    referee = Referee(kit.robot)                    # watches speed, acceleration and the folded arm on every control step
    referee.start()
    x, y, heading = kit.world.base_pose()
    goal = (x, y + 1.0, heading)
    run(kit.robot, go_to(kit.robot, kit.map, goal[:2], heading))
    referee.check()
    off, turned = gap(kit.world.base_pose(), goal)  # the simulator's truth, not what the robot believes
    assert off < ARRIVE_M and turned < ARRIVE_RAD
    assert math.dist(kit.world.base_pose()[:2], (x, y)) == pytest.approx(1.0, abs=ARRIVE_M)
    assert limits.BASE_HALF_M == 0.24               # the plan's lanes are calculated for a base of 48 cm


def pins(file: Path) -> dict[str, str]:
    return dict(line.split("==") for line in file.read_text().splitlines() if "==" in line and not line.startswith("#"))


def test_the_versions_are_those_of_house_fetch():
    ours, theirs = pins(PROJECT / "requirements.txt"), pins(HOUSE / "requirements.txt")
    assert ours and ours == {name: theirs.get(name) for name in ours}


@pytest.mark.parametrize(("files", "code"), [
    (["projects/farm-robot/a.py"], 0),
    (["projects/house-fetch/a.py"], 0),             # House Fetch's own pull request
    (["projects/farm-robot/a.py", "projects/house-fetch/a.py"], 1),
    (["projects/farm-robot/a.py", "projects/pickplace-abcd/a.py"], 1),
    (["projects/farm-robot/a.py", "projects/vision-rl-pickplace/a.py"], 1),
])
@pytest.mark.parametrize("committed", [True, False])
def test_the_guard(tmp_path, files, code, committed):
    who = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    env = {**os.environ, **who, "GIT_CONFIG_GLOBAL": os.devnull, "BASE_REF": "main"}

    def git(*words):
        subprocess.run(["git", *words], cwd=tmp_path, env=env, check=True, capture_output=True)

    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "start")
    git("checkout", "-b", "work")
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x = 1\n")
    if committed:
        git("add", ".")
        git("commit", "-m", "work")
    guard = [shutil.which("bash"), PROJECT / "scripts" / "check_live_untouched.sh"]
    done = subprocess.run(guard, cwd=tmp_path, env=env, capture_output=True, text=True)
    assert done.returncode == code, done.stdout + done.stderr
