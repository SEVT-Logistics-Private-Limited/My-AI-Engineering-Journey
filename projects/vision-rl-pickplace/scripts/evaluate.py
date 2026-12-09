"""Evaluate a controller and optionally record a video.

    # Trained RL policy, object position from ground truth (as in training)
    python scripts/evaluate.py --controller rl --model models/sac_picklift.zip --episodes 50

    # Same policy, object position from the camera pipeline (perception gap)
    python scripts/evaluate.py --controller rl --model models/sac_picklift.zip --obs-source perception

    # Classical Vision + IK baseline, recording a GIF
    python scripts/evaluate.py --controller baseline --episodes 3 --video assets/baseline.gif
    python scripts/evaluate.py --controller rl --episodes 3 --video runs/policy.mp4

    # Pick-and-place (--task place): same controllers, plus out-of-distribution checks
    python scripts/evaluate.py --task place --controller baseline --episodes 100
    python scripts/evaluate.py --task place --controller rl --obs-source perception
    python scripts/evaluate.py --task place --controller rl --edge-goals --random-yaw
    python scripts/evaluate.py --task place --controller hybrid   # learned pick + scripted place
    python scripts/evaluate.py --task place --controller learned  # learned pick + learned place skill

Both controllers see the same seeded object placements, so their numbers are comparable.
Default seeds (30000+) are the held-out test set behind the published results (docs/results.md).
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import time
from pathlib import Path

import numpy as np

from pickplace.camera import RGBDCamera, render_presentation
from pickplace.config import load_config
from pickplace.env import PickLiftEnv
from pickplace.env_place import PickPlaceEnv
from pickplace.failures import format_breakdown, stage_of_outcome
from pickplace.pick_recovery import SupervisedPick, held_up
from pickplace.pick_recovery import drive
from pickplace.place_recovery import SupervisedEpisode
from pickplace.pipeline import Outcome, PickPipeline, PickPlacePipeline, PickPlaceResult, PickResult
from pickplace.sim import Scene
from pickplace.task import sample_place_goal
from pickplace.video import check_video_path, save_video


class FrameRecorder:
    """Collects every ``stride``-th frame from the showcase camera."""

    def __init__(self, client: int, enabled: bool, stride: int = 1):
        self.client, self.enabled, self.stride = client, enabled, stride
        self.frames: list[np.ndarray] = []
        self._tick = 0

    def __call__(self) -> None:
        if self.enabled and self._tick % self.stride == 0:
            self.frames.append(render_presentation(self.client))
        self._tick += 1

    def save(self, path: str, fps: int) -> None:
        if not self.frames:
            return
        save_video(self.frames, path, fps)
        print(f"saved {len(self.frames)} frames -> {path}")


def evaluate_rl(cfg, model_path: str, obs_source: str, episodes: int, seed: int, video: str | None) -> list[bool]:
    from stable_baselines3 import PPO, SAC  # lazy: the baseline needs no torch

    algo = SAC if cfg.rl.algorithm == "SAC" else PPO
    model = algo.load(model_path, device="cpu")
    env = PickLiftEnv(cfg, obs_source=obs_source)
    rec = FrameRecorder(env.scene.client, video is not None)
    results = []
    for ep in range(episodes):
        obs, info = env.reset(seed=seed + ep)
        rec()
        if cfg.rl.pick_recovery:
            run = SupervisedPick(env, lambda o: model.predict(o, deterministic=True)[0], lambda i: bool(i.get("is_success")),
                                 cfg.rl.max_episode_steps, rec).run(obs, info)
            obs, info, steps = run.obs, run.info, run.steps
            _report_recoveries(ep, run)
        else:
            done, steps = False, 0
            while not done:
                action, _ = model.predict(obs, deterministic=True)
                obs, _, terminated, truncated, info = env.step(action)
                rec()
                steps += 1
                done = terminated or truncated
        if video and info["is_success"]:
            for _ in range(8):  # brief hold so the lift is visible
                env.step(np.array([0, 0, 0, 1.0]))
                rec()
        results.append(bool(info["is_success"]))
        print(f"episode {ep:3d}: {'success' if info['is_success'] else 'fail':<8} steps={steps:3d} lift={info['lift']:.3f} m")
    if video:
        rec.save(video, fps=24)
    env.close()
    return results


def evaluate_baseline(cfg, episodes: int, seed: int, video: str | None) -> list[bool]:
    results, stages = [], []
    with Scene(cfg) as scene:
        rec = FrameRecorder(scene.client, video is not None)
        pipeline = PickPipeline(scene, RGBDCamera(cfg.camera, scene.client), on_step=rec)
        for ep in range(episodes):
            # Match the RL env's placement distribution for a fair comparison.
            rng = np.random.default_rng(seed + ep)
            scene.reset()
            scene.randomize_object(rng)
            scene.step(20)
            result = pipeline.run()
            results.append(result.success)
            stages.append(stage_of_outcome(result.outcome))
            print(f"episode {ep:3d}: {result.outcome.value:<16} lift={result.lift_height:.3f} m")
        if video:
            rec.save(video, fps=24)
    print(f"\nfailures by stage: {format_breakdown(stages)}")
    return results


# ---------------------------------------------------------------- pick-and-place
DEFAULT_MODELS = {"lift": "models/sac_picklift.zip", "place": "models/sac_pickplace.zip",
                  "place_skill": "models/sac_place_skill.zip"}


def _place_record(ep: int, outcome: str, info: dict, seconds: float, steps: int | None = None) -> dict:
    rec = {"episode": ep, "outcome": outcome, "seconds": seconds, "steps": steps, **info}
    cam = rec.get("camera_error", float("nan"))
    print(f"episode {ep:3d}: {outcome:<18} goal_err={1000 * rec['distance_to_goal']:6.1f} mm  "
          f"moved={100 * rec['distance_moved']:5.1f} cm  tilt={np.rad2deg(rec['tilt']):4.1f} deg"
          + (f"  steps={steps:3d}" if steps is not None else "")
          + (f"  camera_err={1000 * cam:.1f} mm" if np.isfinite(cam) else ""))
    return rec


def evaluate_place_rl(cfg, model_path: str, obs_source: str, episodes: int, seed: int, video: str | None,
                      edge_goals: bool, random_yaw: bool) -> list[dict]:
    from stable_baselines3 import PPO, SAC  # lazy: the baseline needs no torch

    algo = SAC if cfg.rl.algorithm == "SAC" else PPO
    model = algo.load(model_path, device="cpu")
    env = PickPlaceEnv(cfg, obs_source=obs_source, edge_goals=edge_goals,
                       object_yaw_range=cfg.object.yaw_range if random_yaw else None)
    rec = FrameRecorder(env.scene.client, video is not None)
    records = []
    for ep in range(episodes):
        t0 = time.time()
        obs, info = env.reset(seed=seed + ep)
        rec()
        done, steps = False, 0
        while not done:
            action, _ = model.predict(obs, deterministic=True)
            obs, _, terminated, truncated, info = env.step(action)
            rec()
            steps += 1
            done = terminated or truncated
        if video and info["is_success"]:
            for _ in range(12):  # brief pause on the placed cube, hand moving away
                env.step(np.array([0, 0, 1.0, -1.0]))
                rec()
        keep = ("distance_to_goal", "distance_moved", "tilt")
        records.append(_place_record(ep, info["outcome"], {k: info[k] for k in keep}, time.time() - t0, steps))
    if video:
        rec.save(video, fps=24)
    env.close()
    return records


POLICY_RUNTIME = "sb3"     # --policy-runtime: "numpy" runs the .npz copies the live demo loads (agent.MlpActor)


class _NumpyPolicy:
    """``agent.MlpActor`` behind SB3's ``predict``, so every controller here runs either runtime unchanged."""

    def __init__(self, actor):
        self.actor = actor

    def predict(self, obs, deterministic: bool = True):
        return self.actor(np.asarray(obs)), None


