import dataclasses

import numpy as np
import pytest

import json
from pathlib import Path

from pickplace.task import rotation_matrix
from pickplace.teleop import (
    VISUAL_LINKS, Command, Event, OperatorView, PickPlaceSim, ScriptedInput, StepResult, TeleopSession, TeleopState,
    egl_available, make_sim, resolve_renderer, scene_description, to_action,
)

WEB = Path(__file__).resolve().parents[1] / "web"

SPEEDS = [0.33, 0.66, 1.0]


def test_single_controls_map_to_robot_frame_directions():
    st = TeleopState(speed=2)
    np.testing.assert_allclose(to_action({"forward"}, st, SPEEDS), [1, 0, 0, -1])
    np.testing.assert_allclose(to_action({"left"}, st, SPEEDS), [0, 1, 0, -1])
    np.testing.assert_allclose(to_action({"down"}, st, SPEEDS), [0, 0, -1, -1])
    np.testing.assert_allclose(to_action(set(), st, SPEEDS), [0, 0, 0, -1])


def test_diagonals_are_normalised_and_opposites_cancel():
    st = TeleopState(speed=2)
    a = to_action({"forward", "left"}, st, SPEEDS)
    assert np.linalg.norm(a[:3]) == pytest.approx(1.0)
    np.testing.assert_allclose(a[:2], [1 / np.sqrt(2)] * 2)
    np.testing.assert_allclose(to_action({"forward", "back"}, st, SPEEDS)[:3], [0, 0, 0])


@pytest.mark.parametrize("level", [0, 1, 2])
def test_speed_levels_scale_the_motion(level):
    a = to_action({"right"}, TeleopState(speed=level), SPEEDS)
    np.testing.assert_allclose(a[:3], [0, -SPEEDS[level], 0])


def test_gripper_is_a_latch_not_a_held_key():
    assert to_action(set(), TeleopState(gripper_closed=True), SPEEDS)[3] == 1.0
    assert to_action(set(), TeleopState(gripper_closed=False), SPEEDS)[3] == -1.0


def test_controls_follow_the_operator_camera():
    st = TeleopState(speed=2)
    yaw = np.pi / 2                                       # camera looking along the robot's +y
    np.testing.assert_allclose(to_action({"forward"}, st, SPEEDS, yaw)[:3], [0, 1, 0], atol=1e-12)
    np.testing.assert_allclose(to_action({"left"}, st, SPEEDS, yaw)[:3], [-1, 0, 0], atol=1e-12)
    np.testing.assert_allclose(to_action({"up"}, st, SPEEDS, yaw)[:3], [0, 0, 1], atol=1e-12)
    a = to_action({"forward", "left", "up"}, st, SPEEDS, 0.7)
    assert np.linalg.norm(a[:3]) == pytest.approx(1.0)    # turning never changes the speed


def test_operator_view_heading_and_frame(cfg):
    view = OperatorView.from_config(cfg.teleop)
    eye, target = np.array(cfg.teleop.view_eye), np.array(cfg.teleop.view_target)
    assert np.cos(view.yaw) == pytest.approx((target - eye)[0] / np.hypot(*(target - eye)[:2]))
    sim = PickPlaceSim(cfg)
    try:
        sim.reset(seed=0)
        frame = sim.render_frame(64, 48)
        assert frame.shape == (48, 64, 3) and frame.dtype == np.uint8 and frame.std() > 5
        assert sim.view_yaw == view.yaw
    finally:
        sim.close()


def _with_renderer(cfg, renderer):
    return cfg.replace(teleop=dataclasses.replace(cfg.teleop, renderer=renderer))


def test_renderer_choice_and_fallback(cfg):
    assert resolve_renderer("tiny") == "tiny" and resolve_renderer("egl") == "egl"
    assert resolve_renderer("auto") == ("egl" if egl_available() else "tiny")
    with pytest.raises(ValueError):
        resolve_renderer("vulkan")
    frames = {}
    for renderer in ("tiny", "egl") if egl_available() else ("tiny",):
        sim = PickPlaceSim(_with_renderer(cfg, renderer))
        try:
            sim.reset(seed=0)
            assert sim.renderer == renderer
            frames[renderer] = sim.render_frame(96, 72).astype(float)
            assert frames[renderer].std() > 5                          # a picture, not a blank background
        finally:
            sim.close()
    if len(frames) == 2:                                              # same scene, same camera
        assert np.abs(frames["egl"] - frames["tiny"]).mean() < 25


