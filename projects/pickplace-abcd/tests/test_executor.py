"""The executor (Phase 7): instructions in, the block moved, or a labelled stop before any motion.

Successes run the real chain on tuning seeds; refusals and faults are injected (F6: seed outcomes do not replay
the same way on every machine)."""

import json

import numpy as np
import pybullet as p
import pytest
from pickplace.config import load_config, project_path
from pickplace.sim import ARM_JOINTS
from starlette.testclient import TestClient

import pickplace_abcd.equivalence as E
from pickplace_abcd.env import FRONT, StationPickPlaceEnv
from pickplace_abcd.executor import BLOCK_ID, FIND_FRAMES, ABCDExecutor, scene_for
from pickplace_abcd.planning import rules, spec
from pickplace_abcd.planning.client import Answer, PlannerClient
from pickplace_abcd.planning.server import create_app

SEED = 18100          # tuning seed
ERROR_FIXTURES = [r for r in spec.load_cases("plan_response_cases_v2.jsonl") if r["expected_response_type"] == "ERROR"]


class Scripted(PlannerClient):
    """A planner that answers ``body`` whatever it is asked (no checks: the executor's own must catch it)."""

    def __init__(self, body):
        super().__init__(None)
        self.body = body

    def plan(self, request):
        return Answer(self.body, "planner", 0.0)


@pytest.fixture(scope="module")
def executor():
    cfg = load_config()
    ev = E.live_evaluate()
    lift = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))
    env = StationPickPlaceEnv(cfg, station="STATION_A", obs_source="perception", object_yaw_range=cfg.object.yaw_range)
    ex = ABCDExecutor(env, lift, PlannerClient("http://planner.test", http=TestClient(create_app())))
    yield ex
    env.close()


def world_state(env):
    sc = env.scene.world
    joints = [p.getJointState(sc.robot_id, j, physicsClientId=sc.client)[0] for j in ARM_JOINTS]
    pos, orn = p.getBasePositionAndOrientation(sc.object_id, physicsClientId=sc.client)
    return np.array(joints), np.r_[pos, orn]


def assert_nothing_moved(env, before):
    joints, block = world_state(env)
    assert np.max(np.abs(joints - before[0])) < 1e-4, "the arm moved"
    assert np.max(np.abs(block - before[1])) < 1e-4, "the block moved"


# ---------------------------------------------------------------------- moving the block
def test_commands_move_the_block_and_the_next_starts_where_it_was_left(executor):
    ex = executor
    assert ex.new_session(SEED, "STATION_A") == "STATION_A" and ex.facing == FRONT
    r = ex.command("move the block from A to C", SEED)
    assert r.ok and r.phase == "done", r
    assert (r.found_at, r.destination, r.answer_source) == ("STATION_A", "STATION_C", "planner")
    assert r.chain["at_stations"] == ["STATION_C"] and r.chain["seen_at"] == ["STATION_C"]
    assert ex.facing == "STATION_C"
    r2 = ex.command("now put it at the back-left station", SEED + 1)          # from C, the world kept
    assert r2.ok and (r2.found_at, r2.destination) == ("STATION_C", "STATION_B"), r2
    assert r2.chain["at_stations"] == ["STATION_B"]


def test_new_session_draws_the_start_station_from_the_seed(executor):
    starts = {executor.new_session(s) for s in range(SEED, SEED + 12)}
    assert starts == set(spec.STATIONS)
    assert executor.new_session(SEED) == executor.new_session(SEED)
    assert executor.new_session(SEED, "STATION_D") == "STATION_D"
    assert executor.env.cameras.find().seen_at == ("STATION_D",)