def _load_policy(cfg, path: str):
    if POLICY_RUNTIME == "numpy":
        from pickplace.agent import MlpActor

        return _NumpyPolicy(MlpActor.load(str(Path(path).with_suffix(".npz"))))
    from stable_baselines3 import PPO, SAC  # lazy: the baseline needs no torch

    return (SAC if cfg.rl.algorithm == "SAC" else PPO).load(path, device="cpu")


def act(model):
    """A loaded policy as a function of the observation (deterministic), for the supervisors."""
    return lambda obs: model.predict(obs, deterministic=True)[0]


def _report_recoveries(ep, run) -> None:
    """rl.pick_recovery: say what the supervisor did, so a recovered pick is visible, never silent."""
    if run.recoveries or run.gave_up:
        where = f"episode {ep:3d} " if ep is not None else ""
        print(f"  {where}pick recovered from: {', '.join(run.recoveries) or '-'}"
              + (f"; gave up: {run.gave_up}" if run.gave_up else ""))


def _learned_pick(env, model, obs, info, rec, max_steps: int):
    """Run the pick-and-lift policy on its 10-value observation until the cube is lifted."""
    if env.cfg.rl.pick_recovery:
        run = SupervisedPick(env, lambda o: model.predict(o, deterministic=True)[0], held_up(env),
                             max_steps, rec).run(obs, info)
        _report_recoveries(None, run)
        return run.obs, run.info, run.steps
    steps = 0
    while not info["lifted"] and steps < max_steps:
        action, _ = model.predict(obs[:10], deterministic=True)
        obs, _, _, _, info = env.step(action)
        rec()
        steps += 1
    return obs, info, steps


