"""Check the engineering notes in docs/: structure, and that every Python example works.

1. Structure: every note (docs/NN-*.md) has the standard sections, as level-2 headings in this order
   (other sections may sit between them): Introduction, What is it?, Why is it needed?, How does it
   work?, Flow diagram, Runnable example, Real-world use cases, In our project.
2. Examples: every ```python block runs on its own in a fresh interpreter (no user site-packages, a
   temporary working directory, a clean environment with PYTHONHASHSEED=0, a time limit). It passes
   when it exits with status 0, writes nothing to stderr (so no warnings), and prints exactly the
   ```text block that follows it (only blank lines or a line "Output:" may sit between the two).
   Trailing spaces and trailing blank lines are ignored. Every note needs at least one example.
3. Same output on every CPU: an example that uses NumPy (or scikit-learn) runs a second time with NumPy
   limited to its baseline instruction set (NPY_ENABLE_CPU_FEATURES), as on an older processor, and
   must print the same. This catches results that depend on CPU-specific code paths, such as the order
   NumPy gives tied values when it sorts or partitions.

Needs the packages in docs/requirements.txt. Usage:
  pip install --require-hashes -r docs/requirements.txt
  python .github/scripts/check_notes.py                    # every note
  python .github/scripts/check_notes.py docs/14-rag.md     # some notes
"""
import argparse
import difflib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTE_RE = re.compile(r"^\d{2}-[a-z0-9-]+\.md$")
SECTIONS = ["Introduction", "What is it?", "Why is it needed?", "How does it work?", "Flow diagram",
            "Runnable example", "Real-world use cases", "In our project"]
TIMEOUT_S = 120
USES_NUMPY_RE = re.compile(r"^\s*(from|import)\s+(numpy|sklearn)\b", re.M)


def fenced_blocks(lines):
    """Every fenced block as (opening line index, closing line index, info string, body)."""
    found, i = [], 0
    while i < len(lines):
        if lines[i].lstrip().startswith("```"):
            start, info = i, lines[i].strip()[3:].strip()
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                i += 1
            found.append((start, i, info, "\n".join(lines[start + 1:i])))
        i += 1
    return found


def structure_errors(lines, blocks):
    inside = set()
    for start, end, _, _ in blocks:
        inside.update(range(start, end + 1))
    headings = [line[3:].strip() for n, line in enumerate(lines) if n not in inside and line.startswith("## ")]
    positions = [headings.index(s) if s in headings else -1 for s in SECTIONS]
    missing = [s for s, p in zip(SECTIONS, positions) if p < 0]
    if missing:
        return [f"missing section(s): {', '.join(missing)}"]
    if positions != sorted(positions):
        return [f"sections out of order: expected {' > '.join(SECTIONS)}"]
    return []


def expected_output(lines, blocks, k):
    """The ```text block right after block k, if only blank lines or 'Output:' separate them."""
    if k + 1 >= len(blocks):
        return None
    start, _, info, body = blocks[k + 1]
    between = lines[blocks[k][1] + 1:start]
    if info == "text" and all(line.strip() in ("", "Output:") for line in between):
        return body
    return None


def normalise(text):
    return [line.rstrip() for line in text.rstrip().splitlines()]


def run(code, extra_env=None):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir(), "PYTHONHASHSEED": "0",
           "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "LC_ALL": "C.UTF-8", **(extra_env or {})}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
    with tempfile.TemporaryDirectory() as cwd:
        return subprocess.run([sys.executable, "-s", "-P", "-"], input=code, capture_output=True, text=True,
                              encoding="utf-8", cwd=cwd, env=env, timeout=TIMEOUT_S)


def numpy_baseline():
    """NumPy's baseline CPU features (for example X86_V2), or None if NumPy can't report them."""
    probe = "import numpy as np; print(' '.join(np.show_config(mode='dicts')['SIMD Extensions']['baseline']))"
    try:
        result = run(probe)
    except subprocess.TimeoutExpired:
        return None
    return (result.stdout.strip() or None) if result.returncode == 0 else None


def check(path, baseline):
    """(errors, number of examples, number also run on the baseline CPU features) for one note."""
    rel = path.relative_to(ROOT)
    lines = path.read_text(encoding="utf-8").splitlines()
    blocks = fenced_blocks(lines)
    errors = [f"{rel}: {e}" for e in structure_errors(lines, blocks)]
    examples = [k for k, block in enumerate(blocks) if block[2] == "python"]
    cpu_checked = 0
    if not examples:
        errors.append(f"{rel}: no ```python example")
    for k in examples:
        start, _, _, code = blocks[k]
        where = f"{rel}:{start + 1}"
        expected = expected_output(lines, blocks, k)
        if expected is None:
            errors.append(f"{where}: no ```text output block after the example")
        try:
            result = run(code)
        except subprocess.TimeoutExpired:
            errors.append(f"{where}: still running after {TIMEOUT_S} s")
            continue
        if result.returncode != 0:
            errors.append(f"{where}: exit status {result.returncode}\n{result.stderr.strip()}")
            continue
        if result.stderr.strip():
            errors.append(f"{where}: wrote to stderr (a warning?)\n{result.stderr.strip()}")
        if expected is not None and normalise(result.stdout) != normalise(expected):
            diff = difflib.unified_diff(normalise(expected), normalise(result.stdout), "shown in the note",
                                        "printed by the example", lineterm="")
            errors.append(f"{where}: output differs from the note\n" + "\n".join(diff))
        if baseline and USES_NUMPY_RE.search(code):
            cpu_checked += 1
            try:
                again = run(code, {"NPY_ENABLE_CPU_FEATURES": baseline})
            except subprocess.TimeoutExpired:
                errors.append(f"{where}: still running after {TIMEOUT_S} s with NumPy limited to {baseline}")
                continue
            if again.returncode != 0 or again.stderr.strip() or normalise(again.stdout) != normalise(result.stdout):
                diff = difflib.unified_diff(normalise(result.stdout), normalise(again.stdout), "this CPU",
                                            f"NumPy limited to {baseline}", lineterm="")
                errors.append(f"{where}: output depends on the CPU (it changes with NumPy limited to its baseline "
                              f"instructions, {baseline})\n" + (again.stderr.strip() or "\n".join(diff)))
    return errors, len(examples), cpu_checked


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("notes", nargs="*", type=Path, help="notes to check (default: every docs/NN-*.md)")
    args = parser.parse_args()
    notes = [p.resolve() for p in args.notes] or sorted(p for p in (ROOT / "docs").iterdir() if NOTE_RE.match(p.name))
    if not notes:
        sys.exit("no notes found")
    baseline = numpy_baseline()
    errors, total, cpu_total = [], 0, 0
    for path in notes:
        found, count, cpu_checked = check(path, baseline)
        errors += found
        total += count
        cpu_total += cpu_checked
        print(f"{'FAIL' if found else 'ok  '} {path.relative_to(ROOT)} ({count} example{'s' * (count != 1)})")
    cpu_note = (f"{cpu_total} also run with NumPy limited to {baseline}" if baseline
                else "CPU check skipped: NumPy not installed")
    print(f"\n{len(notes)} notes, {total} examples ({cpu_note}), {len(errors)} problem{'s' * (len(errors) != 1)}")
    for error in errors:
        print(f"\n{error}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
