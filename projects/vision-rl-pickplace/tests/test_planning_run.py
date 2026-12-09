"""B3, in the simulation: an instruction goes through the fake planner, the validator, grounding and the
executor, and the learned skills carry it out (headless: the same TeleopSession the live page uses)."""

import dataclasses

import pytest

from pickplace.planning.fake_planner import FakePlanner
from pickplace.planning.ground import ground_plan
from pickplace.planning.headless import HeadlessRobot
from pickplace.planning.spec import LOCATIONS_V1, OBJECTS_V1, PlanRequest, parse_steps
from pickplace.teleop import Command, Event, ScriptedInput

COLOURS = {"GREEN_ZONE": "green", "BLUE_ZONE": "blue", "PURPLE_ZONE": "purple"}
F, P = {"action": "FIND", "object": "RED_BLOCK"}, {"action": "PICK", "object": "RED_BLOCK"}
END = {"action": "END"}


def plan_for(instruction: str):
    request = PlanRequest(instruction=instruction, objects=list(OBJECTS_V1), locations=list(LOCATIONS_V1))
    return FakePlanner().plan(request).steps


def to(zone: str):
    return parse_steps([F, P, {"action": "PLACE", "location": zone}, END])


@pytest.fixture(scope="module")
def robot(cfg):
    with HeadlessRobot(cfg, seed=11) as r:
        yield r


@pytest.mark.parametrize("zone", list(COLOURS))
def test_place_the_block_in_the_zone_succeeds_over_20_random_cube_positions(robot, zone):
    """B3's acceptance test: every zone, 20 random cube positions, the real learned pick and place skills."""
    steps = plan_for(f"place the block in the {COLOURS[zone]} zone")
    failures = []
    for i in range(20):
        res = robot.run_plan(steps)
        if not (res.success and res.zone_ok):
            failures.append((i, res.failed_step, res.message))
    assert not failures, failures


def test_a_successful_run_reports_every_step_in_order_and_the_time(robot):
    res = robot.run_plan(to("BLUE_ZONE"))
    assert res.success and 0.3 < res.seconds < 30
    steps = [(e["index"], e["status"]) for e in res.events if e["type"] == "step"]
    assert steps == [(0, "running"), (0, "done"), (1, "running"), (1, "done"), (2, "running"), (2, "done"),
                     (3, "running"), (3, "done")]
    assert res.events[-1] == {"type": "plan_done", "success": True, "seconds": res.seconds}


def test_the_episode_ends_as_a_plan_not_as_an_ai_demo(cfg):
    with HeadlessRobot(cfg, seed=2) as r:
        s = r.session
        s.start_plan(to("GREEN_ZONE"), "GREEN_ZONE")
        end = None
        for _ in range(2000):
            res = s.tick()
            if res.episode_end:
                end = res.episode_end
                break
        assert end["outcome"] == "SUCCESS" and end["driver"] == "plan"
        assert s.ai_stats == {"episodes": 0, "successes": 0}              # the AI demo's tally is the AI's alone
        assert s.plan is None and not s.ai and s.ended
        assert s._telemetry()["driver"] == "human" and s._telemetry()["plan_step"] is None


def test_telemetry_during_a_plan_shows_the_step_and_looks_like_the_ai_at_work(cfg):
    with HeadlessRobot(cfg, seed=2) as r:
        s = r.session
        s.start_plan(to("GREEN_ZONE"), "GREEN_ZONE")
        seen = {"phases": set(), "steps": set()}
        for _ in range(400):
            t = s.tick().state
            if s.plan is None:
                break
            assert t["driver"] == "ai" and t["ai"]["cube"] in ("seen", "hidden", "in_hand")
            seen["phases"].add(t["ai"]["phase"])
            seen["steps"].add(t["plan_step"])
        assert seen["phases"] == {"pick", "place"} and {0, 1, 2} <= seen["steps"]


def test_the_ground_truth_switch_finds_the_block_without_the_camera(cfg):
    with HeadlessRobot(cfg, seed=5, ground_truth=True) as r:
        assert r.run_plan(to("PURPLE_ZONE")).success


# --------------------------------------------------------- what is rejected before anything moves
def test_a_bad_plan_is_rejected_with_a_friendly_message_and_the_arm_never_moves(robot):
    ee = robot.sim.env.controller.ee_position().copy()
    res = robot.run_plan(parse_steps([P, {"action": "PLACE", "location": "GREEN_ZONE"}, END]))
    assert (res.success, res.failed_step) == (False, "PLAN") and "without finding it" in res.message
    assert res.events == [] and (robot.sim.env.controller.ee_position() == ee).all()


def test_a_zone_that_is_not_in_the_scene_is_rejected(cfg):
    """A v1 name (PURPLE_ZONE) that this scene doesn't have; names outside v1 can't even be parsed."""
    two_zones = cfg.replace(scene=dataclasses.replace(cfg.scene, zones=cfg.scene.zones[:2]))
    with HeadlessRobot(two_zones, seed=1) as r:
        res = r.run_plan(parse_steps([F, P, {"action": "PLACE", "location": "PURPLE_ZONE"}, END]))
    assert res.failed_step == "PLAN" and "purple zone" in res.message


def test_a_session_without_the_ai_skills_refuses_instructions_politely(cfg):
    with HeadlessRobot(cfg, seed=1, autopilot=False) as r:
        res = r.run_plan(to("GREEN_ZONE"))
        assert not res.success and "aren't available" in res.message


