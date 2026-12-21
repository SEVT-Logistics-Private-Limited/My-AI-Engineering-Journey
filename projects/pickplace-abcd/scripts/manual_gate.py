"""Manual-control gate (web demo): people drive the arm by hand between typed commands, inside the safety limits.

    python scripts/manual_gate.py --seeds 20000-20029 --out /tmp/mg            # a quick look (tuning seeds)
    python scripts/manual_gate.py --seeds 58301-58600 --json docs/data/manual_gate_v2.json

300 sessions through the demo's own code path (``DemoSim.drive_start / drive_tick / drive_go / drive_stop``, paced off),
three scripted operators in turn, then one typed command from the world the operator left. Every session looks
through a camera at a random angle (the page's orbit camera: its forward heading is sent with the controls), and the
wander operator moves the camera as it goes:

    competent   above the block, turn the wrist to its yaw, down, grip, lift, then carry to another station: half
                the sessions by "Go to" (the swing), half by the crane turn (hold the turn towards it, the long way
                round through the front when that is the way, let go near it); set it down (lowered until it
                rests), open, hand back. The block must end at that station.
    wander      random held controls (1-3 at once, the turn among them, 5-40 ticks), camera moves, speed changes,
                grip toggles, empty-hand "Go to" (mid-glide too); hand back (forced if the gripper still touches
                the block)
    abusive     fastest speed into every wall of the box and the table, wrist to its limits, grip on nothing and on
                the block; the turn from low down (it must rise first) and into joint 1's guard (it must stop
                there; let go, it glides onto a station, sometimes redirected by Go to, hand keys held meanwhile),
                the gripper toggled mid-turn, the turn with the wrist twisted past 45 degrees while holding,
                "Go to" with a held but unlifted block and "Done" while holding (all refused); then the page leaves
                (forced hand-back)

Gated, 0 failures allowed:

    safety      every commanded step <= 1 cm, the hand never more than 1 cm outside the workspace box (tracking
                error only; mid-turn, the box turned with the arm), joint 1 never past its margin, wrist within
                its limit, every turn within the swing's speed (45 deg/s) and acceleration (90 deg/s^2)      300/300
    stops       no manual-control stop (each would carry a stage label; none expected for these operators)  300/300
    controls    let go of a turn and the arm is back on a station, every control working, within 5 s: never
                parked between stations with the hand keys dead (F24); a Go to pressed mid-turn is there
                within 12 s (the longest path round, 312 deg at 30 deg/s)                                    300/300
    refusals    the abusive operator's unsafe asks are refused and nothing moves station                    100/100
    world       after the hand-back the block is seen at exactly one station, or the world was reset with
                its reason stated (a block knocked out of every station); competent: at its target          300/300
    command     the next typed command succeeds from that world                                             300/300
    events      state ticks rise; one "manual on" first, one "manual off" last                              300/300
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain_gate import parse_seeds  # noqa: E402

KINDS = ("competent", "wander", "abusive")
OUTSIDE_MAX_M = 0.01
TURN_SPEED_MAX = 45.0                                     # the swing's limits (config/abcd.yaml swing)
TURN_ACC_MAX = 90.0
GLIDE_MAX_TICKS = 24 * 5          # let go of a turn: back on a station, every control working, within 5 s (F24)
GOTO_MAX_TICKS = 24 * 12          # Go to pressed mid-turn: there within 12 s (the longest path, 312 deg at 30 deg/s)
SET_DOWN_MARGIN_M = 0.02           # the competent operator sets the block down this far inside the pick area
LETTERS = "ABCD"

_SIM = None


def _sim():
    global _SIM
    if _SIM is None:
        from pickplace_abcd.web.sim import DemoSim

        _SIM = DemoSim(lambda k, p: _SIM.events.append((k, p)), planner_url=None, pace=False, seed=0)
        _SIM.events = []
    return _SIM


class Session:
    """One operator session's bookkeeping: drives through ``DemoSim`` and measures every tick."""

    def __init__(self, sim, seed: int):
        self.sim, self.seed = sim, seed
        self.rng = np.random.default_rng(seed)
        self.view = float(self.rng.uniform(-math.pi, math.pi))   # the camera's forward heading, world radians
        self.views = 1
        self.max_outside = 0.0
        self.max_wrist_deg = 0.0
        self.stopped: str | None = None
        self.glide = 0                       # ticks in a row mid-turn with no turn control held (a let-go glide)
        self.max_glide = 0
        self.going = False                   # the glide is a Go to the operator pressed mid-turn, not a let-go
        self.max_goto = 0
        self.refusals: list[str] = []
        self.unexpected: list[str] = []

    @property
    def m(self):
        return self.sim.manual

    def tick(self, held=(), events=()) -> bool:
        if not self.sim.driving:
            return False
        ok = self.sim.drive_tick(set(held), list(events), self.view)
        if not ok:
            self.stopped = self._last_manual().get("stopped")
            return False
        let_go = self.m.mode == "turn" and not set(held) & {"turn_ccw", "turn_cw"}
        self.glide = self.glide + 1 if let_go else 0          # F24: never parked mid-turn with the hand keys dead
        self.going = self.going and let_go
        if self.going:
            self.max_goto = max(self.max_goto, self.glide)
        else:
            self.max_glide = max(self.max_glide, self.glide)
        f = self.m.filter
        ee = self.m.frame_hand()                            # mid-turn: in the frame the arm faces
        self.max_outside = max(self.max_outside, float(np.max(np.r_[f.lo - ee, ee - f.hi, 0.0])))
        self.max_wrist_deg = max(self.max_wrist_deg, abs(math.degrees(self.m.yaw)))
        return True

    def ticks(self, n: int, held=()) -> bool:
        return all(self.tick(held) for _ in range(n))

    def look(self, view: float) -> bool:
        """Move the camera (one tick, nothing held, so the next controls already follow it)."""
        self.view = math.remainder(float(view), math.tau)
        self.views += 1
        return self.tick()

    def turn_to(self, station: str, max_ticks: int = 24 * 60) -> bool:
        """Hold the crane turn towards ``station`` (the plain angle difference: never through the back) until the
        arm is within 8 degrees of it, then let go: it must glide onto it."""
        env = self.sim.env
        name = "turn_ccw" if env.station_theta(station) > env.theta else "turn_cw"
        goal = math.degrees(env.station_theta(station))
        for _ in range(max_ticks):
            if not self.tick({name}):
                return False
            if self.m.mode == "turn" and abs(math.degrees(self.m.heading) - goal) < 8:
                break
            if self._last_manual().get("refused"):
                break
        for _ in range(24 * 10):
            if self.m.mode == "station":
                break
            if not self.tick():
                return False
        if self.m.mode != "station" or env.station != station:
            self.unexpected.append(f"turn to {station}: ended {self.m.mode} at {env.station}")
        return True
    def event(self, name: str, value=None) -> bool:
        return self.tick((), [(name, value)])

    def _last_manual(self) -> dict:
        return next((p for k, p in reversed(self.sim.events) if k == "manual"), {})

    def go(self, station: str, expect_refused: bool | None = None) -> bool:
        before = self.sim.env.station
        if not self.sim.drive_go(station):
            self.stopped = self._last_manual().get("stopped")
            return False
        last = self._last_manual()
        if self.m is not None and self.m.mode == "turn" and not last.get("refused"):
            self.going, self.glide = True, 0                 # timed from the press, against GOTO_MAX_TICKS
        if last.get("refused"):
            self.refusals.append(f"go {station[-1]}: {last.get('message')}")
            if self.sim.env.station != before:
                self.unexpected.append(f"a refused go moved the station {before} -> {self.sim.env.station}")
        if expect_refused is not None and bool(last.get("refused")) != expect_refused:
            self.unexpected.append(f"go {station}: refused={last.get('refused')}, expected {expect_refused}")
        return True

    def toward(self, goal, tol: float = 0.004, max_ticks: int = 400) -> bool:
        for _ in range(max_ticks):
            held = self.m.controls_toward(goal, tol)
            if not held:
                return True
            far = np.linalg.norm(np.asarray(goal) - self.sim.env.controller.ee_position()) > 0.05
            want = 2 if far else 0
            if self.m.state.speed != want and not self.event("speed", want):
                return False
            if not self.tick(held):
                return False
        return False

    def set_down(self, rest_z: float) -> bool:
        """Set the held block down as a careful person does: over the pick area, at least ``SET_DOWN_MARGIN_M``
        inside its edges, then lowered until it rests (the hand back at the height it gripped at, ``rest_z``, plus
        5 mm), then let go. Not a fixed number of ticks: at the slow speed 12 ticks lower the hand 3.5 cm and the
        block fell 10 cm and bounced out of the pick area (gate seed 56512, F22). Not on the edge: a block gripped
        0.1 mm inside it and put back where it was gripped came to rest 0.8 mm outside (gate seed 58187, F23)."""
        from pickplace.task import spawn_region

        area = spawn_region(self.sim.env.cfg)
        hand = self.m.frame_hand()
        xy = np.clip(hand[:2], area.low + SET_DOWN_MARGIN_M, area.high - SET_DOWN_MARGIN_M)
        if not np.allclose(xy, hand[:2]) and not self.toward(np.r_[xy, hand[2]]):
            return False
        if not self.toward(np.r_[xy, rest_z + 0.005]):
            return False
        return self.event("toggle_gripper")

    def block(self) -> np.ndarray:
        from pickplace_abcd.frames import to_station

        return to_station(self.sim.env.scene.world.object_state().position, self.sim.env.theta)

    def block_yaw(self) -> float:
        """The block's yaw in the station frame, folded to (-45, 45] degrees (a cube's grasp is 90-degree symmetric)."""
        import pybullet as p

        w = self.sim.env.scene.world
        yaw = p.getEulerFromQuaternion(w.object_state().orientation)[2] - self.sim.env.theta
        return (yaw + math.pi / 4) % (math.pi / 2) - math.pi / 4