def evaluate_place_learned(cfg, lift_model_path: str, place_model_path: str, obs_source: str, episodes: int,
                           seed: int, video: str | None, edge_goals: bool, random_yaw: bool) -> list[dict]:
    """Two learned skills chained: the pick-and-lift policy picks, the place-skill policy places.

    The hand-over happens when the cube is lifted, the state the place skill was trained
    to start from (``train_rl.py --task place-skill``). The env uses the skill's drop
    height, as in its training; the success rule is unchanged.
    """
    pick, place = _load_policy(cfg, lift_model_path), _load_policy(cfg, place_model_path)
    env = PickPlaceEnv(cfg, obs_source=obs_source, edge_goals=edge_goals,
                       object_yaw_range=cfg.object.yaw_range if random_yaw else None,
                       drop_height=cfg.place.rl.skill.drop_height)
    rec = FrameRecorder(env.scene.client, video is not None)
    keep = ("distance_to_goal", "distance_moved", "tilt")
    records = []
    for ep in range(episodes):
        t0 = time.time()
        obs, info = env.reset(seed=seed + ep)
        rec()
        if not cfg.rl.place_recovery:
            obs, info, steps = _learned_pick(env, pick, obs, info, rec, cfg.rl.max_episode_steps)
            if not info["lifted"]:
                records.append(_place_record(ep, "pick_failed", {k: info[k] for k in keep}, time.time() - t0, steps))
                continue
        if cfg.rl.place_recovery:                   # both supervisors, exactly as the live AI runs them
            episode = SupervisedEpisode(env, act(pick), act(place), cfg.rl.max_episode_steps,
                                        cfg.place.rl.max_episode_steps)
            outcome = drive(env, episode.steps(obs, info), rec)
            for note in episode.notes():
                print(f"  episode {ep:3d} {note}")
            info, steps = episode.info, episode.steps_taken
            if outcome == "pick_failed":
                records.append(_place_record(ep, "pick_failed", {k: info[k] for k in keep}, time.time() - t0, steps))
                continue
        done = cfg.rl.place_recovery
        while not done:
            action, _ = place.predict(obs, deterministic=True)
            obs, _, terminated, truncated, info = env.step(action)
            rec()
            steps += 1
            done = terminated or truncated
        if video and info["is_success"]:
            for _ in range(12):  # brief pause on the placed cube, hand moving away
                env.step(np.array([0, 0, 1.0, -1.0]))
                rec()
        records.append(_place_record(ep, info["outcome"], {k: info[k] for k in keep}, time.time() - t0, steps))
    if video:
        rec.save(video, fps=24)
    env.close()
    return records