# ---------------------------------------------------------------------- stops before any motion
@pytest.mark.parametrize("fixture", ERROR_FIXTURES, ids=lambda f: f["case_id"])
def test_every_shared_error_answer_stops_before_any_motion(executor, fixture):
    ex = executor
    ex.planner = Scripted(fixture["expected_response"])
    try:
        ex.new_session(SEED, "STATION_B")
        before = world_state(ex.env)
        r = ex.command("move the block to station C", SEED)
    finally:
        ex.planner = PlannerClient(None)
    assert (r.outcome, r.phase, r.moved) == ("plan", "plan", False), r
    assert r.error_code == fixture["expected_response"]["error"]["code"]
    assert_nothing_moved(ex.env, before)


def _plan_to(station, object_id=BLOCK_ID, confidence=0.95):
    body = rules.plan(rules.build_request("x", scene_for("STATION_B"), station, BLOCK_ID))
    body["steps"][0]["object_id"] = body["steps"][1]["object_id"] = object_id
    body["confidence"] = confidence
    return body


@pytest.mark.parametrize("body, why", [
    (_plan_to("STATION_D"), "asked for STATION_C"),                   # a plan for another destination
    (_plan_to("STATION_C", "RED_BLOCK_02"), "request selected"),       # another object
    (_plan_to("STATION_C", confidence=0.5), "schema"),                # below 0.90
    ({"spec_version": "2", "steps": [{"action": "END"}], "confidence": 1.0}, "schema"),
])
def test_a_plan_that_does_not_answer_the_request_is_not_run(executor, body, why):
    ex = executor
    ex.planner = Scripted(body)
    try:
        ex.new_session(SEED, "STATION_B")
        before = world_state(ex.env)
        r = ex.command("move the block to station C", SEED)
    finally:
        ex.planner = PlannerClient(None)
    assert (r.outcome, r.phase, r.moved) == ("plan", "plan", False) and why in r.reason, r
    assert_nothing_moved(ex.env, before)


@pytest.mark.parametrize("text, phase, code", [
    ("move the blue block to C", "parse", "UNSUPPORTED_OBJECT"),
    ("move the block to station e", "parse", "INVALID_STATION"),
    ("move it", "parse", "INVALID_REQUEST"),
    ("move the block from A to C", "check", None),             # the block is at B
    ("move the block to station B", "plan", "PLAN_NOT_POSSIBLE"),     # already there
])
def test_refusals_stop_before_any_motion(executor, text, phase, code):
    ex = executor
    ex.new_session(SEED, "STATION_B")
    before = world_state(ex.env)
    r = ex.command(text, SEED)
    assert (r.outcome, r.phase, r.error_code, r.moved) == ("plan", phase, code, False), r
    assert_nothing_moved(ex.env, before)


def test_no_block_seen_is_a_perception_stop(executor):
    ex = executor
    ex.new_session(SEED, "STATION_A")
    sc = ex.env.scene.world
    p.resetBasePositionAndOrientation(sc.object_id, [0.0, 0.9, 0.02], (0, 0, 0, 1), physicsClientId=sc.client)
    r = ex.command("move the block to station C", SEED)
    assert (r.outcome, r.phase, r.moved) == ("perception", "find", False) and "no block" in r.reason, r


def test_the_search_must_agree_with_itself(executor, monkeypatch):
    ex = executor
    ex.new_session(SEED, "STATION_A")
    real, calls = ex.env.cameras.find, []

    def flaky():
        calls.append(1)
        out = real()
        if len(calls) == FIND_FRAMES:          # the last look sees it elsewhere
            from pickplace_abcd.cameras import FindResult
            return FindResult({n: (out.detection if n == "STATION_D" else None) for n in out.hits})
        return out

    monkeypatch.setattr(ex.env.cameras, "find", flaky)
    r = ex.command("move the block to station C", SEED)
    assert (r.outcome, r.phase, r.moved) == ("perception", "find", False) and "agree" in r.reason, r