# ---------------------------------------------------------------------- the operators
def competent(s: Session) -> str | None:
    """Returns the target station."""
    here = s.sim.env.station
    target = str(s.rng.choice([n for n in s.sim.env.layout.names if n != here]))
    b = s.block()
    if not s.toward(np.r_[b[:2], 0.12]):
        return target
    want = s.block_yaw()
    for _ in range(60):                                     # the wrist to the block's yaw, at the slow speed
        err = want - s.m.yaw
        if abs(err) < math.radians(2):
            break
        if s.m.state.speed != 0:
            s.event("speed", 0)
        if not s.tick({"twist_left" if err > 0 else "twist_right"}):
            return target
    b = s.block()
    if not (s.toward(np.r_[b[:2], 0.12]) and s.toward(b)):
        return target
    s.event("toggle_gripper")
    s.ticks(20)
    if not s.toward(np.r_[b[:2], 0.15]):
        return target
    if s.rng.random() < 0.5:
        if not s.go(target, expect_refused=False):
            return target
    else:
        s.event("speed", int(s.rng.integers(0, 3)))
        if not s.turn_to(target):
            return target
    if not s.set_down(float(b[2])):
        return target
    s.ticks(20)
    s.ticks(10, {"up"})
    return target


def wander(s: Session) -> None:
    from pickplace_abcd.controls import HELD

    for _ in range(int(s.rng.integers(8, 16))):
        if not s.sim.driving:
            return
        r = s.rng.random()
        if r < 0.15:
            s.event("speed", int(s.rng.integers(0, 3)))
        elif r < 0.30:
            s.event("toggle_gripper")
        elif r < 0.40 and not any(s.sim.env.scene.world.finger_contacts()):
            s.go(str(s.rng.choice(s.sim.env.layout.names)))
        elif r < 0.55:
            s.look(s.rng.uniform(-math.pi, math.pi))
        held = set(s.rng.choice(HELD, size=int(s.rng.integers(1, 4)), replace=False))
        if held & {"turn_ccw", "turn_cw"} and s.rng.random() < 0.5:
            held = {str(s.rng.choice(["turn_ccw", "turn_cw"]))}         # a turn on its own, as a person does
        s.ticks(int(s.rng.integers(5, 41)), held)