# --------------------------------------------------------------------------------- failures
def test_a_step_that_cannot_succeed_is_retried_once_then_the_plan_stops_and_says_which_step(cfg):
    hurried = dataclasses.replace(cfg.planning, executor=dataclasses.replace(cfg.planning.executor, pick_steps=2))
    with HeadlessRobot(cfg.replace(planning=hurried), seed=3) as r:
        res = r.run_plan(to("GREEN_ZONE"))
    assert not res.success and res.failed_step == "PICK" and "couldn't pick up the red block" in res.message
    pick = [(e["status"], e["detail"]) for e in res.events if e["type"] == "step" and e["index"] == 1]
    assert pick == [("running", ""), ("running", "trying again"), ("failed", "I couldn't pick up the red block.")]
    assert res.events[-1]["type"] == "plan_error" and res.events[-1]["step"] == 1
    assert res.events[-1]["stage"] == "grasp" and res.stage == "grasp"      # the failure's label (pickplace.failures)


def test_a_failed_plan_still_ends_the_episode_so_the_scene_resets_for_the_next_try(cfg):
    hurried = dataclasses.replace(cfg.planning, executor=dataclasses.replace(cfg.planning.executor, pick_steps=2, retries=0))
    with HeadlessRobot(cfg.replace(planning=hurried), seed=3) as r:
        r.run_plan(to("GREEN_ZONE"))
        s = r.session
        assert s.ended and s._outcome == "plan_failed" and s.plan is None and not s.ai


def test_the_episode_log_names_the_failed_stage(cfg):
    hurried = dataclasses.replace(cfg.planning, executor=dataclasses.replace(cfg.planning.executor, pick_steps=2, retries=0))
    with HeadlessRobot(cfg.replace(planning=hurried), seed=3) as r:
        steps = to("GREEN_ZONE")
        zone = ground_plan(steps, r.zones, r.cfg)
        assert r.session.start_plan(steps, zone.name) is None
        end = None
        for _ in range(2000):
            end = r.session.tick().episode_end or end
            if end:
                break
    assert end["outcome"] == "PLAN_FAILED" and end["driver"] == "plan" and end["stage"] == "grasp"


# ------------------------------------------------------------------------ taking over
class Pad:
    """Input that does nothing until told to press something."""

    def __init__(self):
        self.next = Command()

    def poll(self):
        cmd, self.next = self.next, Command()
        return cmd


def run_until_step(s, index, limit=600):
    for _ in range(limit):
        s.tick()
        if s.plan is not None and s.plan.executor.index >= index:
            return
    raise AssertionError("the plan never reached that step")


@pytest.mark.parametrize("press, label", [
    (Command(held=frozenset({"left"})), "a movement key"),
    (Command(events=(Event("toggle_gripper"),)), "the gripper key"),
])
def test_any_key_press_cancels_the_plan_and_hands_the_controls_over(cfg, press, label):
    pad = Pad()
    with HeadlessRobot(cfg, seed=4, inp=pad) as r:
        s = r.session
        s.start_plan(to("GREEN_ZONE"), "GREEN_ZONE")
        s.take_plan_events()
        run_until_step(s, 1)
        pad.next = press
        s.tick()
        events = s.take_plan_events()
        assert events[-1]["type"] == "plan_error" and "took the controls" in events[-1]["message"]
        assert s.plan is None and not s.ai and s._telemetry()["driver"] == "human"
        for _ in range(30):                                              # and the person drives from here
            s.tick()
        assert s.take_plan_events() == []


def test_the_reset_key_cancels_the_plan_too(cfg):
    pad = Pad()
    with HeadlessRobot(cfg, seed=4, inp=pad) as r:
        s = r.session
        s.start_plan(to("GREEN_ZONE"), "GREEN_ZONE")
        s.take_plan_events()
        run_until_step(s, 1)
        pad.next = Command(events=(Event("reset"),))
        s.tick()
        events = s.take_plan_events()
        assert events and events[-1]["type"] == "plan_error" and "reset" in events[-1]["message"]
        assert s.plan is None and not s.ai and s.sim.env.target_zone is None


def test_a_new_instruction_replaces_the_one_still_running(cfg):
    with HeadlessRobot(cfg, seed=4) as r:
        s = r.session
        s.start_plan(to("GREEN_ZONE"), "GREEN_ZONE")
        run_until_step(s, 1)
        s.take_plan_events()
        assert s.start_plan(to("BLUE_ZONE"), "BLUE_ZONE") is None
        events = s.take_plan_events()
        assert events[0]["type"] == "plan_error" and "replaced" in events[0]["message"]
        assert s.ai and s.plan is not None and s.sim.env.target_zone.name == "BLUE_ZONE"
        for _ in range(2000):
            s.tick()
            if s.plan is None:
                break
        assert s._outcome == "success"


def test_pausing_freezes_a_plan_and_resuming_continues_it(cfg):
    pad = Pad()
    with HeadlessRobot(cfg, seed=4, inp=pad) as r:
        s = r.session
        s.start_plan(to("GREEN_ZONE"), "GREEN_ZONE")
        run_until_step(s, 1)
        pad.next = Command(events=(Event("pause"),))
        s.tick()
        steps_then = s.steps
        for _ in range(20):
            s.tick()
        assert s.steps == steps_then and s.plan is not None
        pad.next = Command(events=(Event("pause"),))
        for _ in range(2000):
            s.tick()
            if s.plan is None:
                break
        assert s._outcome == "success"
