"""End-to-end evaluation of instructions (Plan B, B9): words in, block in a zone out.

    python scripts/evaluate_instructions.py --workers 4                       # the built-in rule planner
    python scripts/evaluate_instructions.py --planner-url $PLANNER_URL        # the real planner service
    python scripts/evaluate_instructions.py --list                            # just print the 100 instructions
    python scripts/evaluate_instructions.py --planner-url $PLANNER_URL --n 200 --plan-only   # the planner alone

100 instructions (the shared fixtures' wordings and many that are not in them) x random cube positions. Each one
goes through the whole path of the live page: the planner (``planning.client``, with its 5 s timeout and
fallback), the plan's checks, grounding, and the executor driving the learned pick and place skills in the
simulation, the camera finding the block (``planning.headless``). It succeeds when the plan ends and the block's
centre is inside the zone the instruction asked for. Every failure gets one stage label (``pickplace.failures``):

    plan        a plan for the wrong zone, a refusal of an instruction the robot can do, or a plan that did
                not pass the checks
    perception  the camera never found the block (FIND), or lost it and could not find it again
    grasp       the learned pick did not lift the block (after its retry)
    place       the learned place did not leave the block in the zone (after its retry)

Times: the planner's answer (wall clock), the robot's time from the plan's first step to its end (simulated
seconds; the live demo shows them in slow motion, ``autopilot.time_scale``), and their sum, instruction to finished.
Also checks that the planner refuses what it should (the fixtures' unsupported and cannot_plan cases).

``--plan-only`` measures the planner alone, in seconds instead of minutes: each instruction's plan must pass the
checks and place the block in the zone asked for; the robot does not run. With ``--planner-url`` a plan from the
fallback rules counts as a ``plan`` failure there, because the planner being measured did not answer.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import json
import math
import multiprocessing as mp
import os
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

from pickplace.config import load_config
from pickplace.failures import breakdown, format_breakdown
from pickplace.planning.client import PlannerClient
from pickplace.planning.ground import GroundingError, ground_plan
from pickplace.planning.headless import HeadlessRobot
from pickplace.planning.spec import LOCATIONS_V1, OBJECTS_V1, PlannerRejected, PlanRequest
from pickplace.planning.validate import PlanProblem, validate_plan

ZONES = {"GREEN_ZONE": ("green", "emerald"), "BLUE_ZONE": ("blue", "navy"), "PURPLE_ZONE": ("purple", "violet")}
VERBS = ["place", "put", "move", "drop", "set", "carry", "bring", "take"]
THINGS = ["the block", "the red block", "the cube", "the red cube"]
# {c}: the colour word. Fixed phrases, so the 100 are reproducible; the shared fixtures use only a few of them.
WHERES = ["in the {c} zone", "in the {c} space", "on the {c} pad", "into the {c} area", "to the {c} square",
          "onto the {c} spot", "in the {c} region", "on the {c} patch", "to the {c} target"]
POLITE = ["", "please ", "can you ", "now ", "okay, "]


def build_instructions(n: int = 100, seed: int = 0) -> list[dict]:
    """``n`` instructions, balanced over the three zones, each with the zone it means."""
    rng = random.Random(seed)
    out, seen = [], set()
    zones = list(ZONES)
    while len(out) < n:
        zone = zones[len(out) % 3]
        colour = ZONES[zone][0] if zone != "PURPLE_ZONE" or rng.random() < 0.7 else "violet"
        text = f"{rng.choice(POLITE)}{rng.choice(VERBS)} {rng.choice(THINGS)} {rng.choice(WHERES).format(c=colour)}".strip()
        if text in seen:
            continue
        seen.add(text)
        out.append({"id": len(out), "text": text, "zone": zone})
    return out


@contextlib.contextmanager
def event_loop():
    """One event loop to run every request on (asyncio.Runner is Python 3.11+; this project supports 3.10)."""
    loop = asyncio.new_event_loop()
    try:
        yield loop
    finally:
        loop.close()


def check_refusals(client: PlannerClient, fixtures: Path) -> tuple[int, int]:
    """How many of the fixtures' unsupported / cannot_plan / bad_request cases the planner refuses as expected."""
    cases = [json.loads(line) for line in (fixtures / "plan_cases.jsonl").read_text().splitlines() if line.strip()]
    cases = [c for c in cases if "error" in c["expect"] and c["tier"] != "bad_request" and "request" in c]
    right = 0
    with event_loop() as loop:     # one event loop for the client's connections (see work)
        for case in cases:
            try:
                loop.run_until_complete(client.plan(PlanRequest.model_validate(case["request"])))
            except PlannerRejected as exc:
                right += exc.code == case["expect"]["error"]
        loop.run_until_complete(client.aclose())
    return right, len(cases)