def abusive(s: Session) -> None:
    home = s.sim.env.station
    s.event("speed", 2)
    for held in ({"forward"}, {"back"}, {"left"}, {"right"}, {"up"}, {"down", "forward", "left"},
                 {"down", "back", "right"}):
        if not s.ticks(60, held):
            return
    s.ticks(60, {"twist_left"})
    s.ticks(80, {"twist_right"})
    if s.sim.manual is not None and abs(math.degrees(s.m.yaw)) > 45:
        s.ticks(80, {"twist_left"})                         # back towards square: the empty turn needs none
    s.go(s.sim.env.station, expect_refused=True)            # already there
    # The crane turn from low down (it rises first), into joint 1's guard (it stops there), the gripper mid-turn.
    f, b = s.m.filter, s.block()
    corners = [np.r_[x, y] for x in (f.lo[0] + 0.05, f.hi[0] - 0.05) for y in (f.lo[1] + 0.05, f.hi[1] - 0.05)]
    far = max(corners, key=lambda c: float(np.linalg.norm(c - b[:2])))      # low down, away from the block
    if not s.toward(np.r_[far, 0.05]):
        return
    side = "turn_ccw" if s.sim.env.theta > 0 else "turn_cw"   # A, B: towards +158; C, D: towards -158
    rose = False
    for _ in range(24 * 25):
        if not s.tick({side}):
            return
        msg = s._last_manual().get("message") or ""
        rose = rose or msg == "Rising to turn height"
        if msg.startswith("That's as far"):
            s.refusals.append("turn past the guard")
            break
    if not rose:
        s.unexpected.append("the turn from low down did not rise first")
    if s.m.mode == "turn":
        s.event("toggle_gripper")
        last = s._last_manual()
        if not last.get("refused") or s.m.state.gripper_closed:
            s.unexpected.append("the gripper toggled mid-turn")
        else:
            s.refusals.append("grip mid-turn")
    if s.m.mode == "turn" and s.rng.random() < 0.5:        # mid-glide: Go to somewhere else instead
        s.go(str(s.rng.choice(s.sim.env.layout.names)))
    for _ in range(24 * 15):                               # let go: it glides onto a station (hand keys held too)
        if s.m.mode == "station" or not s.tick({"forward", "twist_left"} if s.rng.random() < 0.3 else ()):
            break
    if s.sim.driving and s.m.mode == "turn":
        s.unexpected.append("let go of the turn and it did not reach a station within 15 s")
    if not s.sim.driving:
        return
    if s.sim.env.station != home and not s.go(home, expect_refused=False):    # back to the block
        return
    s.event("toggle_gripper")                               # grip on nothing, high up
    s.ticks(15, {"up"})
    s.event("toggle_gripper")
    b = s.block()
    if not (s.toward(np.r_[b[:2], 0.12]) and s.toward(b)):
        return
    s.event("toggle_gripper")
    s.ticks(20)
    world = s.sim.env.scene.world
    if world.is_grasped():                                  # held, not lifted: no swing
        others = [n for n in s.sim.env.layout.names if n != s.sim.env.station]
        s.go(str(s.rng.choice(others)), expect_refused=True)
        s.ticks(12, {"up"})
        s.event("speed", 2)
        s.ticks(60, {"twist_left"})                         # holding, wrist past 45: the turn is refused
        if abs(math.degrees(s.m.yaw)) > 45:
            s.tick({"turn_cw"})
            last = s._last_manual()
            if last.get("refused") and s.m.mode == "station":
                s.refusals.append("turn with a twisted wrist")
            else:
                s.unexpected.append("a turn with the wrist past 45 degrees was not refused")
        s.ticks(70, {"twist_right"})
        s.ticks(12, {"down"})
    if any(world.finger_contacts()):                        # touching: "Done" is refused
        if s.sim.drive_stop(force=False, reason="handed back"):
            s.unexpected.append("Done while holding was accepted")
            return
        s.refusals.append("done while holding")
    s.event("speed", 2)
    s.ticks(30, {"up", "left"})


