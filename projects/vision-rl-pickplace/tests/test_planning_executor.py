"""B3, step logic: the executor's state machine, driven by scripted observations (no simulator)."""

import numpy as np
import pytest

from pickplace.config import ExecutorConfig
from pickplace.planning.executor import CLEAR_VIEW, HOLD, UNSTICK, PlanExecutor, Sight, StepEvent
from pickplace.planning.spec import parse_steps

PLAN = parse_steps([{"action": "FIND", "object": "RED_BLOCK"}, {"action": "PICK", "object": "RED_BLOCK"},
                    {"action": "PLACE", "location": "GREEN_ZONE"}, {"action": "END"}])
PERIOD = 1 / 24
CFG = ExecutorConfig(find_frames=3, find_timeout_s=2.0, pick_steps=10, place_steps=12, retries=1)
SEEN, HIDDEN = Sight(True), Sight(False, "the camera doesn't find it")
OBS = np.arange(17, dtype=np.float32)


def info(held=False, lift=0.0, success=False, outcome="not_lifted"):
    return {"grasped": held, "object_position": np.array([0.5, 0.0, 0.02 + lift]), "is_success": success,
            "outcome": outcome}


class Recorder:
    def __init__(self, tag):
        self.tag, self.seen = tag, []

    def __call__(self, obs):
        self.seen.append(len(obs))
        return np.full(4, 0.1 if self.tag == "pick" else 0.2, dtype=np.float32)


def make(steps=PLAN, cfg=CFG):
    pick, place = Recorder("pick"), Recorder("place")
    return PlanExecutor(steps, pick, place, cfg, PERIOD, success_lift=0.05, cube_size=0.04), pick, place


def run(ex, infos, sight=SEEN, ended=False):
    """Feed one info per control step; return the actions."""
    return [ex.act(OBS, i, sight, ended) for i in infos]


def statuses(ex):
    return [(e.index, e.status) for e in ex.drain()]


def until_retry(ex, make_info, limit=500):
    """Feed control steps until the executor announces a retry or stops; return how many it took."""
    for n in range(1, limit + 1):
        ex.act(OBS, make_info(), SEEN)
        if ex.finished or any(e.detail == "trying again" for e in ex.events):
            return n
    raise AssertionError("no retry and no stop")


def to_pick(ex, pick=None):
    """FIND done. The call that completes FIND already returns PICK's first action (no step is wasted)."""
    run(ex, [info()] * 3)
    assert ex.current.action == "PICK"
    ex.drain()
    if pick is not None:
        assert len(pick.seen) == 1
        pick.seen.clear()                    # tests below count the actions after that first one


def to_place(ex, pick=None, place=None):
    to_pick(ex, pick)
    ex.act(OBS, info(held=True, lift=0.06), SEEN)
    assert ex.current.action == "PLACE"
    ex.drain()
    if place is not None:
        assert len(place.seen) == 1
        place.seen.clear()


def test_it_starts_on_the_first_step_and_reports_it():
    ex, *_ = make()
    assert (ex.index, ex.status, ex.current.action) == (0, "running", "FIND")
    assert ex.drain() == [StepEvent(0, "running")]


def test_an_empty_plan_is_refused():
    with pytest.raises(ValueError):
        make(steps=[])


# ------------------------------------------------------------------- FIND
def test_find_needs_the_cube_seen_in_n_frames_in_a_row():
    ex, pick, place = make()
    actions = run(ex, [info()] * 2)
    assert all(np.array_equal(a, HOLD) for a in actions)             # looking: the arm holds still
    assert ex.current.action == "FIND"
    ex.act(OBS, info(), SEEN)
    assert ex.current.action == "PICK" and (0, "done") in statuses(ex)


def test_find_backs_the_hand_out_of_the_way_while_the_arm_hides_the_cube():
    ex, *_ = make()
    assert np.array_equal(ex.act(OBS, info(), HIDDEN), CLEAR_VIEW)
    assert np.array_equal(ex.act(OBS, info(), HIDDEN), CLEAR_VIEW)
    assert np.array_equal(ex.act(OBS, info(), SEEN), HOLD)             # seen again: hold still and look
    assert CLEAR_VIEW[0] < 0 and CLEAR_VIEW[3] < 0                      # towards the base, gripper open