def test_an_arm_not_at_home_stops_the_turn(executor):
    ex = executor
    ex.new_session(SEED, "STATION_A")
    sc = ex.env.scene.world
    q = p.getJointState(sc.robot_id, ARM_JOINTS[1], physicsClientId=sc.client)[0]
    p.resetJointState(sc.robot_id, ARM_JOINTS[1], q + 0.3, physicsClientId=sc.client)
    p.setJointMotorControl2(sc.robot_id, ARM_JOINTS[1], p.POSITION_CONTROL, targetPosition=q + 0.3,
                            physicsClientId=sc.client)
    r = ex.command("move the block to station C", SEED)
    assert (r.outcome, r.phase) == ("turn", "turn") and "not at home" in r.reason, r


def test_the_record_is_json(executor):
    ex = executor
    ex.new_session(SEED, "STATION_D")
    r = ex.command("move it to station a", SEED)
    json.dumps(r.to_dict())
    assert r.ok, r


# ---------------------------------------------------------------------- Phase 9: the planner reads the instruction
@pytest.fixture
def planner_reads(executor):
    """The executor with reader "planner", asking the rule planner over (in-process) HTTP."""
    executor.reader = "planner"
    executor.planner = PlannerClient("http://planner.test", http=TestClient(create_app()))
    try:
        yield executor
    finally:
        executor.reader = "robot"


def test_the_planner_reads_the_instruction_and_its_place_is_the_destination(planner_reads):
    ex = planner_reads
    seen = []
    real = ex.planner.plan
    ex.planner.plan = lambda request: seen.append(request) or real(request)
    try:
        ex.new_session(SEED, "STATION_D")
        r = ex.command("could you take the red cube to the rear-left corner", SEED)
    finally:
        del ex.planner.plan
    assert "destination_station" not in seen[0] and seen[0]["instruction"].startswith("could you")
    assert r.ok and (r.reader, r.found_at, r.destination, r.answer_source) == (
        "planner", "STATION_D", "STATION_B", "planner"), r
    assert r.robot_reading == "STATION_B" and r.chain["at_stations"] == ["STATION_B"]


@pytest.mark.parametrize("text, code", [
    ("move the blue block to C", "UNSUPPORTED_OBJECT"),
    ("move the block to station e", "INVALID_STATION"),
    ("move it", "INVALID_REQUEST"),
    ("move the block from A to C", "PLAN_NOT_POSSIBLE"),          # the block is at B: the planner checks "from"
    ("move the block to station B", "PLAN_NOT_POSSIBLE"),         # already there
])
def test_planner_refusals_stop_before_any_motion(planner_reads, text, code):
    ex = planner_reads
    ex.new_session(SEED, "STATION_B")
    before = world_state(ex.env)
    r = ex.command(text, SEED)
    assert (r.outcome, r.phase, r.error_code, r.moved, r.answer_source) == ("plan", "plan", code, False,
                                                                            "planner"), r
    assert_nothing_moved(ex.env, before)


def _place_at(body, station):
    body["steps"][2]["station"] = station
    return body


@pytest.mark.parametrize("body, why", [
    (_place_at(_plan_to("STATION_C"), "STATION_B"), "where the block already is"),   # would put it back
    (_plan_to("STATION_C", "RED_BLOCK_02"), "request selected"),       # another object
    (_plan_to("STATION_C", confidence=0.5), "schema"),                # below 0.90
])
def test_planner_reads_a_bad_plan_is_not_run(planner_reads, body, why):
    ex = planner_reads
    ex.planner = Scripted(body)
    try:
        ex.new_session(SEED, "STATION_B")
        before = world_state(ex.env)
        r = ex.command("move the block to station C", SEED)
    finally:
        ex.planner = PlannerClient("http://planner.test", http=TestClient(create_app()))
    assert (r.outcome, r.phase, r.moved) == ("plan", "plan", False) and why in r.reason, r
    assert_nothing_moved(ex.env, before)


def test_reader_must_be_robot_or_planner(executor):
    with pytest.raises(ValueError, match="reader"):
        ABCDExecutor(executor.env, None, reader="model")