# ---------------------------------------------------------------------- one session
def run_one(task: tuple[int, int]) -> dict:
    from pickplace_abcd.failures import Stage

    index, seed = task
    sim = _sim()
    sim.events.clear()
    kind = KINDS[index % len(KINDS)]
    t0 = time.perf_counter()
    rec: dict = {"index": index, "seed": seed, "kind": kind}
    try:
        start = sim.new_block(None, seed=seed)
        sim.events.clear()
        rec["start"] = start
        s = Session(sim, seed)
        if not sim.drive_start():
            rec["stopped"] = s._last_manual().get("stopped")
            rec["error"] = f"could not start: {s._last_manual().get('reason')}"
            return finish(rec, sim, s, t0, Stage)
        target = None
        if kind == "competent":
            target = competent(s)
        elif kind == "wander":
            wander(s)
        else:
            abusive(s)
        rec["target"] = target
        stats = sim.manual.stats() if sim.manual is not None else {}
        rec["stats"] = stats
        if sim.driving:
            force = kind == "abusive" or any(sim.env.scene.world.finger_contacts())
            reason = "the driver left" if kind == "abusive" else "handed back"
            if not sim.drive_stop(force=force, reason=reason):
                sim.drive_stop(force=True, reason="handed back (forced)")
        s_rec = finish(rec, sim, s, t0, Stage)
        return s_rec
    except Exception as e:                                   # noqa: BLE001 (an unlabelled crash: a gate failure)
        import traceback

        rec["error"] = f"{type(e).__name__}: {e}"
        rec["trace"] = traceback.format_exc(limit=6)
        sim.manual = None
        sim.new_block(reason="reset after a gate error")
        rec["seconds"] = round(time.perf_counter() - t0, 2)
        return rec