def test_a_gap_in_sight_restarts_the_count():
    ex, *_ = make()
    for s in (SEEN, SEEN, HIDDEN, SEEN, SEEN):
        ex.act(OBS, info(), s)
    assert ex.current.action == "FIND"
    ex.act(OBS, info(), SEEN)
    assert ex.current.action == "PICK"


def test_find_times_out_after_two_seconds_retries_once_then_fails_with_the_reason():
    ex, *_ = make()
    limit = int(2.0 / PERIOD)                                         # 48 control steps
    run(ex, [info()] * limit, HIDDEN)
    assert ex.status == "running" and ex.events[-1].detail == ""      # the budget is spent; the next call notices
    run(ex, [info()], HIDDEN)
    assert ex.status == "running" and ex.drain()[-1] == StepEvent(0, "running", "trying again")
    run(ex, [info()] * (limit - 1), HIDDEN)              # the call that noticed already began attempt two
    assert ex.status == "running"
    run(ex, [info()], HIDDEN)
    assert ex.status == "failed"
    assert (ex.failure.index, ex.failure.action, ex.failure.stage) == (0, "FIND", "perception")
    assert "camera doesn't find it" in ex.failure.message
    assert statuses(ex)[-1] == (0, "failed")


def test_find_recovers_on_the_retry():
    ex, *_ = make()
    run(ex, [info()] * 49, HIDDEN)
    run(ex, [info()] * 3, SEEN)
    assert ex.current.action == "PICK"


def test_a_fatal_sight_fails_at_once_without_waiting_or_retrying():
    ex, *_ = make()
    ex.act(OBS, info(), Sight(False, "I can't reach the red block: it is outside my workspace.", fatal=True))
    assert ex.status == "failed" and "outside my workspace" in ex.failure.message


# ------------------------------------------------------------------- PICK
def test_pick_runs_the_pick_policy_on_ten_values_until_grasped_and_lifted():
    ex, pick, place = make()
    to_pick(ex, pick)
    acts = run(ex, [info(), info(held=True, lift=0.02), info(held=True, lift=0.04)])
    assert all(a[0] == pytest.approx(0.1) for a in acts) and pick.seen == [10, 10, 10] and not place.seen
    ex.act(OBS, info(held=True, lift=0.05), SEEN)
    assert ex.current.action == "PLACE" and (1, "done") in statuses(ex)


@pytest.mark.parametrize("held, lift", [(False, 0.08), (True, 0.03)])
def test_lifted_without_a_grasp_or_a_grasp_without_the_lift_is_not_a_pick(held, lift):
    ex, *_ = make()
    to_pick(ex)
    run(ex, [info(held=held, lift=lift)] * 5)
    assert ex.current.action == "PICK"


def test_a_cube_dropped_after_lifting_is_not_still_picked():
    """``lifted`` is latched in the env; the executor looks at the cube's height now."""
    ex, *_ = make()
    to_pick(ex)
    ex.act(OBS, {**info(held=False, lift=0.0), "lifted": True}, SEEN)
    assert ex.current.action == "PICK"


def test_pick_times_out_retries_with_a_fresh_budget_then_fails():
    ex, pick, _ = make()
    to_pick(ex)                                                       # PICK's first action came with the FIND that ended
    assert until_retry(ex, info) == 10 and len(pick.seen) == 10       # pick_steps actions; the call that noticed looks instead
    assert ex.drain()[-1] == StepEvent(1, "running", "trying again") and ex._mode == "refind"
    run(ex, [info()] * 3)                                             # the cube is seen again in 3 frames: back to picking
    assert ex._mode == "pick" and len(pick.seen) == 11
    until_retry(ex, info)
    assert ex.status == "failed" and (ex.failure.index, ex.failure.action, ex.failure.stage) == (1, "PICK", "grasp")
    assert "couldn't pick up the red block" in ex.failure.message
    assert len(pick.seen) == 20                                       # a fresh budget for the retry


