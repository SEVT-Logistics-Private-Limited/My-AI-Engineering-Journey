"""Equivalence tests E-IK, E1 and E2 (Phase 2): the skills see the same problem at every station.

    E-IK  IK at a station = the front solution with joint 1 turned by theta (joints 2-7 within 1e-4 rad)
    E1    the station env at 0 deg is bit-identical to the live env: observations, actions, outcomes, paths
    E2    the same seeds at A-D (ground truth): the same outcome for every seed, station-frame paths within 1 mm

E1 and E2 run the live release loop (``scripts/evaluate.py``'s ``evaluate_place_hybrid``: the learned pick with
recovery, then the planned place) unchanged. In this process only, its ``PickPlaceEnv`` name points at a
recording env (the live env, or the station env) and its ``FrameRecorder`` at a sampler that records the hand
and the cube, in the frame the skills see, after every control tick of both the pick and the place.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import math
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .boundary import LIVE_PROJECT

E_IK_TOL = 1e-4          # rad
E2_PATH_TOL = 1e-3       # m
RECORD_SKIP = ("seconds",)


def live_evaluate():
    """The live evaluation script, imported as a module (it is a script, not part of the package)."""
    spec = importlib.util.spec_from_file_location("live_evaluate", LIVE_PROJECT / "scripts" / "evaluate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- E-IK
@dataclass(frozen=True)
class IKResult:
    angle_deg: float
    targets: int
    unreachable_skipped: int
    max_joint1_error: float      # |q1_station - (q1_front + theta)|
    max_other_error: float       # max over joints 2-7 of |q_station - q_front|

    @property
    def passed(self) -> bool:
        return self.targets > 0 and max(self.max_joint1_error, self.max_other_error) <= E_IK_TOL


def ik_equivalence(angles_deg, targets: int, seed: int, cfg=None) -> list[IKResult]:
    """``targets`` reachable random targets per angle: the station controller's IK vs the live front solution.

    Targets: hand positions uniform in the env's workspace box (``workspace.ee_low/ee_high``) and wrist yaws in
    +-45 deg (the quarter turn the skills command), in the station frame. Reachable: the front solution puts the
    hand within 1 cm and 3 deg of the target. Each solve starts from the home pose (turned to face the station),
    as PyBullet's solver iterates from the current joint state.
    """
    import pybullet as p

    from pickplace.config import load_config
    from pickplace.kinematics import PandaController, orientation_error, top_down_orientation
    from pickplace.sim import ARM_JOINTS, Scene

    from .adapters import FramedScene
    from .controller import StationController
    from .frames import to_world

    cfg = cfg or load_config()
    scene = Scene(cfg, coupled_fingers=True)
    try:
        live, station = PandaController(scene), StationController(FramedScene(scene))
        home = np.array(cfg.robot.home_joints, float)
        lo, hi = np.array(cfg.workspace.ee_low), np.array(cfg.workspace.ee_high)

        def set_joints(q):
            for j, v in zip(ARM_JOINTS, q):
                p.resetJointState(scene.robot_id, j, float(v), physicsClientId=scene.client)

        results = []
        for k, angle in enumerate(angles_deg):
            theta = math.radians(angle)
            station.set_theta(theta)
            rng = np.random.default_rng(seed + k)
            turned_home = home.copy()
            turned_home[0] += theta
            done = skipped = 0
            err1 = err_rest = 0.0
            while done < targets:
                pos, yaw = rng.uniform(lo, hi), float(rng.uniform(-math.pi / 4, math.pi / 4))
                orn = top_down_orientation(yaw)
                set_joints(home)
                q_front = live.solve_ik(pos, orn, yaw)
                set_joints(q_front)
                ee, ee_orn = live.ee_pose()
                if np.linalg.norm(ee - pos) > 0.01 or orientation_error(ee_orn, orn) > math.radians(3):
                    skipped += 1
                    continue
                set_joints(turned_home)
                q_st = station.solve_ik(to_world(pos, theta), top_down_orientation(yaw + theta), yaw + theta)
                err1 = max(err1, abs(q_st[0] - (q_front[0] + theta)))
                err_rest = max(err_rest, float(np.max(np.abs(q_st[1:] - q_front[1:]))))
                done += 1
            results.append(IKResult(float(angle), done, skipped, err1, err_rest))
        return results
    finally:
        scene.close()


# ------------------------------------------------------------------- E1 / E2 runs
@dataclass(frozen=True)
class Condition:
    name: str
    env: str               # "live" (pickplace.env_place.PickPlaceEnv) or "station" (StationPickPlaceEnv)
    station: str           # station name for env="station" ("FRONT" = 0 deg)
    obs_source: str        # "perception" (release, camera) or "ground_truth"
    random_yaw: bool = False
    loop: str = "live"     # "live": the live hybrid loop; "abcd": release.ABCDRelease (pick and place checks, F2/F4)
    station_world: bool = False   # draw the stations' drop zones (Phase 3); off: the bare live world, as in Phase 2


def run_condition(cond: Condition, episodes: int, seed: int) -> dict:
    """Run the release loop (``cond.loop``) on ``cond``'s env; per episode: the record, a digest, the path and
    what the ABCD checks did.

    digest:     SHA-256 over the reset observation and every (action, observation) pair, in order, as raw bytes.
    path:       (ticks, 6) hand and cube positions in the frame the skills see, after every control tick.
    recoveries: pick recoveries and re-places with their reasons (``loop="abcd"``; empty for the live loop, which
                prints its own and is kept unmodified).
    """
    if cond.loop not in ("live", "abcd"):
        raise ValueError(f"{cond.name}: unknown loop {cond.loop!r}")
    from pickplace.config import load_config, project_path
    from pickplace.env_place import PickPlaceEnv

    from .env import StationPickPlaceEnv

    ev = live_evaluate()
    cfg = load_config()
    base = PickPlaceEnv if cond.env == "live" else StationPickPlaceEnv
    episodes_log: list[dict] = []

    class Recording(base):
        def reset(self, **kwargs):
            obs, info = super().reset(**kwargs)
            h = hashlib.sha256(obs.tobytes())
            episodes_log.append({"hash": h, "path": []})
            return obs, info

        def step(self, action):
            out = super().step(action)
            h = episodes_log[-1]["hash"]
            h.update(np.asarray(action).tobytes())
            h.update(out[0].tobytes())
            return out

    current = {}

    def make_env(cfg_, **kwargs):
        if cond.env == "live":
            env = Recording(cfg_, **kwargs)
        else:
            env = Recording(cfg_, station=cond.station, station_world=cond.station_world, **kwargs)
        current["env"] = env
        return env

    class Sampler:                      # stands in for the live FrameRecorder: same calls, records positions
        def __init__(self, client, enabled, stride=1):
            pass

        def __call__(self):
            env = current["env"]
            episodes_log[-1]["path"].append(np.r_[env.controller.ee_position(), env.scene.object_state().position])

        def save(self, *args, **kwargs):
            pass

    lift = str(project_path(ev.DEFAULT_MODELS["lift"]))
    t0 = time.time()
    if cond.loop == "live":
        ev.PickPlaceEnv, ev.FrameRecorder = make_env, Sampler
        with contextlib.redirect_stdout(io.StringIO()):      # the live evaluator prints per-episode notes
            records = ev.evaluate_place_hybrid(cfg, lift, cond.obs_source, episodes, seed, None, False,
                                               cond.random_yaw)
        recoveries = [[] for _ in range(episodes)]
    else:
        from .release import evaluate_release

        records = evaluate_release(cfg, make_env, ev._load_policy(cfg, lift), cond.obs_source, episodes, seed,
                                   cond.random_yaw, make_recorder=lambda env: Sampler(None, False))
        recoveries = [r["pick_recoveries"] + [f"re-place {x}" for x in r["replaces"]]
                      + ([f"gave up: {r['gave_up']}"] if r["gave_up"] else []) for r in records]
    if len(records) != episodes or len(episodes_log) != episodes:
        raise RuntimeError(f"{cond.name}: {len(records)} records, {len(episodes_log)} resets for {episodes} episodes")
    return {
        "condition": cond.name, "seed": seed, "episodes": episodes, "seconds": round(time.time() - t0, 1),
        "records": [{k: v for k, v in r.items() if k not in RECORD_SKIP} for r in records],
        "digests": [e["hash"].hexdigest() for e in episodes_log],
        "paths": [np.array(e["path"], float).reshape(-1, 6) for e in episodes_log],
        "recoveries": recoveries,
    }


def outcomes(run: dict) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in run["records"]:
        counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
    return counts


def recovery_counts(run: dict) -> dict[str, list[int]]:
    """Pick recoveries by reason, with the seeds they happened on (so none goes unseen)."""
    seen: dict[str, list[int]] = {}
    for i, reasons in enumerate(run["recoveries"]):
        for reason in reasons:
            seen.setdefault(reason, []).append(run["seed"] + i)
    return seen


def _same(a, b) -> bool:
    """Exact equality of two records (NaN equals NaN: the live records use NaN for 'not measured')."""
    if a.keys() != b.keys():
        return False
    for k in a:
        x, y = a[k], b[k]
        if isinstance(x, float) and isinstance(y, float):
            if not (x == y or (math.isnan(x) and math.isnan(y))):
                return False
        elif x != y:
            return False
    return True


def compare_identical(ref: dict, run: dict) -> dict:
    """E1: per episode, digests, records and paths bit for bit."""
    bad = []
    for i in range(ref["episodes"]):
        why = []
        if ref["digests"][i] != run["digests"][i]:
            why.append("observations/actions")
        if not _same(ref["records"][i], run["records"][i]):
            why.append("record")
        a, b = ref["paths"][i], run["paths"][i]
        if a.shape != b.shape or a.tobytes() != b.tobytes():
            why.append("path")
        if why:
            bad.append({"seed": ref["seed"] + i, "differs": why})
    return {"identical": ref["episodes"] - len(bad), "episodes": ref["episodes"], "mismatches": bad}


def compare_rotated(ref: dict, run: dict, tol: float = E2_PATH_TOL) -> dict:
    """E2: per seed, the same outcome (the gate); and how far the station-frame motion strays from the front's.

    Reported per seed: the largest tick-aligned hand and cube distances (sensitive to timing: one tick's shift
    in when a move converges shows up as centimetres), and the distance between the final cube positions in the
    station frame (where the cube was put down: insensitive to timing).
    """
    out_bad, over, cube_dev, hand_dev, final_dev, tick_diff = [], [], [], [], [], []
    for i in range(ref["episodes"]):
        seed = ref["seed"] + i
        if ref["records"][i]["outcome"] != run["records"][i]["outcome"]:
            out_bad.append({"seed": seed, "front": ref["records"][i]["outcome"], "here": run["records"][i]["outcome"]})
        a, b = ref["paths"][i], run["paths"][i]
        n = min(len(a), len(b))
        hand = float(np.max(np.linalg.norm(a[:n, :3] - b[:n, :3], axis=1))) if n else math.inf
        cube = float(np.max(np.linalg.norm(a[:n, 3:] - b[:n, 3:], axis=1))) if n else math.inf
        final = float(np.linalg.norm(a[-1, 3:5] - b[-1, 3:5])) if n else math.inf
        hand_dev.append(hand), cube_dev.append(cube), final_dev.append(final), tick_diff.append(abs(len(a) - len(b)))
        if len(a) != len(b) or max(hand, cube) > tol:
            over.append(seed)

    def stats(v, scale=1000.0):
        v = np.asarray(v, float) * scale
        return {"median": round(float(np.median(v)), 3), "p95": round(float(np.percentile(v, 95)), 3),
                "max": round(float(v.max()), 3)}

    return {"same_outcome": ref["episodes"] - len(out_bad), "episodes": ref["episodes"],
            "outcome_mismatches": out_bad, "seeds_over_path_tol": len(over), "path_tol_mm": tol * 1000,
            "hand_path_mm": stats(hand_dev), "cube_path_mm": stats(cube_dev),
            "final_cube_mm": stats(final_dev), "tick_count_diff": stats(tick_diff, 1.0)}


# -------------------------------------------------------------------- E2-free
def reachable_targets(n: int, seed: int, cfg, min_hand_z: float = 0.05) -> list[tuple[np.ndarray, float]]:
    """``n`` random hand targets (station frame) that the front arm reaches from home: positions uniform in the
    workspace box with the hand at least ``min_hand_z`` above the floor, wrist yaws in +-45 deg. Reachable: the
    live IK, started at home, puts the hand within 1 cm and 3 deg of the target (the E-IK rule)."""
    import pybullet as p

    from pickplace.kinematics import PandaController, orientation_error, top_down_orientation
    from pickplace.sim import ARM_JOINTS, Scene

    scene = Scene(cfg, coupled_fingers=True)
    try:
        live = PandaController(scene)
        rng = np.random.default_rng(seed)
        lo, hi = np.array(cfg.workspace.ee_low), np.array(cfg.workspace.ee_high)
        lo[2] = max(lo[2], min_hand_z)
        out = []
        while len(out) < n:
            pos, yaw = rng.uniform(lo, hi), float(rng.uniform(-math.pi / 4, math.pi / 4))
            for j, v in zip(ARM_JOINTS, cfg.robot.home_joints):
                p.resetJointState(scene.robot_id, j, v, physicsClientId=scene.client)
            q = live.solve_ik(pos, top_down_orientation(yaw), yaw)
            for j, v in zip(ARM_JOINTS, q):
                p.resetJointState(scene.robot_id, j, float(v), physicsClientId=scene.client)
            ee, orn = live.ee_pose()
            if np.linalg.norm(ee - pos) <= 0.01 and orientation_error(orn, top_down_orientation(yaw)) <= math.radians(3):
                out.append((pos, yaw))
        return out
    finally:
        scene.close()


def free_motion_equivalence(angles_deg, targets: int, seed: int, contact_free: bool, cfg=None,
                            goals: list | None = None, floor_contact: bool = False) -> dict:
    """The controller's own motion at each station vs the front, with no cube contact (diagnostic).

    ``targets`` reachable hand targets (``reachable_targets``). For each: back home, ``move_to`` the target, then
    ``move_linear`` straight up (the motions the skills use), recording the station-frame hand position after every
    control tick. Starting each target from home keeps one target's ending from carrying into the next. The cube
    is out of reach. PyBullet resolves contact friction along world-aligned axes, so any contact makes the physics
    direction-dependent (``docs/design.md``, D6). With ``contact_free`` (in this test's world only) the two
    contacts free motion meets are switched off: the live model's permanent ``panda_link7``-``panda_hand``
    self-contact, and robot-floor contact (a full-force ``move_to`` to a low, far target can overshoot and strike
    the floor with a fingertip: F3 in ``docs/failures.md``). Every tick counts the robot's remaining contacts, so a
    contact the test did not switch off shows up in ``contact_ticks`` instead of hiding in the deviation.

    ``goals`` replaces the random targets; ``floor_contact`` leaves robot-floor contact on (the F3 regression test).
    """
    import pybullet as p

    from pickplace.config import load_config
    from pickplace.sim import Scene

    from .adapters import FramedScene
    from .controller import StationController

    cfg = cfg or load_config()
    goals = reachable_targets(targets, seed, cfg) if goals is None else goals
    top = float(cfg.workspace.ee_high[2])

    def run(theta: float) -> tuple[np.ndarray, int, int]:
        scene = Scene(cfg, coupled_fingers=True)
        try:
            if contact_free:
                p.setCollisionFilterPair(scene.robot_id, scene.robot_id, WRIST_LINK, HAND_LINK, 0,
                                         physicsClientId=scene.client)
            if contact_free and not floor_contact:
                for link in range(-1, p.getNumJoints(scene.robot_id, physicsClientId=scene.client)):
                    p.setCollisionFilterPair(scene.robot_id, scene.plane_id, link, -1, 0,
                                             physicsClientId=scene.client)
            framed = FramedScene(scene, theta)
            framed.reset_robot()
            framed.place_object(np.array([-0.5, 0.0]), 0.0)            # behind the robot in every station frame
            ctl = StationController(framed, theta)
            path, missed, touching = [], 0, 0

            def rec():
                nonlocal touching
                path.append(ctl.ee_position())
                touching += bool(p.getContactPoints(bodyA=scene.robot_id, physicsClientId=scene.client))

            for target, yaw in goals:
                ctl.move_home(on_step=rec)
                missed += not ctl.move_to(target, yaw, on_step=rec)
                ctl.move_linear(np.r_[target[:2], top], yaw, on_step=rec)
            return np.array(path), missed, touching
        finally:
            scene.close()

    front, front_missed, front_touching = run(0.0)
    out = {"contact_free": contact_free, "targets": targets, "ticks": len(front),
           "front_unconverged": front_missed, "front_contact_ticks": front_touching, "stations": {}}
    for angle in angles_deg:
        path, missed, touching = run(math.radians(angle))
        n = min(len(path), len(front))
        dev = float(np.max(np.linalg.norm(path[:n] - front[:n], axis=1))) if n else math.inf
        out["stations"][f"{angle:g}"] = {"ticks": len(path), "unconverged": missed, "contact_ticks": touching,
                                         "max_hand_m": dev}
    return out


def free_motion_passed(result: dict) -> bool:
    """E2-free: contact-free in every run (front and stations), and every station within ``E2_PATH_TOL``."""
    return result["contact_free"] and result["front_contact_ticks"] == 0 and all(
        s["contact_ticks"] == 0 and s["ticks"] == result["ticks"] and s["max_hand_m"] <= E2_PATH_TOL
        for s in result["stations"].values())


WRIST_LINK, HAND_LINK = 6, 8         # panda_link7, panda_hand in pybullet_data's franka_panda/panda.urdf
