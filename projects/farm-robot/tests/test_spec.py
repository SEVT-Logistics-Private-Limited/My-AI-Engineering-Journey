"""The agreement with the planner is an unchanged copy, and its own checks pass here."""

import hashlib
import subprocess
import sys
from pathlib import Path

import farm_robot.planning

SPEC = Path(farm_robot.planning.__file__).parent / "spec_v4"


def ask(script: str) -> str:
    done = subprocess.run([sys.executable, "-B", SPEC / script], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_the_copy_is_unchanged():
    sums = [line.split() for line in (SPEC / "SHA256SUMS").read_text().splitlines()]
    assert len(sums) == 8
    for digest, name in sums:
        assert hashlib.sha256((SPEC / name).read_bytes()).hexdigest() == digest, name


def test_the_agreement_checks_itself():
    assert "53 answers, 70 shared cases, 14 answer cases, errors: 0" in ask("check_spec_v4.py")


def test_the_reader_reads_every_shared_case():
    assert "70 of 70 right" in ask("check_reader_v4.py")