def work(args: tuple) -> list[dict]:
    """One worker process: its share of the instructions, one robot, one planner client."""
    shard, planner_url, seed, ground_truth, grasp_recovery, plan_only, occlusion_check = args
    cfg = with_occlusion_check(with_grasp_recovery(load_config(), grasp_recovery), occlusion_check)
    client = PlannerClient(planner_url or None, timeout_s=cfg.planning.timeout_s)
    rows = []
    body = contextlib.nullcontext() if plan_only else HeadlessRobot(cfg, seed=seed, ground_truth=ground_truth)
    # One event loop for every request: the client's pooled connections belong to the loop that opened them,
    # so a fresh asyncio.run() per request fails on the second one ("Event loop is closed").
    with event_loop() as loop, body as robot:
        for item in shard:
            row = {**item, "ok": False, "cause": None, "planner_s": None, "robot_s": None, "message": "", "source": None}
            req = PlanRequest(instruction=item["text"], objects=list(OBJECTS_V1), locations=list(LOCATIONS_V1))
            t0 = time.perf_counter()
            try:
                result = loop.run_until_complete(client.plan(req))
            except PlannerRejected as exc:
                row.update(cause="plan", message=f"refused ({exc.code}): {exc.message}",
                           planner_s=time.perf_counter() - t0)
                rows.append(row)
                continue
            row.update(planner_s=time.perf_counter() - t0, source=result.source)
            steps = result.response.steps
            if plan_only:
                rows.append(check_plan_only(row, steps, item["zone"], cfg, bool(planner_url)))
                continue
            try:
                validate_plan(steps, cfg.scene.objects, list(robot.zones))
                zone = ground_plan(steps, robot.zones, cfg)
            except (PlanProblem, GroundingError) as exc:
                row.update(cause="plan", message=exc.message)
                rows.append(row)
                continue
            if zone.name != item["zone"]:
                row.update(cause="plan", message=f"planned {zone.name}, asked for {item['zone']}")
                rows.append(row)
                continue
            run = robot.run_plan(steps)
            row["robot_s"] = run.seconds if run.success else None
            if run.success and run.zone_ok:
                row["ok"] = True
            else:
                row.update(cause=run.stage or "place", message=run.message or "the block ended outside the zone")
            rows.append(row)
        loop.run_until_complete(client.aclose())
    return rows


def check_plan_only(row: dict, steps, zone: str, cfg, measuring_a_planner: bool) -> dict:
    """``row`` filled in for ``--plan-only``: the plan alone must pass the checks and name ``zone``."""
    if measuring_a_planner and row["source"] != "planner":
        return {**row, "cause": "plan", "message": "the planner did not answer; the fallback rules did"}
    try:
        validate_plan(steps, cfg.scene.objects, list(LOCATIONS_V1))
    except PlanProblem as exc:
        return {**row, "cause": "plan", "message": exc.message}
    places = [s.location for s in steps if s.action == "PLACE"]
    if places != [zone]:
        return {**row, "cause": "plan", "message": f"planned {places}, asked for {zone}"}
    return {**row, "ok": True}


def with_grasp_recovery(cfg, on: bool | None):
    """``cfg`` with the executor's grasp recovery switched ``on`` or off (``None``: as configured)."""
    if on is None:
        return cfg
    executor = dataclasses.replace(cfg.planning.executor, grasp_recovery=on)
    return cfg.replace(planning=dataclasses.replace(cfg.planning, executor=executor))


def with_occlusion_check(cfg, check: str | None):
    """``cfg`` with the estimator's occlusion check set (``None``: as configured)."""
    if check is None:
        return cfg
    return cfg.replace(perception=dataclasses.replace(cfg.perception, occlusion_check=check))