def evaluate_place_hybrid(cfg, lift_model_path: str, obs_source: str, episodes: int, seed: int,
                          video: str | None, edge_goals: bool, random_yaw: bool) -> list[dict]:
    """Modular controller: the pick-and-lift policy picks, the scripted pipeline places.

    The policy acts on the first 10 observation values (exactly its training
    observation) until the cube is lifted, then ``PickPlacePipeline.place`` takes
    over from that hold. Same env, seeds and success rule as the other controllers.
    """
    model = _load_policy(cfg, lift_model_path)
    env = PickPlaceEnv(cfg, obs_source=obs_source, edge_goals=edge_goals,
                       object_yaw_range=cfg.object.yaw_range if random_yaw else None)
    rec = FrameRecorder(env.scene.client, video is not None)
    placer = PickPlacePipeline(env.scene, env.camera, on_step=rec, controller=env.controller)
    records = []
    for ep in range(episodes):
        t0 = time.time()
        obs, info = env.reset(seed=seed + ep)
        rec()
        obs, info, steps = _learned_pick(env, model, obs, info, rec, cfg.rl.max_episode_steps)
        if not info["lifted"]:
            keep = ("distance_to_goal", "distance_moved", "tilt")
            records.append(_place_record(ep, "pick_failed", {k: info[k] for k in keep}, time.time() - t0, steps))
            continue
        result = PickPlaceResult(Outcome.SUCCESS, PickResult(Outcome.SUCCESS), info["goal"][:2], info["pick_xy"])
        r = placer.place(info["goal"][:2], result, yaw=env.wrist_yaw)      # carry at the yaw it picked with
        out = {"distance_to_goal": r.distance_to_goal, "distance_moved": r.distance_moved,
               "tilt": r.tilt, "camera_error": r.camera_error, "camera_goal_error": r.camera_goal_error}
        records.append(_place_record(ep, r.outcome.value, out, time.time() - t0, steps))
    if video:
        rec.save(video, fps=24)
    env.close()
    return records


def evaluate_place_baseline(cfg, episodes: int, seed: int, video: str | None, edge_goals: bool) -> list[dict]:
    records = []
    with Scene(cfg, coupled_fingers=True) as scene:
        rec = FrameRecorder(scene.client, video is not None)
        pipeline = PickPlacePipeline(scene, RGBDCamera(cfg.camera, scene.client), on_step=rec)
        for ep in range(episodes):
            t0 = time.time()
            # Same draws, in the same order, as PickPlaceEnv.reset: same pick and place spots per seed.
            rng = np.random.default_rng(seed + ep)
            scene.reset()
            state = scene.randomize_object(rng)
            goal = sample_place_goal(rng, state.position[:2], cfg, edge_goals=edge_goals)
            scene.add_goal_marker(goal)
            scene.step(20)
            r = pipeline.run(goal)
            info = {"distance_to_goal": r.distance_to_goal, "distance_moved": r.distance_moved,
                    "tilt": r.tilt, "camera_error": r.camera_error, "camera_goal_error": r.camera_goal_error}
            records.append(_place_record(ep, r.outcome.value, info, time.time() - t0))
        if video:
            rec.save(video, fps=24)
    return records