def test_a_pick_that_succeeds_on_the_retry_goes_on():
    ex, *_ = make()
    to_pick(ex)
    until_retry(ex, info)
    run(ex, [info()] * 3)
    ex.act(OBS, info(held=True, lift=0.06), SEEN)
    assert ex.current.action == "PLACE"


def test_no_retries_means_the_first_failure_stops_the_plan():
    ex, *_ = make(cfg=ExecutorConfig(3, 2.0, 5, 5, retries=0))
    to_pick(ex)
    run(ex, [info()] * 6)
    assert ex.status == "failed"


# --------------------------------------------------------------- grasp recovery
RECOVER = ExecutorConfig(find_frames=3, find_timeout_s=2.0, pick_steps=10, place_steps=12, retries=1,
                         grasp_recovery=True, max_recoveries=2)
EMPTY = OBS.copy()
EMPTY[3] = 0.002                         # the fingers closed on nothing (a held 4 cm cube keeps them >= 3 cm apart)


def test_without_grasp_recovery_an_empty_grasp_changes_nothing():
    """Off by default: the published behaviour, which kept picking at a possibly stale estimate."""
    ex, pick, _ = make()
    to_pick(ex, pick)
    for _ in range(5):
        ex.act(EMPTY, info(), SEEN)
    assert ex._mode == "pick" and len(pick.seen) == 5 and not ex.drain()


def test_an_empty_grasp_looks_again_then_picks_on_without_using_the_retry():
    """The 199/200 miss: the first grasp pushed the block while the hand hid it; the camera's estimate went
    stale and the policy grasped at air until time ran out. Recovery looks again first."""
    ex, pick, _ = make(cfg=RECOVER)
    to_pick(ex, pick)
    run(ex, [info()] * 3)
    ex.act(EMPTY, info(), SEEN)
    assert ex._mode == "refind" and ex.drain() == [StepEvent(1, "running", "missed: looking again")]
    assert ex.act(OBS, info(), HIDDEN).tolist() == CLEAR_VIEW.tolist()      # hand out of the camera's view
    run(ex, [info()] * 3)                                                    # the cube is seen again
    assert ex._mode == "pick" and ex._attempt == 0                           # the step's retry is still unused
    ex.act(OBS, info(held=True, lift=0.06), SEEN)
    assert ex.current.action == "PLACE"


def test_grasp_recovery_gets_a_fresh_time_budget_each_time():
    ex, pick, _ = make(cfg=RECOVER)
    to_pick(ex, pick)
    run(ex, [info()] * 9)                                     # 9 of the 10 pick steps used
    ex.act(EMPTY, info(), SEEN)
    run(ex, [info()] * 3)
    pick.seen.clear()
    run(ex, [info()] * 9)
    assert ex._mode == "pick" and len(pick.seen) == 9         # still picking: the budget restarted


def test_grasp_recovery_is_bounded_then_the_ordinary_retry_and_failure_follow():
    ex, *_ = make(cfg=RECOVER)
    to_pick(ex)
    for _ in range(RECOVER.max_recoveries):
        ex.act(EMPTY, info(), SEEN)
        run(ex, [info()] * 3)
    assert ex._recoveries == RECOVER.max_recoveries
    ex.drain()
    events = []
    for _ in range(200):                                       # empty grasps no longer recover: time runs out
        ex.act(EMPTY, info(), SEEN)
        events += ex.drain()
        if ex.finished:
            break
    assert ex.status == "failed" and ex.failure.stage == "grasp"
    assert not any(e.detail == "missed: looking again" for e in events)


def test_grasp_recovery_also_covers_picking_up_a_dropped_cube_in_place():
    ex, pick, place = make(cfg=RECOVER)
    to_place(ex, pick, place)
    until_retry(ex, lambda: info(held=False, outcome="missed_goal"))       # dropped: the retry must pick it up
    run(ex, [info()] * 3)
    assert ex._mode == "regrasp"
    ex.act(EMPTY, info(), SEEN)
    assert ex._mode == "refind" and ex._after == "regrasp"
    run(ex, [info()] * 3)
    assert ex._mode == "regrasp"


