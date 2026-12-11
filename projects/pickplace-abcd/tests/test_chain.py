"""The full chain (Phase 6): pick at a, carry to b, place in b's zone, and the final check that the block is at b
and nowhere else. Plus F10: a cube that stays on a finger after the gripper opens is let go of again.

Failure cases are injected (seed outcomes do not replay the same way on every machine, F6)."""

import numpy as np
import pybullet as p
import pytest
from pickplace.config import load_config, project_path

import pickplace_abcd.equivalence as E
from pickplace_abcd.cameras import FindResult
from pickplace_abcd.chain import ABCDChain
from pickplace_abcd.env import StationPickPlaceEnv
from pickplace_abcd.frames import to_world
from pickplace_abcd.release import LET_GO_DEPTH, LET_GO_TRIES, Episode, LetGoController
from pickplace_abcd.world import drop_zone

SEED = 18000          # tuning seed


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def models(cfg):
    ev = E.live_evaluate()
    return (ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"]))),
            ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["place_skill"]))))


@pytest.fixture(scope="module")
def chain(cfg, models):
    env = StationPickPlaceEnv(cfg, station="STATION_A", obs_source="perception")
    yield ABCDChain(env, *models)
    env.close()


def _move_block_to(env, station: str):
    """Teleport the block (world frame) onto ``station``'s drop-zone centre."""
    lay, sc = env.layout, env.scene.world
    s = lay.station(station)
    c = drop_zone(lay, s).center
    w = to_world(np.r_[c, env.cfg.object.size / 2], s.theta)
    p.resetBasePositionAndOrientation(sc.object_id, w, (0, 0, 0, 1), physicsClientId=sc.client)
    sc.step(10)


# ---------------------------------------------------------------------- the chain
def test_planned_place_ends_with_the_block_at_b_only(chain, cfg):
    ep = chain.run("STATION_A", "STATION_C", SEED)
    assert ep.outcome == "success" and ep.phase == "done", ep
    assert ep.at_stations == ["STATION_C"] and ep.seen_at == ["STATION_C"]
    assert ep.place["distance_to_goal_mm"] < 1000 * cfg.place.goal_tolerance


def test_learned_place_runs_from_the_hand_over(chain):
    ep = chain.run("STATION_B", "STATION_D", SEED, place="learned")
    assert ep.outcome == "success" and ep.phase == "done", ep
    assert ep.at_stations == ["STATION_D"] and ep.seen_at == ["STATION_D"]


def test_learned_place_stays_off_the_back_stations(chain):
    with pytest.raises(ValueError, match="D5b"):
        chain.run("STATION_A", "STATION_B", SEED, place="learned")
    with pytest.raises(ValueError):
        chain.run("STATION_A", "STATION_B", SEED, place="dropped")


def test_place_failure_is_labelled_place(chain, monkeypatch):
    monkeypatch.setattr(chain.release, "place",
                        lambda *a, **k: Episode("place_unreachable", gave_up="place_unreachable"))
    ep = chain.run("STATION_D", "STATION_A", SEED)
    assert (ep.outcome, ep.phase, ep.reason) == ("place", "place", "place_unreachable"), ep


def test_final_check_catches_a_block_at_another_station(chain):
    ep = chain.run("STATION_A", "STATION_D", SEED)
    assert ep.outcome == "success", ep
    env = chain.env
    _move_block_to(env, "STATION_B")
    zone = drop_zone(env.layout, env.layout.station("STATION_D"))
    ep.outcome, ep.phase = "success", ""
    ep = chain._final_check(ep, "STATION_D", zone)
    assert (ep.outcome, ep.phase) == ("place", "check") and ep.at_stations == ["STATION_B"], ep


def test_final_check_needs_the_robot_to_see_it_at_b(chain, monkeypatch):
    ep = chain.run("STATION_C", "STATION_A", SEED)
    assert ep.outcome == "success", ep
    found = chain.env.cameras.find()
    monkeypatch.setattr(chain.env.cameras, "find", lambda: FindResult({k: None for k in found.hits}))
    zone = drop_zone(chain.layout, chain.layout.station("STATION_A"))
    ep.outcome, ep.phase = "success", ""
    ep = chain._final_check(ep, "STATION_A", zone)
    assert (ep.outcome, ep.phase) == ("perception", "check"), ep