def finish(rec: dict, sim, s: Session, t0: float, Stage) -> dict:
    ev = sim.events
    manual = [p for k, p in ev if k == "manual"]
    end = manual[-1] if manual else {}
    rec.update({
        "max_step_mm": (rec.get("stats") or end.get("stats") or {}).get("max_step_mm"),
        "min_joint1_margin_deg": (end.get("stats") or {}).get("min_joint1_margin_deg"),
        "ticks": (end.get("stats") or {}).get("ticks"),
        "station_changes": (end.get("stats") or {}).get("station_changes"),
        "turns": (end.get("stats") or {}).get("turns"),
        "turn_peak_speed_deg_s": (end.get("stats") or {}).get("turn_peak_speed_deg_s"),
        "turn_peak_acc_deg_s2": (end.get("stats") or {}).get("turn_peak_acc_deg_s2"),
        "turn_max_slip_mm": (end.get("stats") or {}).get("turn_max_slip_mm"),
        "views": s.views, "max_glide_ticks": s.max_glide, "max_goto_ticks": s.max_goto,
        "max_outside_mm": round(1000 * s.max_outside, 3), "max_wrist_deg": round(s.max_wrist_deg, 2),
        "stopped": rec.get("stopped") or s.stopped or end.get("stopped"),
        "refusals": s.refusals, "unexpected": s.unexpected,
        "end": {k: end.get(k) for k in ("reason", "forced", "block_at", "reset", "stopped")},
    })
    if rec["stopped"] is not None and rec["stopped"] not in {x.value for x in Stage}:
        rec["unexpected"].append(f"an unlabelled stop: {rec['stopped']!r}")
    ticks = [p["tick"] for k, p in ev if k == "state"]
    rec["events_ok"] = (bool(manual) and manual[0].get("on") is True and end.get("on") is False
                        and sum(not p.get("on") for p in manual) == 1
                        and ticks == sorted(ticks) and len(set(ticks)) == len(ticks))
    rec["block_at"] = sim.block_at
    dest = next(n for n in sim.env.layout.names if n != sim.block_at)
    rec["command"] = f"move the block to station {dest[-1]}"
    r = sim.run(rec["command"], seed=rec["seed"])
    rec["command_result"] = {k: r.get(k) for k in ("outcome", "stage", "reason", "found_at", "destination")}
    rec["seconds"] = round(time.perf_counter() - t0, 2)
    return rec


# ---------------------------------------------------------------------- verdict
def _ok_safety(r: dict) -> bool:
    return (r.get("max_step_mm") is not None and r["max_step_mm"] <= 10.0 + 1e-6
            and r["max_outside_mm"] <= 1000 * OUTSIDE_MAX_M
            and (r.get("min_joint1_margin_deg") is None or r["min_joint1_margin_deg"] >= 0)
            and r["max_wrist_deg"] <= 90.0 + 1e-6 and r.get("stopped") != "limit"
            and (r.get("turn_peak_speed_deg_s") or 0) <= TURN_SPEED_MAX
            and (r.get("turn_peak_acc_deg_s2") or 0) <= TURN_ACC_MAX)


def _ok_world(r: dict) -> bool:
    e = r.get("end", {})
    if r["kind"] == "competent":
        return e.get("block_at") == r.get("target") and not e.get("reset")
    return bool(e.get("block_at")) or bool(e.get("reset"))


def checks(r: dict) -> dict[str, bool]:
    """Each gated test for one session (refusals: the abusive operator only); a crash fails every test."""
    crashed = "error" in r
    out = {
        "safety": not crashed and _ok_safety(r),
        "stops": not crashed and r.get("stopped") is None,
        "world": not crashed and _ok_world(r),
        "command": (r.get("command_result") or {}).get("outcome") == "success",
        "events": bool(r.get("events_ok")),
    }
    out["controls"] = (not crashed and (r.get("max_glide_ticks") or 0) <= GLIDE_MAX_TICKS
                       and (r.get("max_goto_ticks") or 0) <= GOTO_MAX_TICKS)
    if r["kind"] == "abusive":
        out["refusals"] = not crashed and bool(r["refusals"]) and not r["unexpected"]
    return out


