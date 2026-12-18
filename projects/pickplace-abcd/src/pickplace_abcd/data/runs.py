"""Record and replay whole commands (Stage 2.2 / 2.4): the glue between the executor, the recorder and the writer.

``Station`` sessions run exactly as in the gates (camera mode, release switches on, block at any yaw, rule
planner in process). A recorded episode keeps what a replay needs to rebuild its start: the seed and the start
station (``ABCDExecutor.new_session`` is deterministic in both).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import schema
from .recorder import Episode, Recorder, observe_state, state_digest
from .tap import load_log, replay
from .writer import REPLAY_PATH, read_episode, read_jsonl


@dataclass
class Rig:
    """One simulation, its executor, and a recorder that is off until ``begin``."""
    env: Any
    executor: Any
    recorder: Recorder

    def close(self) -> None:
        self.env.close()


def load_lift():
    from pickplace.config import load_config, project_path

    from ..equivalence import live_evaluate

    cfg = load_config()
    if not (cfg.rl.pick_recovery and cfg.rl.align_wrist and cfg.perception.occlusion_check):
        raise RuntimeError("the release switches (pick_recovery, align_wrist, occlusion_check) must be on")
    ev = live_evaluate()
    return cfg, ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))


def make_rig(cameras: bool = True, lift=None) -> Rig:
    from ..env import StationPickPlaceEnv
    from ..executor import ABCDExecutor
    from ..planning.client import PlannerClient

    cfg, model = load_lift() if lift is None else lift
    env = StationPickPlaceEnv(cfg, station="STATION_A", obs_source="perception", object_yaw_range=cfg.object.yaw_range)
    rec = Recorder(env.scene.world, cameras=cameras)
    return Rig(env, ABCDExecutor(env, model, PlannerClient(None)), rec)


def command_meta(res, seed: int, start: str) -> dict[str, Any]:
    chain = res.chain or {}
    return {"seed": int(seed), "start_station": start, "instruction": res.instruction,
            "destination": res.destination, "outcome": res.outcome, "phase": res.phase, "reason": res.reason,
            "answer_source": res.answer_source, "pick_recoveries": chain.get("pick_recoveries"),
            "source": "scripted_expert"}


def run_plain(rig: Rig, seed: int, start: str, instruction: str) -> tuple[Any, str]:
    """One command without recording: the result and the final physics-state digest."""
    rig.executor.new_session(seed, start)
    res = rig.executor.command(instruction, seed)
    return res, state_digest(rig.env.scene.world)


def run_recorded(rig: Rig, seed: int, start: str, instruction: str) -> tuple[Any, Episode]:
    rig.executor.new_session(seed, start)
    rig.recorder.begin(instruction)
    try:
        res = rig.executor.command(instruction, seed)
    except BaseException:
        rig.recorder.end()
        raise
    return res, rig.recorder.end(command_meta(res, seed, start))


def run_takeover(rig: Rig, seed: int, start: str, instruction: str, jump_to: str,
                 operator=None) -> tuple[Any, Episode, dict[str, Any]]:
    """One fault-injected command with takeover: the block jumps to ``jump_to`` when the arm first moves, the
    robot stops safely, the operator (default ``scripted_operator(seed)``) drives and hands back, the robot
    tries again. Returns the ``TakeoverResult``, the recorded episode and the injection record."""
    from .takeover import TakeoverSwitch, inject_on_first_motion, scripted_operator

    rig.executor.new_session(seed, start)
    rig.recorder.begin(instruction)
    try:
        inj = inject_on_first_motion(rig.recorder, rig.env, jump_to, seed)
        out = TakeoverSwitch(rig.env, rig.executor, rig.recorder).run(
            instruction, seed, operator if operator is not None else scripted_operator(seed))
    except BaseException:
        rig.recorder.end()
        raise
    ops = [{k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in o.items()}
           for o in out.operator]
    meta = {"seed": int(seed), "start_station": start, "instruction": instruction, "outcome": out.outcome,
            "attempts": out.attempts, "operator": ops, "injection": dict(inj), "source": "takeover_scripted"}
    return out, rig.recorder.end(meta), inj


def replay_episode(root: str | Path, index: int, rig: Rig) -> dict[str, Any]:
    """Rebuild the episode's start, replay its command log, and compare every frame's ``observation.state`` and
    the final physics state with what was recorded. ``ok`` only if all are bit-identical."""
    root = Path(root)
    meta = next(e for e in read_jsonl(root / "meta" / "episodes.jsonl") if e["episode_index"] == index)
    cols = read_episode(root, index)
    log = load_log(root / REPLAY_PATH.format(episode_chunk=index // schema.CHUNK_SIZE, episode_index=index))
    rig.executor.new_session(meta["seed"], meta["start_station"])
    world = rig.env.scene.world
    mismatched: list[int] = []

    def check(k: int) -> None:
        if k >= len(cols["observation.state"]) or not np.array_equal(observe_state(world),
                                                                       cols["observation.state"][k]):
            mismatched.append(k)

    frames = replay(log, world.client, check)
    final_ok = state_digest(world) == meta["final_state_sha256"]
    return {"episode": index, "frames": frames, "expected_frames": meta["length"], "mismatched": len(mismatched),
            "first_mismatch": mismatched[0] if mismatched else None, "final_state": final_ok,
            "ok": frames == meta["length"] and not mismatched and final_ok}