# ---------------------------------------------------------------------- F10: let go of a cube that stays on a finger
class _FakeCtl:
    def __init__(self):
        self.calls, self.z = [], 0.025

    def actuate_gripper(self, closed, steps=None, on_step=None):
        self.calls.append(("close" if closed else "open",))

    def move_linear(self, position, yaw=0.0, *a, **k):
        self.calls.append(("move", round(float(position[2]), 4), yaw))
        self.z = float(position[2])
        return True

    def ee_position(self):
        return np.array([0.5, 0.0, self.z])


class _FakeScene:
    def __init__(self, stuck_opens):
        self.stuck = stuck_opens

    def finger_contacts(self):
        if self.stuck > 0:
            self.stuck -= 1
            return (True, False)
        return (False, False)


def test_f10_free_cube_is_let_go_once(cfg):
    ctl = _FakeCtl()
    lg = LetGoController(ctl, _FakeScene(0), cfg)
    lg.move_linear(np.array([0.5, 0.0, 0.025]), 0.3)
    lg.actuate_gripper(False)
    assert ctl.calls[1:] == [("open",)] and lg.let_go_retries == 0
    lg.actuate_gripper(True)                    # closing is never checked
    assert ctl.calls[-1] == ("close",)


def test_f10_cube_on_a_finger_is_closed_on_lowered_and_let_go_again(cfg):
    ctl = _FakeCtl()
    lg = LetGoController(ctl, _FakeScene(1), cfg)
    lg.move_linear(np.array([0.5, 0.0, 0.025]), 0.3)
    lg.actuate_gripper(False)
    down = round(0.025 - cfg.place.place_z_offset - LET_GO_DEPTH, 4)
    assert ctl.calls[1:] == [("open",), ("close",), ("move", down, 0.3), ("open",)]
    assert lg.let_go_retries == 1


def test_f10_retries_are_bounded(cfg):
    ctl = _FakeCtl()
    lg = LetGoController(ctl, _FakeScene(99), cfg)
    lg.actuate_gripper(False)
    assert lg.let_go_retries == LET_GO_TRIES
    assert sum(c == ("open",) for c in ctl.calls) == 1 + LET_GO_TRIES


def test_f10_cube_hung_on_a_finger_in_the_real_place_ends_at_b(chain, monkeypatch):
    """The live place with the snag injected: the first open leaves the cube fixed to a finger (a constraint, the
    collision artefact's effect); the re-close re-centres it (the constraint is removed)."""
    sc = chain.env.scene.world
    ctl = chain.release.let_go._ctl
    orig, state = ctl.actuate_gripper, {"opens": 0, "cid": None, "placing": False}

    def actuate(closed, steps=None, on_step=None):
        if closed and state["cid"] is not None:
            p.removeConstraint(state["cid"], physicsClientId=sc.client)
            state["cid"] = None
        orig(closed, steps, on_step)
        if not closed and state["placing"]:
            state["opens"] += 1
            if state["opens"] == 1:            # hang the cube on finger 9 where it is now
                fpos, forn = p.getLinkState(sc.robot_id, 9, physicsClientId=sc.client)[4:6]
                cpos, corn = p.getBasePositionAndOrientation(sc.object_id, physicsClientId=sc.client)
                inv = p.invertTransform(fpos, forn)
                rel = p.multiplyTransforms(*inv, cpos, corn)
                state["cid"] = p.createConstraint(sc.robot_id, 9, sc.object_id, -1, p.JOINT_FIXED, (0, 0, 0),
                                                  rel[0], (0, 0, 0), rel[1], physicsClientId=sc.client)
                p.changeConstraint(state["cid"], maxForce=50, physicsClientId=sc.client)

    monkeypatch.setattr(ctl, "actuate_gripper", actuate)
    place = chain.release.placer.place

    def placing(*a, **k):
        state["placing"] = True
        return place(*a, **k)

    monkeypatch.setattr(chain.release.placer, "place", placing)
    fingers = sc.finger_contacts
    monkeypatch.setattr(sc, "finger_contacts", lambda: (True, False) if state["cid"] is not None else fingers())
    ep = chain.run("STATION_B", "STATION_C", SEED)
    assert ep.let_go_retries == 1, ep
    assert ep.outcome == "success" and ep.at_stations == ["STATION_C"], ep