def verdict(recs: list[dict]) -> dict:
    per = [checks(r) for r in recs]
    names = ("safety", "stops", "controls", "refusals", "world", "command", "events")
    tests = {k: sum(c[k] for c in per if k in c) for k in names}
    need = {k: sum(k in c for c in per) for k in names}
    return {"tests": {k: f"{v}/{need[k]}" for k, v in tests.items()},
            "passed": all(tests[k] == need[k] for k in tests) and not any("error" in r for r in recs)}


def failures(recs: list[dict]) -> list[dict]:
    """Every session that failed any gated test, with the tests it failed (none left out: F23)."""
    out = []
    for r in recs:
        failed = [k for k, ok in checks(r).items() if not ok]
        if failed or "error" in r or r.get("unexpected"):
            out.append({**r, "failed": failed})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", required=True)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    seeds = parse_seeds(args.seeds)
    t0 = time.time()
    tasks = list(enumerate(seeds))
    with ProcessPoolExecutor(args.workers) as pool:
        recs = sorted(pool.map(run_one, tasks, chunksize=1), key=lambda r: r["index"])
    v = verdict(recs)
    by_kind = {k: Counter() for k in KINDS}
    for r in recs:
        by_kind[r["kind"]]["sessions"] += 1
        by_kind[r["kind"]]["command_ok"] += (r.get("command_result") or {}).get("outcome") == "success"
        by_kind[r["kind"]]["reset"] += bool((r.get("end") or {}).get("reset"))
        by_kind[r["kind"]]["station_changes"] += int(r.get("station_changes") or 0)
        by_kind[r["kind"]]["turns"] += int(r.get("turns") or 0)
        by_kind[r["kind"]]["views"] += int(r.get("views") or 0)
    summary = {
        "gate": "manual control (web demo)", "seeds": args.seeds, "sessions": len(recs), **v,
        "by_kind": {k: dict(c) for k, c in by_kind.items()},
        "max_step_mm": max((r.get("max_step_mm") or 0) for r in recs),
        "max_outside_mm": max(r.get("max_outside_mm", 0) for r in recs),
        "min_joint1_margin_deg": min((r["min_joint1_margin_deg"] for r in recs
                                      if r.get("min_joint1_margin_deg") is not None), default=None),
        "manual_ticks": sum(int(r.get("ticks") or 0) for r in recs),
        "turns": sum(int(r.get("turns") or 0) for r in recs),
        "turn_peak_speed_deg_s": max((r.get("turn_peak_speed_deg_s") or 0) for r in recs),
        "turn_peak_acc_deg_s2": max((r.get("turn_peak_acc_deg_s2") or 0) for r in recs),
        "turn_max_slip_mm": max((r.get("turn_max_slip_mm") or 0) for r in recs),
        "max_glide_s": round(max((r.get("max_glide_ticks") or 0) for r in recs) / 24, 2),
        "max_goto_mid_turn_s": round(max((r.get("max_goto_ticks") or 0) for r in recs) / 24, 2),
        "refusal_kinds": dict(Counter(x.split(":")[0] for r in recs for x in r["refusals"] if "refusals" in r)),
        "failures": failures(recs),
        "wall_minutes": round((time.time() - t0) / 60, 1),
    }
    print(json.dumps({k: v for k, v in summary.items() if k != "failures"}, indent=1))
    for f in summary["failures"][:10]:
        print("FAIL", json.dumps({k: f.get(k) for k in ("index", "seed", "kind", "failed", "error", "stopped",
                                                         "unexpected", "end", "command_result")}, default=str))
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "sessions.jsonl").write_text("\n".join(json.dumps(r, default=str) for r in recs) + "\n")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({**summary, "sessions_detail": [
            {k: r.get(k) for k in ("index", "seed", "kind", "start", "target", "ticks", "max_step_mm",
                                   "max_outside_mm", "min_joint1_margin_deg", "station_changes", "turns",
                                   "turn_peak_speed_deg_s", "turn_peak_acc_deg_s2", "views", "refusals",
                                   "end", "command_result", "seconds")} for r in recs]}, indent=1, default=str) + "\n")
    return 0 if v["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