def test_status_reports_positions_and_when_a_release_would_count(cfg):
    sim = PickPlaceSim(_with_renderer(cfg, "tiny"))
    try:
        sim.reset(seed=0)
        st = sim.status()
        assert len(st["ee"]) == len(st["cube"]) == len(st["goal"]) == 3
        assert not st["held"] and not st["release_ok"]
        assert st["height"] == pytest.approx(st["ee"][2], abs=1e-3)      # nothing held: the gripper's height
    finally:
        sim.close()


def test_poses_for_the_3d_view_match_the_simulation(cfg):
    sim = PickPlaceSim(_with_renderer(cfg, "tiny"))
    try:
        sim.reset(seed=0)
        poses, st = sim.poses(), sim.status()
        assert len(poses["links"]) == len(VISUAL_LINKS) and all(len(pose) == 7 for pose in poses["links"])
        assert poses["links"][0] == [0, 0, 0, 0, 0, 0, 1]                  # the base: config robot.base_position
        for pose in [*poses["links"], poses["cube_pose"]]:
            assert np.linalg.norm(pose[3:]) == pytest.approx(1.0, abs=1e-3)    # unit quaternions
        hand = np.array(poses["links"][VISUAL_LINKS.index("panda_hand")])
        grasp = hand[:3] + rotation_matrix(hand[3:]) @ np.array([0, 0, 0.105])   # panda_grasptarget, per the URDF
        np.testing.assert_allclose(grasp, st["ee"], atol=1.5e-3)               # the controller's end-effector
        np.testing.assert_allclose(poses["cube_pose"][:3], st["cube"], atol=1.5e-3)
    finally:
        sim.close()


def test_scene_description_matches_the_config_and_the_model(cfg):
    scene = scene_description(cfg, "place")
    json.dumps(scene)                                                        # sent as JSON, once per connection
    assert scene["links"] == list(VISUAL_LINKS) and (WEB / scene["model"]).is_file()
    assert scene["cube"]["size"] == cfg.object.size and scene["goal"]["radius"] == cfg.place.goal_tolerance
    assert scene["camera"]["eye"] == list(cfg.teleop.view_eye) and scene["camera"]["fov_deg"] == cfg.teleop.view_fov_deg
    assert scene["period_s"] == pytest.approx(cfg.sim.time_step * cfg.sim.control_substeps)
    assert scene_description(cfg, "lift")["goal"] is None


def test_unknown_control_rejected():
    with pytest.raises(ValueError, match="unknown control"):
        to_action({"jump"}, TeleopState(), SPEEDS)


class FakeSim:
    """Counts steps; ends the episode on demand."""

    view_yaw = 0.0

    def __init__(self, end_after: int | None = None):
        self.end_after, self.steps, self.resets, self.actions = end_after, 0, 0, []

    def reset(self, seed=None):
        self.resets += 1
        self.steps = 0
        return {}

    def step(self, action):
        self.actions.append(np.asarray(action))
        self.steps += 1
        done = self.end_after is not None and self.steps >= self.end_after
        return StepResult(np.zeros(3), done, self.steps >= 200, {"outcome": "success" if done else "not_lifted"})

    def render_frame(self, w, h):
        return np.zeros((h, w, 3), np.uint8)

    def status(self):
        return {"lifted": False, "dist_to_goal": 0.1, "limit_hit": False}

    def close(self):
        pass


def _session(cfg, sim, commands, **kw):
    return TeleopSession(sim, ScriptedInput(commands), cfg.teleop, period_s=1 / 24, seed=0, **kw)