def summarize_place(records: list[dict]) -> None:
    n = len(records)
    ok = [r for r in records if r["outcome"] == "success"]
    print(f"\noutcomes ({n} episodes):")
    for outcome, count in collections.Counter(r["outcome"] for r in records).most_common():
        print(f"  {outcome:<18} {count:4d}  ({100 * count / n:.0f}%)")
    print(f"failures by stage: {format_breakdown([stage_of_outcome(r['outcome']) for r in records])}")

    def stat(key: str, scale: float, unit: str, rows: list[dict]) -> str:
        vals = np.array([r[key] for r in rows], float)
        vals = vals[np.isfinite(vals)] * scale
        if vals.size == 0:
            return "-"
        return f"mean {vals.mean():.1f} {unit} · median {np.median(vals):.1f} · max {vals.max():.1f}"

    rows = ok or records
    print(f"metrics over {'successful' if ok else 'all'} episodes:")
    print(f"  distance to goal      {stat('distance_to_goal', 1000, 'mm', rows)}")
    print(f"  distance moved        {stat('distance_moved', 100, 'cm', rows)}")
    print(f"  tilt                  {stat('tilt', float(np.rad2deg(1)), 'deg', rows)}")
    if any(np.isfinite(r.get("camera_error", np.nan)) for r in rows):
        print(f"  camera vs true        {stat('camera_error', 1000, 'mm', rows)}")
        print(f"  camera vs goal        {stat('camera_goal_error', 1000, 'mm', rows)}")
    print(f"  time per episode      {stat('seconds', 1, 's', records)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--task", choices=("lift", "place"), default="lift")
    parser.add_argument("--controller", choices=("rl", "baseline", "hybrid", "learned"), default="rl",
                        help="place only: hybrid = the pick-and-lift policy picks and the scripted pipeline "
                             "places; learned = the pick-and-lift policy picks and the place-skill policy places")
    parser.add_argument("--model", default=None,
                        help="policy file (default: models/sac_picklift.zip, or models/sac_pickplace.zip for --task place)")
    parser.add_argument("--obs-source", choices=("ground_truth", "perception"), default="ground_truth")
    parser.add_argument("--config", default=None)
    parser.add_argument("--episodes", type=int, default=20)
    # Seeds 30000+ are the test set: never used for training, checkpoint selection
    # or debugging (10000+ and 20000+ served as development sets).
    parser.add_argument("--seed", type=int, default=30_000, help="first evaluation seed")
    parser.add_argument("--video", default=None, help="output .gif or .mp4")
    parser.add_argument("--min-success", type=float, default=None,
                        help="exit non-zero if the success rate (0-1) is below this; used as a CI regression gate")
    parser.add_argument("--lift-model", default=DEFAULT_MODELS["lift"], help="hybrid, learned: the picking policy")
    parser.add_argument("--place-model", default=DEFAULT_MODELS["place_skill"], help="learned: the place-skill policy")
    parser.add_argument("--edge-goals", action="store_true",
                        help="place only: goals near the edge of the goal region (out of distribution)")
    parser.add_argument("--random-yaw", action="store_true",
                        help="place, rl only: random cube yaw from object.yaw_range (out of distribution)")
    parser.add_argument("--align-wrist", action=argparse.BooleanOptionalAction, default=None,
                        help="turn the hand to the cube's yaw before grasping (rl.align_wrist; default: as configured)")
    parser.add_argument("--pick-recovery", action=argparse.BooleanOptionalAction, default=None,
                        help="supervise the learned pick: recover from a missed grasp or a stall "
                             "(rl.pick_recovery; default: as configured)")
    parser.add_argument("--place-recovery", action=argparse.BooleanOptionalAction, default=None,
                        help="learned: guard the place skill (open only low, rise straight up) and place a missed "
                             "cube again (rl.place_recovery; default: as configured)")
    parser.add_argument("--policy-runtime", choices=("sb3", "numpy"), default="sb3",
                        help="sb3: the .zip checkpoints; numpy: their .npz copies, which the live demo runs")
    parser.add_argument("--occlusion-check", choices=("largest_blob", "expected_blob"), default=None,
                        help="how the camera's estimator tells a partly hidden cube from a whole one "
                             "(perception.occlusion_check; default: as configured)")
    args = parser.parse_args()
    if args.task == "lift" and (args.edge_goals or args.random_yaw or args.controller in ("hybrid", "learned")):
        parser.error("--edge-goals, --random-yaw and --controller hybrid/learned need --task place")
    args.model = args.model or DEFAULT_MODELS[args.task]
    if args.min_success is not None and not 0.0 <= args.min_success <= 1.0:
        parser.error("--min-success must be between 0 and 1")
    if args.video is not None:
        try:
            check_video_path(args.video)
        except ValueError as exc:
            parser.error(str(exc))

    global POLICY_RUNTIME
    POLICY_RUNTIME = args.policy_runtime
    print(f"policy runtime {POLICY_RUNTIME}")
    cfg = load_config(args.config)
    if args.pick_recovery is not None:
        cfg = cfg.replace(rl=dataclasses.replace(cfg.rl, pick_recovery=args.pick_recovery))
    print(f"pick recovery {'on' if cfg.rl.pick_recovery else 'off'}")
    if args.place_recovery is not None:
        cfg = cfg.replace(rl=dataclasses.replace(cfg.rl, place_recovery=args.place_recovery))
    print(f"place recovery {'on' if cfg.rl.place_recovery else 'off'}")
    if args.align_wrist is not None:
        cfg = cfg.replace(rl=dataclasses.replace(cfg.rl, align_wrist=args.align_wrist))
    print(f"wrist alignment {'on' if cfg.rl.align_wrist else 'off'}")
    if args.occlusion_check is not None:
        cfg = cfg.replace(perception=dataclasses.replace(cfg.perception, occlusion_check=args.occlusion_check))
    print(f"occlusion check {cfg.perception.occlusion_check}")
    start = time.time()
    if args.controller == "rl" and not Path(args.model).is_file():
        raise SystemExit(f"model not found: {args.model} (train one with scripts/train_rl.py --task {args.task})")
    if args.controller in ("hybrid", "learned") and not Path(args.lift_model).is_file():
        raise SystemExit(f"model not found: {args.lift_model} (train one with scripts/train_rl.py)")
    if args.controller == "learned" and not Path(args.place_model).is_file():
        raise SystemExit(f"model not found: {args.place_model} (train one with scripts/train_rl.py --task place-skill)")
    if args.task == "place":
        if args.controller == "rl":
            records = evaluate_place_rl(cfg, args.model, args.obs_source, args.episodes, args.seed, args.video,
                                        args.edge_goals, args.random_yaw)
            label = f"place rl[{args.obs_source}]"
        elif args.controller == "hybrid":
            records = evaluate_place_hybrid(cfg, args.lift_model, args.obs_source, args.episodes, args.seed,
                                            args.video, args.edge_goals, args.random_yaw)
            label = f"place hybrid[{args.obs_source}]"
        elif args.controller == "learned":
            records = evaluate_place_learned(cfg, args.lift_model, args.place_model, args.obs_source, args.episodes,
                                             args.seed, args.video, args.edge_goals, args.random_yaw)
            label = f"place learned[{args.obs_source}]"
        else:
            records = evaluate_place_baseline(cfg, args.episodes, args.seed, args.video, args.edge_goals)
            label = "place baseline[perception]"
        summarize_place(records)
        results = [r["outcome"] == "success" for r in records]
    elif args.controller == "rl":
        results = evaluate_rl(cfg, args.model, args.obs_source, args.episodes, args.seed, args.video)
        label = f"rl[{args.obs_source}]"
    else:
        results = evaluate_baseline(cfg, args.episodes, args.seed, args.video)
        label = "baseline[perception]"
    if args.task == "lift" and args.controller == "rl":     # the policy's only failure: it did not lift the cube
        print(f"\nfailures by stage: {format_breakdown([None if ok else 'grasp' for ok in results])}")
    rate = float(np.mean(results))
    print(f"\n{label}: success {sum(results)}/{len(results)} ({100 * rate:.1f}%) in {time.time() - start:.1f} s")
    if args.min_success is not None and rate < args.min_success:
        raise SystemExit(f"FAIL: success rate {rate:.2f} is below the required {args.min_success:.2f}")


if __name__ == "__main__":
    main()