def test_grasp_recovery_resets_for_each_step():
    ex, *_ = make(cfg=RECOVER)
    to_pick(ex)
    ex.act(EMPTY, info(), SEEN)
    run(ex, [info()] * 3)
    ex.act(OBS, info(held=True, lift=0.06), SEEN)
    assert ex.current.action == "PLACE" and ex._recoveries == 0


# ------------------------------------------------------------------ PLACE
def test_place_runs_the_place_policy_on_all_values_until_success_and_then_the_plan_ends():
    ex, pick, place = make()
    to_place(ex, pick, place)
    acts = run(ex, [info(held=True, lift=0.1), info(held=False)])
    assert all(a[0] == pytest.approx(0.2) for a in acts) and place.seen == [17, 17] and not pick.seen
    ex.act(OBS, info(success=True, outcome="success"), SEEN)
    assert ex.status == "done" and ex.failure is None
    assert statuses(ex) == [(2, "done"), (3, "running"), (3, "done")]


def test_place_fails_with_the_reason_when_the_env_ends_the_episode():
    ex, *_ = make(cfg=ExecutorConfig(3, 2.0, 5, 5, retries=0))
    to_place(ex)
    ex.act(OBS, info(outcome="toppled"), SEEN, ended=True)
    assert ex.status == "failed" and (ex.failure.action, ex.failure.stage) == ("PLACE", "place")
    assert "toppled" in ex.failure.message and "green zone" in ex.failure.message


def test_place_times_out_and_says_it_ran_out_of_time():
    ex, *_ = make(cfg=ExecutorConfig(3, 2.0, 5, 6, retries=0))
    to_place(ex)
    run(ex, [info(held=True, lift=0.1, outcome="not_lifted")] * 7)
    assert ex.status == "failed" and "ran out of time" in ex.failure.message


def test_a_cube_never_let_go_of_is_named_as_the_reason():
    ex, *_ = make(cfg=ExecutorConfig(3, 2.0, 5, 6, retries=0))
    to_place(ex)
    run(ex, [info(held=True, lift=0.1, outcome="not_released")] * 7)
    assert "never let go" in ex.failure.message


def test_a_place_retry_with_the_cube_still_in_hand_places_again():
    ex, pick, place = make()
    to_place(ex, pick, place)
    until_retry(ex, lambda: info(held=True, lift=0.1))
    assert ex.drain()[-1] == StepEvent(2, "running", "trying again")
    assert ex._mode == "place"
    ex.act(OBS, info(held=True, lift=0.1), SEEN)
    assert place.seen[-1] == 17 and not pick.seen


def test_a_place_retry_with_the_cube_on_the_floor_picks_it_up_first_then_places():
    ex, pick, place = make()
    to_place(ex, pick, place)
    ex.act(OBS, info(held=False, outcome="released_too_high"), SEEN, ended=True)   # dropped
    assert ex.drain()[-1] == StepEvent(2, "running", "trying again") and ex._mode == "refind" and not pick.seen
    run(ex, [info()] * 3)                                             # look again first: the cube is seen in 3 frames
    assert ex._mode == "regrasp" and pick.seen == [10]                # ... and the third call already picks
    run(ex, [info(held=True, lift=0.03)])
    assert pick.seen == [10, 10] and ex.phase == "pick"
    ex.act(OBS, info(held=True, lift=0.06), SEEN)                                  # up again: back to placing
    assert ex._mode == "place" and ex.phase == "place" and place.seen[-1] == 17
    ex.act(OBS, info(success=True, outcome="success"), SEEN)
    assert ex.status == "done"


def test_a_cube_that_cannot_be_picked_up_again_ends_the_plan():
    ex, *_ = make()
    to_place(ex)
    ex.act(OBS, info(outcome="toppled"), SEEN, ended=True)
    run(ex, [info()] * (3 + 11))
    assert ex.status == "failed" and "couldn't pick it up again" in ex.failure.message
    assert ex.failure.stage == "grasp"                 # PLACE's retry failed to pick the dropped block up


# ------------------------------------------------------------------- end
def test_cancel_stops_everything_and_the_executor_holds_still_afterwards():
    ex, pick, _ = make()
    to_pick(ex, pick)
    ex.cancel()
    assert ex.status == "cancelled" and ex.finished
    assert np.array_equal(ex.act(OBS, info(), SEEN), HOLD) and not pick.seen