def test_events_toggle_gripper_change_speed_and_pause(cfg):
    sim = FakeSim()
    s = _session(cfg, sim, [Command(events=(Event("toggle_gripper"),)), Command(events=(Event("speed", 2),)),
                            Command(held=frozenset({"up"}), events=(Event("pause"),)), Command(held=frozenset({"up"}))])
    assert s.tick().state["gripper"] == "closed"
    assert s.tick().state["speed"] == 3
    paused = s.tick()
    assert not paused.stepped and paused.state["paused"]          # paused: no step, held keys ignored
    assert not s.tick().stepped
    assert sim.steps == 2


def test_speed_event_is_clipped_to_the_available_levels(cfg):
    s = _session(cfg, FakeSim(), [Command(events=(Event("speed", 9),))])
    assert s.tick().state["speed"] == len(cfg.teleop.speeds)


def test_time_limit_is_ignored_for_humans(cfg):
    sim = FakeSim()
    s = _session(cfg, sim, lambda: Command(held=frozenset({"forward"})))
    for _ in range(250):                       # the env truncates at 200 steps; humans keep going
        res = s.tick()
    assert res.stepped and not s.ended and s.steps == 250


def test_episode_end_reports_outcome_then_auto_resets(cfg):
    sim = FakeSim(end_after=5)
    s = _session(cfg, sim, lambda: Command())
    ends = [r.episode_end for r in (s.tick() for _ in range(5)) if r.episode_end]
    assert ends == [{"outcome": "SUCCESS", "seconds": round(5 / 24, 2), "episode": 1, "driver": "human"}]
    assert s.ended
    auto = int(round(cfg.teleop.auto_reset_s * 24))
    for _ in range(auto):
        assert not s.tick().stepped                # waiting: the result stays on screen
    assert not s.ended and s.episode == 2 and sim.resets == 2


def test_workspace_limit_is_not_reported_once_the_episode_ends(cfg):
    sim = FakeSim(end_after=3)
    sim.status = lambda: {"lifted": False, "dist_to_goal": 0.0, "limit_hit": True}   # resting on the floor bound
    s = _session(cfg, sim, lambda: Command())
    live = [s.tick() for _ in range(2)]
    assert all(r.state["limit_hit"] for r in live)
    assert s.tick().episode_end and s.ended
    assert not s.tick().state["limit_hit"]          # the result is on screen: no warning under it


def test_reset_event_starts_a_new_episode(cfg):
    sim = FakeSim()
    s = _session(cfg, sim, [Command(held=frozenset({"up"})), Command(events=(Event("reset"),))])
    s.tick()
    res = s.tick()
    assert not res.stepped and s.episode == 2 and s.steps == 0 and sim.resets == 2


def test_make_sim_rejects_unknown_task(cfg):
    with pytest.raises(ValueError, match="unknown task"):
        make_sim("juggle", cfg)


class Pilot:
    """Drives the arm with control names only, as a person at a keyboard would, reading what they see."""

    def __init__(self, sim: PickPlaceSim):
        self.sim, self.phase, self.wait = sim, "approach", 0

    def _towards(self, err, thr=0.006):
        c, s = np.cos(self.sim.view_yaw), np.sin(self.sim.view_yaw)
        err = [c * err[0] + s * err[1], -s * err[0] + c * err[1], err[2]]   # as seen through the camera
        held = set()
        for axis, (pos, neg) in enumerate((("forward", "back"), ("left", "right"), ("up", "down"))):
            if err[axis] > thr:
                held.add(pos)
            elif err[axis] < -thr:
                held.add(neg)
        return held

    def __call__(self) -> Command:
        env = self.sim.env
        ee, obj = env.controller.ee_position(), env.scene.object_state().position
        goal = env._goal
        events = []
        if self.phase == "approach":
            err = np.r_[obj[:2] - ee[:2], obj[2] + 0.06 - ee[2]]
            if np.linalg.norm(err[:2]) < 0.008:
                self.phase = "descend"
        elif self.phase == "descend":
            err = obj - ee
            if abs(err[2]) < 0.008:
                self.phase, self.wait, err = "grasp", 8, np.zeros(3)
                events.append(Event("toggle_gripper"))
        elif self.phase == "grasp":
            err = np.zeros(3)
            self.wait -= 1
            if self.wait <= 0:
                self.phase = "lift"
        elif self.phase == "lift":
            err = np.array([0.0, 0.0, 0.12 - obj[2]])
            if obj[2] > 0.10:
                self.phase = "carry"
        elif self.phase == "carry":
            err = np.r_[goal[:2] - obj[:2], 0.12 - obj[2]]
            if np.linalg.norm(err[:2]) < 0.008:
                self.phase = "lower"
        elif self.phase == "lower":
            err = np.r_[goal[:2] - obj[:2], goal[2] + 0.012 - obj[2]]
            if abs(err[2]) < 0.008:
                self.phase = "release"
                events.append(Event("toggle_gripper"))
                err = np.zeros(3)
        else:                                       # released: back off upwards
            err = np.array([0.0, 0.0, 0.05])
        speed = 0 if self.phase in ("descend", "lower") or np.linalg.norm(err) < 0.03 else 2
        return Command(held=frozenset(self._towards(err)), events=(Event("speed", speed), *events))


