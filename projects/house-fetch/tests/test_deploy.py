"""``deploy/deploy_house.sh planner`` with a pretended Azure: which planner it accepts, and when it says that it is done."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy/deploy_house.sh"
RULES = {"mode": "rules", "healthy": None}
STARTING = {"mode": "service", "healthy": False, "version": None}
READY = {"mode": "service", "healthy": True, "version": "planner-551m@v3"}
UPDATE = "containerapp update -n house-fetch -g rg-robot-teleop "

AZ = """
import os, sys
open(os.environ["PRETENDED"] + "/az.txt", "a").write(" ".join(sys.argv[1:]) + "\\n")
if "properties.configuration.ingress.fqdn" in sys.argv:
    print("house.example.org")
"""
CURL = """
import os, sys
from pathlib import Path
answers = Path(os.environ["PRETENDED"], "answers.txt")
first, *rest = answers.read_text().splitlines()
answers.write_text("\\n".join(rest or [first]))
sys.exit(22) if first == "no answer" or sys.argv[-1] != "https://house.example.org/healthz" else print(first)
"""


@pytest.fixture
def planner(tmp_path):
    """The command, with pretended ``az``, ``curl`` and ``sleep``. ``answers``: what the app says about its planner, one after the other."""
    for name, code in (("az", AZ), ("curl", CURL), ("sleep", "")):
        (tmp_path / name).write_text(f"#!{sys.executable}\n{code}")
        (tmp_path / name).chmod(0o755)

    def run(url, *answers, **settings):
        lines = [a if isinstance(a, str) else json.dumps({"status": "ok", "planner": a}) for a in answers]
        (tmp_path / "answers.txt").write_text("\n".join(lines))
        (tmp_path / "az.txt").write_text("")
        env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "PRETENDED": str(tmp_path), "PLANNER_URL": url} | settings
        r = subprocess.run(["bash", str(SCRIPT), "planner"], env=env, capture_output=True, text=True, timeout=60)
        updates = [x for x in (tmp_path / "az.txt").read_text().splitlines() if x.startswith("containerapp update")]
        return r.returncode, r.stdout + r.stderr, updates

    return run


@pytest.mark.parametrize("url", ["http://planner-house", "https://planner.example.org"])
def test_it_is_done_when_house_fetch_reaches_the_planner(planner, url):
    code, said, updates = planner(url, RULES, "no answer", STARTING, STARTING, READY)
    assert code == 0 and said.splitlines()[-1] == "==> House Fetch now asks planner-551m@v3", said
    assert updates == [f"{UPDATE}--set-env-vars PLANNER_URL={url} -o none"]


@pytest.mark.parametrize("answer", [RULES, STARTING, "no answer", "not JSON"])
def test_a_planner_that_never_answers_is_not_called_done(planner, answer):
    code, said, _ = planner("http://planner-house", answer)
    assert code == 1 and "does not reach http://planner-house, so the built-in rules answer" in said and "now asks" not in said


@pytest.mark.parametrize("url", ["http://planner.example.org", "planner-house", "ftp://planner-house", "http://planner-house/plan",
                                 "http://planner-house --cpu 8"])
def test_other_addresses_are_refused(planner, url):
    code, said, updates = planner(url, READY)
    assert code == 1 and "PLANNER_URL is http://" in said and not updates


def test_an_empty_address_goes_back_to_the_rules(planner):
    code, said, updates = planner("", RULES)
    assert code == 0 and "built-in rules" in said and updates == [f"{UPDATE}--remove-env-vars PLANNER_URL -o none"]


def test_no_other_app_is_touched(planner):
    code, said, updates = planner("http://planner-house", READY, APP_NAME="teleop")
    assert code == 1 and "never touches another app" in said and not updates