def test_a_finished_plan_does_nothing_more():
    ex, *_ = make()
    to_place(ex)
    ex.act(OBS, info(success=True, outcome="success"), SEEN)
    ex.drain()
    assert np.array_equal(ex.act(OBS, info(), SEEN), HOLD) and ex.drain() == []


def test_steps_are_counted_for_the_duration_the_page_reports():
    ex, *_ = make()
    run(ex, [info()] * 3)
    assert ex.elapsed_steps == 3          # two holding steps for FIND, and PICK's first action, in the call that ended FIND


# ------------------------------------------------------- the open hand that stays against the cube
def test_an_open_hand_stuck_against_the_released_cube_is_lifted_off_it():
    ex, pick, place = make()
    to_place(ex, pick, place)
    stuck = info(held=False, outcome="not_released")
    acts = run(ex, [stuck] * (CFG.unstick_steps + 3))
    assert all(np.array_equal(a, UNSTICK) for a in acts[CFG.unstick_steps - 1:])     # the 6th stuck look: it rises, gripper open
    assert len(place.seen) == CFG.unstick_steps - 1                                   # the policy had its chance first
    ex.act(OBS, info(success=True, outcome="success"), SEEN)
    assert ex.status == "done"


def test_a_cube_still_held_is_not_unstuck_and_progress_resets_the_count():
    ex, pick, place = make(cfg=ExecutorConfig(3, 2.0, 10, 40, retries=1, unstick_steps=4))
    to_place(ex, pick, place)
    run(ex, [info(held=True, lift=0.05, outcome="not_released")] * 10)              # holding: the policy's business
    assert len(place.seen) == 10
    run(ex, [info(held=False, outcome="not_released")] * 3 + [info(held=False, outcome="not_at_rest")])
    run(ex, [info(held=False, outcome="not_released")] * 3)                          # the count started over
    assert len(place.seen) == 17 and ex._stuck == 3


# ------------------------------------------------- a retry that must pick looks again first (refind)
def test_a_failed_grasp_often_knocks_the_cube_away_so_the_retry_backs_out_and_looks_before_it_picks():
    ex, pick, _ = make()
    to_pick(ex, pick)
    until_retry(ex, info)
    pick.seen.clear()
    assert ex.wants_sight and ex.phase == "pick"
    acts = run(ex, [info()] * 2, HIDDEN)                              # the arm still hides the cube: back out of its way
    assert all(np.array_equal(a, CLEAR_VIEW) for a in acts) and not pick.seen
    run(ex, [info()], SEEN)                                           # seen once is not enough: a gap restarts the count
    run(ex, [info()], HIDDEN)
    assert ex._mode == "refind"
    assert np.array_equal(ex.act(OBS, info(), SEEN), HOLD)
    run(ex, [info()], SEEN)
    ex.act(OBS, info(), SEEN)
    assert ex._mode == "pick" and not ex.wants_sight and len(pick.seen) == 1


def test_only_find_and_looking_again_ask_for_sight():
    ex, pick, place = make()
    assert ex.wants_sight                                            # FIND
    to_place(ex, pick, place)
    assert not ex.wants_sight                                        # PLACE with the cube in hand


def test_a_cube_that_cannot_be_found_again_after_a_failed_grasp_ends_the_plan_with_that_reason():
    ex, *_ = make(cfg=ExecutorConfig(3, 2.0, 5, 5, retries=1))
    to_pick(ex)
    until_retry(ex, info)
    run(ex, [info()] * 60, HIDDEN)                                    # 2 s of looking, never seen
    assert ex.status == "failed" and "lost sight" in ex.failure.message and ex.failure.action == "PICK"
    assert ex.failure.stage == "perception"            # the PICK step failed because the camera lost the block


def test_a_cube_pushed_out_of_reach_ends_the_retry_at_once():
    ex, *_ = make()
    to_pick(ex)
    until_retry(ex, info)
    ex.act(OBS, info(), Sight(False, "I can't reach the red block: it is outside my workspace.", fatal=True))
    assert ex.status == "failed" and "outside my workspace" in ex.failure.message