def test_a_scripted_person_completes_pick_and_place_headless(cfg):
    sim = PickPlaceSim(cfg)
    try:
        pilot = Pilot(sim)
        session = TeleopSession(sim, ScriptedInput(pilot), cfg.teleop, period_s=1 / 24, seed=3)
        end = None
        for _ in range(600):
            res = session.tick()
            if res.episode_end:
                end = res.episode_end
                break
        assert end is not None and end["outcome"] == "SUCCESS", (pilot.phase, sim.status())
    finally:
        sim.close()


def test_teleop_config_rejects_bad_speeds(tmp_path):
    import yaml

    from pickplace.config import DEFAULT_CONFIG_PATH, ConfigError, load_config

    data = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text())
    data["teleop"]["speeds"] = [1.0, 0.5]
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match="increasing"):
        load_config(path)


def test_remote_heartbeat_must_beat_the_dead_man(tmp_path, cfg):
    import yaml

    from pickplace.config import DEFAULT_CONFIG_PATH, ConfigError, load_config

    data = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text())
    data["remote"]["heartbeat_s"] = 0.5
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match="dead-man"):
        load_config(path)
    assert dataclasses.is_dataclass(cfg.remote)


# ------------------------------------------------------------------ "Watch the AI"
class StubPilot:
    """Drives forward with the gripper closed; can give up after a number of actions."""

    def __init__(self, gives_up_after=None):
        self.phase, self.steps, self.resets, self.gives_up_after = "pick", 0, 0, gives_up_after

    def reset(self):
        self.phase, self.steps = "pick", 0
        self.resets += 1

    def gave_up(self, info):
        return self.gives_up_after is not None and self.steps >= self.gives_up_after

    def act(self, obs, info):
        self.steps += 1
        return np.array([1.0, 0.0, 0.0, 1.0], np.float32)


class FakePilotSim(FakeSim):
    """FakeSim with what the autopilot needs: steps in pieces, driver settings, a pilot."""

    substeps = 10

    def __init__(self, end_after=None, gives_up_after=None):
        super().__init__(end_after)
        self.pilot = StubPilot(gives_up_after)
        self.driver_ai, self.pieces, self.pending = None, [], None
        self.obs, self.info = np.zeros(3), {}

    def make_pilot(self, cfg):
        return self.pilot

    def set_driver(self, ai):
        self.driver_ai = ai

    def perception(self):
        return {"estimate": [0.5, 0.0, 0.025], "cube": "seen"} if self.driver_ai else None

    def begin_step(self, action):
        assert self.pending is None, "a control step is already in flight"
        self.pending = np.asarray(action)
        self.pieces.append([])

    def advance(self, n):
        self.pieces[-1].append(n)

    def end_step(self):
        assert sum(self.pieces[-1]) == self.substeps
        action, self.pending = self.pending, None
        return self.step(action)