def pct(ok: int, n: int) -> str:
    """Rounded down, so 199/200 never reads as 100%."""
    return f"{math.floor(1000 * ok / n) / 10:g}% ({ok}/{n})" if n else "n/a"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=100, help="how many instructions (default 100)")
    ap.add_argument("--planner-url", default=os.environ.get("PLANNER_URL"), help="default: $PLANNER_URL, else the built-in rules")
    ap.add_argument("--workers", type=int, default=1, help="processes (one robot each; about one per CPU)")
    ap.add_argument("--seed", type=int, default=40000, help="the cube positions' seed (distinct per worker)")
    ap.add_argument("--ground-truth", action="store_true", help="find the block from the simulator instead of the camera (debugging)")
    ap.add_argument("--grasp-recovery", action=argparse.BooleanOptionalAction, default=None,
                    help="switch the executor's grasp recovery on or off (default: as in the config)")
    ap.add_argument("--list", action="store_true", help="print the instructions and exit")
    ap.add_argument("--occlusion-check", choices=("largest_blob", "expected_blob"), default=None,
                    help="perception.occlusion_check (default: as in the config)")
    ap.add_argument("--plan-only", action="store_true", help="check the plans only; the robot does not run")
    ap.add_argument("--out", type=Path, help="write every result as JSON")
    args = ap.parse_args()
    items = build_instructions(args.n)
    if args.list:
        for it in items:
            print(f"{it['id']:3d}  {it['zone']:<12} {it['text']}")
        return
    shards = [items[i::args.workers] for i in range(args.workers)]
    jobs = [(s, args.planner_url, args.seed + i, args.ground_truth, args.grasp_recovery, args.plan_only,
             args.occlusion_check)
            for i, s in enumerate(shards)]
    t0 = time.time()
    if args.workers == 1:
        rows = work(jobs[0])
    else:
        with mp.get_context("spawn").Pool(args.workers) as pool:
            rows = [r for part in pool.map(work, jobs) for r in part]
    rows.sort(key=lambda r: r["id"])
    n, ok = len(rows), sum(r["ok"] for r in rows)
    stages = [r["cause"] for r in rows if not r["ok"]]
    planner_s = [r["planner_s"] for r in rows if r["planner_s"] is not None]
    robot_s = [r["robot_s"] for r in rows if r["robot_s"] is not None]
    cfg = load_config()
    slow = 1 / cfg.autopilot.time_scale
    sources = Counter(r["source"] for r in rows if r["source"])
    fixtures = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "plan_spec_v1"
    refused = check_refusals(PlannerClient(args.planner_url or None, timeout_s=cfg.planning.timeout_s), fixtures)
    recovery = with_grasp_recovery(cfg, args.grasp_recovery).planning.executor.grasp_recovery
    print(f"\nplanner: {args.planner_url or 'built-in rules'}; plans from: {dict(sources)}; "
          f"grasp recovery {'on' if recovery else 'off'}; occlusion check "
          f"{with_occlusion_check(cfg, args.occlusion_check).perception.occlusion_check}; {time.time() - t0:.0f} s wall")
    print(f"{'plan for the correct zone' if args.plan_only else 'block in the correct zone'}: {pct(ok, n)}")
    print(f"failures by stage: {format_breakdown(stages)}")
    if planner_s:
        print(f"planner answer: median {1000 * statistics.median(planner_s):.0f} ms, p95 "
              f"{1000 * sorted(planner_s)[int(0.95 * (len(planner_s) - 1))]:.0f} ms")
    if robot_s:
        print(f"robot, first step to end: median {statistics.median(robot_s):.2f} s, p95 "
              f"{sorted(robot_s)[int(0.95 * (len(robot_s) - 1))]:.2f} s of robot time "
              f"(x{slow:g} in the live demo: median {slow * statistics.median(robot_s):.1f} s)")
        total = [p + slow * r for p, r in zip(planner_s, robot_s)]
        print(f"instruction to finished in the live demo: median {statistics.median(total):.1f} s, "
              f"p95 {sorted(total)[int(0.95 * (len(total) - 1))]:.1f} s")
    print(f"refusals as expected (unsupported / cannot_plan fixtures): {pct(*refused)}")
    for r in rows:
        if not r["ok"]:
            print(f"  FAIL #{r['id']} [{r['cause']}] {r['text']!r} -> {r['message']}")
    if args.out:
        args.out.write_text(json.dumps({"planner": args.planner_url, "plan_only": args.plan_only, "n": n, "ok": ok, "causes": breakdown(stages),
                                        "rows": rows}, indent=1))
    sys.exit(0 if ok == n else 1)


if __name__ == "__main__":
    main()