def _ai_session(cfg, sim, commands, **autopilot):
    return _session(cfg, sim, commands, autopilot=dataclasses.replace(cfg.autopilot, **autopilot))


def test_the_ai_spreads_each_control_step_over_ticks(cfg):
    sim = FakePilotSim(end_after=3)
    s = _ai_session(cfg, sim, lambda: Command(), time_scale=0.5)
    results = [s.tick() for _ in range(6)]
    assert all(r.stepped for r in results) and sim.driver_ai is True
    assert sim.pieces == [[5, 5]] * 3                          # half speed: two ticks per control step
    assert [r.episode_end for r in results[:-1]] == [None] * 5
    assert results[-1].episode_end == {"outcome": "SUCCESS", "seconds": round(3 / 24, 2), "episode": 1, "driver": "ai",
                                       "ai": {"episodes": 1, "successes": 1}}
    state = results[-1].state
    assert state["driver"] == "ai" and state["gripper"] == "closed"
    assert state["ai"] == {"phase": "pick", "time_scale": 0.5, "episodes": 1, "successes": 1,
                           "estimate": [0.5, 0.0, 0.025], "cube": "seen"}


def test_moving_hands_the_wheel_back_after_the_step_in_flight(cfg):
    sim = FakePilotSim()
    held = iter([Command(), Command(held=frozenset({"forward"}))])
    s = _ai_session(cfg, sim, lambda: next(held, Command(held=frozenset({"forward"}))))
    s.tick()                                                  # the AI's step, half done
    assert sim.pieces == [[5]]
    taken = s.tick()
    assert sim.pieces == [[5, 5]] and sim.steps == 1          # completed in one go, then the person drives
    assert taken.state["driver"] == "human" and sim.driver_ai is False
    assert taken.state["gripper"] == "closed" and taken.state["ai"]["cube"] is None
    s.tick()
    assert sim.steps == 2 and sim.actions[-1][3] == 1.0       # their first step keeps the AI's grip


def test_a_grip_press_only_takes_over(cfg):
    sim = FakePilotSim()
    s = _ai_session(cfg, sim, [Command(), Command(), Command(events=(Event("toggle_gripper"),))])
    s.tick()
    s.tick()
    assert s.tick().state["driver"] == "human" and s.state.gripper_closed      # not dropped


def test_autopilot_event_starts_a_fresh_ai_episode_and_hands_back(cfg):
    sim = FakePilotSim()
    s = _ai_session(cfg, sim, [Command(held=frozenset({"forward"})), Command(events=(Event("autopilot"),)),
                               Command(), Command(events=(Event("autopilot"),))], on_start=False)
    assert s.tick().state["driver"] == "human" and sim.driver_ai is False
    started = s.tick()
    assert not started.stepped and started.state["driver"] == "ai" and started.state["episode"] == 2
    assert sim.pilot.resets == 2                              # the AI starts every episode itself
    s.tick()
    assert s.tick().state["driver"] == "human" and sim.driver_ai is False


def test_reset_pause_and_speed_leave_the_ai_driving(cfg):
    sim = FakePilotSim()
    s = _ai_session(cfg, sim, [Command(events=(Event("reset"),)), Command(events=(Event("speed", 2),)),
                               Command(events=(Event("pause"),)), Command()])
    assert s.tick().state["episode"] == 2
    assert s.tick().stepped
    paused = s.tick()
    assert not paused.stepped and paused.state["paused"] and paused.state["driver"] == "ai"


def test_the_ai_gives_up_a_pick_like_the_evaluation_then_goes_again(cfg):
    sim = FakePilotSim(gives_up_after=2)
    s = _ai_session(cfg, sim, lambda: Command())
    ends = [r.episode_end for r in (s.tick() for _ in range(5)) if r.episode_end]
    assert ends == [{"outcome": "PICK_FAILED", "seconds": round(2 / 24, 2), "episode": 1, "driver": "ai",
                     "stage": "grasp", "ai": {"episodes": 1, "successes": 0}}]
    assert s.ai_stats == {"episodes": 1, "successes": 0}
    for _ in range(int(round(cfg.teleop.auto_reset_s * 24))):
        s.tick()
    assert s.episode == 2 and s.ai and s.tick().stepped        # a new episode, the AI still driving


def test_the_ai_keeps_the_time_limit(cfg):
    sim = FakePilotSim()
    s = _ai_session(cfg, sim, lambda: Command(), time_scale=1.0)
    ends = [r.episode_end for r in (s.tick() for _ in range(200)) if r.episode_end]
    assert ends and ends[0]["outcome"] == "NOT_LIFTED" and sim.steps == 200


def test_without_an_autopilot_the_event_does_nothing(cfg):
    sim = FakeSim()
    s = _session(cfg, sim, [Command(events=(Event("autopilot"),))])
    state = s.tick().state
    assert state["driver"] == "human" and state["ai"] is None and s.episode == 1


def test_the_ai_places_the_cube_from_the_camera_in_slow_motion(cfg):
    sim = PickPlaceSim(cfg)
    try:
        s = TeleopSession(sim, ScriptedInput(lambda: Command()), cfg.teleop, period_s=1 / 24, seed=1,
                          autopilot=cfg.autopilot)
        assert sim.env.obs_source == "perception" and sim.env._drop_height == cfg.place.rl.skill.drop_height
        modes, ticks, end = set(), 0, None
        while end is None and ticks < 600:
            res = s.tick()
            ticks += 1
            end = res.episode_end
            modes.add(res.state["ai"]["cube"])
            if ticks == 1:
                frame_no, rgb, overlay = sim.camera_view()
                assert rgb.shape == (cfg.camera.height, cfg.camera.width, 3) and overlay["size"] == [320, 240]
                assert overlay["estimate_px"] is not None and set(overlay) >= {"box", "cube", "estimate"}
        assert end is not None and end["outcome"] == "SUCCESS" and end["driver"] == "ai", end
        assert ticks == 2 * s.steps                            # every control step drawn over two ticks
        # Seen while the reset primes the estimate; here the arm then starts above the cube, so "hidden"
        # (the estimate holds) until the grasp, then "in_hand".
        assert "in_hand" in modes and modes <= {"seen", "in_hand", "hidden"}
    finally:
        sim.close()


def test_taking_over_mid_carry_keeps_the_cube_in_hand(cfg):
    sim = PickPlaceSim(cfg)
    try:
        go_up = {"on": False}
        s = TeleopSession(sim, ScriptedInput(lambda: Command(held=frozenset({"up"})) if go_up["on"] else Command()),
                          cfg.teleop, period_s=1 / 24, seed=1,
                          autopilot=dataclasses.replace(cfg.autopilot, obs_source="ground_truth"))
        for _ in range(400):
            state = s.tick().state
            if state["ai"]["phase"] == "place" and state["held"]:
                break
        assert state["held"], "the AI never picked the cube up"
        go_up["on"] = True
        heights = [s.tick().state for _ in range(12)]
        assert all(h["driver"] == "human" and h["gripper"] == "closed" and h["held"] for h in heights)
        assert heights[-1]["height"] > heights[1]["height"]    # the person lifts it further
        assert sim.env.obs_source == "ground_truth" and sim.env._drop_height == cfg.place.max_release_height
    finally:
        sim.close()


def test_the_ai_drives_again_once_nobody_presses_anything(cfg):
    sim = FakePilotSim()
    held = {"n": 0}

    def person():                                         # drives for 5 ticks, then leaves it alone
        held["n"] += 1
        return Command(held=frozenset({"up"})) if held["n"] <= 5 else Command()

    s = _ai_session(cfg, sim, person, on_start=False, resume_after_s=0.5)          # 12 ticks
    states = [s.tick().state for _ in range(5 + 11)]
    assert all(st["driver"] == "human" for st in states)
    resumed = s.tick()
    assert resumed.state["driver"] == "ai" and resumed.state["episode"] == 2 and sim.driver_ai is True
    never = _ai_session(cfg, FakePilotSim(), lambda: Command(), on_start=False, resume_after_s=0)
    assert all(never.tick().state["driver"] == "human" for _ in range(300))
