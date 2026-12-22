"""R4: the arm reaches every allowed block safely, and the folded pose fits inside the driving circle."""

import math

import mujoco
import numpy as np
import pytest

from house_fetch import find, limits, motion
from house_fetch.arm import READY, TUCK, Arm, Hand
from house_fetch.failures import CannotMove, Stop
from house_fetch.perception import Seen
from house_fetch.robot import run
from house_fetch.world import fold_quarter, random_spot

SURFACES = ["drop_table", "kitchen_low_table", "bedside_1", "study_table", "counter_south", "bed_1", "floor_pick"]


@pytest.fixture(scope="module")
def arm():
    return Arm()


def test_folded_with_a_block_fits_the_driving_circle(kit):
    w = kit.world
    m, d = w.model, w.data
    d.qpos[w.base_q], d.qpos[w.arm_q] = 0, TUCK
    mujoco.mj_kinematics(m, d)
    far = 0.0
    for g in np.nonzero(w.is_robot & (m.geom_group == 3))[0]:
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            k = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k] + m.mesh_vertnum[k]]
        else:
            v = m.geom_size[g] * np.array([[a, b, c] for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)])
        p = v @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g]
        far = max(far, float(np.hypot(p[:, 0], p[:, 1]).max()))
    assert far <= limits.BASE_RADIUS_M + 0.002                      # the corners of the base are the widest part
    assert np.hypot(*d.site_xpos[w.pinch][:2]) + 0.06 < limits.BASE_RADIUS_M


def test_the_camera_numbers_match_the_model(kit):
    w = kit.world
    m, d = w.model, w.data
    d.qpos[w.arm_q] = READY
    mujoco.mj_kinematics(m, d)
    mujoco.mj_camlight(m, d)
    r = d.site_xmat[w.pinch].reshape(3, 3)
    assert np.allclose(r.T @ (d.cam_xpos[w.wrist_cam] - d.site_xpos[w.pinch]), find.EYE, atol=2e-4)
    assert np.allclose(r.T @ d.cam_xmat[w.wrist_cam].reshape(3, 3), np.diag([-1, 1, -1]), atol=1e-3)
    assert 2 * find.HALF_FOV == pytest.approx(math.radians(m.cam_fovy[w.wrist_cam]), abs=1e-4)


@pytest.mark.parametrize("name", SURFACES)
def test_every_allowed_block_can_be_picked_from_somewhere(kit, name):
    """Failure H2: 2 of 300 bedside blocks had 'no place to stand', because the arm's spare joint had not settled."""
    s, rng = kit.house.surfaces[name], np.random.default_rng(2)
    spots = [random_spot(rng, s) for _ in range(60)]
    spots += [(x, y, a) for x in s.spawn[::2] for y in s.spawn[1::2] for a in np.radians([0, 45, -45, 22])]
    if name == "bedside_1":
        spots += [(2.865, 8.673, math.pi / 2 - math.radians(20.8)), (2.827, 8.710, math.pi / 2 - math.radians(22.7))]
    for x, y, yaw in spots:
        find.stance(kit, s, Seen("RED_BLOCK", x, y, 0.0, fold_quarter(yaw), True, 999))        # raises Stop if there is none


def test_solutions_are_settled(arm):
    """The same hand pose gives the same joints, whatever the search started from nearby (H2)."""
    rng = np.random.default_rng(1)
    for _ in range(40):
        h = Hand(rng.uniform(.38, .6), rng.uniform(-.1, .1), rng.uniform(.5, .7), rng.uniform(-.7, .7), rng.choice([0, .5]))
        q = arm.solve(h)
        p, r = arm.error(q, h)
        assert p < 0.001 and r < math.radians(0.5)
        again = arm.descend(h, q + rng.normal(0, 0.05, 7))
        assert np.abs(again - q).max() < math.radians(2)


def test_out_of_reach_is_said_before_anything_moves(kit):
    r = kit.robot
    before = r.q.copy()
    with pytest.raises(CannotMove, match="reach"):
        run(r, motion.reach(kit, Hand(1.2, 0.0, 0.5)))
    assert np.array_equal(before, r.q)


def test_the_collision_check_knows_furniture_and_the_held_block(kit):
    table = kit.house.surfaces["kitchen_low_table"]
    pose = np.array(find.stand(table, 0.0))
    q = kit.robot.arm.solve(Hand(0.5, 0.0, table.height + table.grip_height))
    assert kit.check.clash(pose, q) is None
    low = kit.robot.arm.solve(Hand(0.5, 0.0, table.height + 0.02))
    assert "kitchen_low_table" in kit.check.clash(pose, low)
    down = ("RED_BLOCK", np.array([0.0, 0.0, 0.03]), np.eye(3))
    up = kit.robot.arm.solve(Hand(0.5, 0.0, table.height + 0.10))
    assert kit.check.clash(pose, up, down) is None
    assert "RED_BLOCK" in kit.check.clash(pose, kit.robot.arm.solve(Hand(0.5, 0.0, table.height + table.grip_height - 0.002)), down)


def test_the_arm_never_moves_faster_than_its_limits(kit):
    r, w = kit.robot, kit.world
    path = []
    r.watch.append(lambda _: path.append(r.q.copy()))
    try:
        run(r, motion.reach(kit, Hand(0.40, 0.0, 0.9, 0.0, 0.5)))
        fast = len(path)
        run(r, motion.line(kit, Hand(0.45, 0.1, 0.8, 0.3, 0.2)))
        run(r, motion.tuck(kit))
    finally:
        r.watch.pop()
    q = np.array(path)
    assert np.abs(np.diff(q, axis=0)).max() <= limits.JOINT_SPEED * limits.TICK_S + 1e-9
    hand = np.array([r.arm.fk(x)[0] for x in q[fast:-120]])
    assert np.linalg.norm(np.diff(hand, axis=0), axis=1).max() <= 2 * limits.HAND_SPEED * limits.TICK_S * 1.02
    assert r.tucked() and w.forbidden() is None


def test_folding_from_over_the_counter_goes_back_first(kit):
    from house_fetch import gates
    b = gates.bench()
    p = gates.hold(b, 10003, "counter_south")
    run(kit.robot, motion.tuck(kit))
    assert kit.robot.tucked() and kit.robot.carrying == p.block


def test_a_lost_block_stops_the_robot_with_carry(kit):
    from house_fetch import gates
    from house_fetch.robot import labelled, wait
    b = gates.bench()
    p = gates.hold(b, 10004, "bedside_1")
    r = kit.robot
    i, v = kit.world.block_q[p.block], kit.world.block_v[p.block]
    kit.world.data.qpos[i:i + 3] = [1.0, 0.8, 0.02]                 # taken out of the hand
    kit.world.data.qvel[v:v + 6] = 0
    r.fingers(1.0)
    with pytest.raises(Stop, match="no longer between the fingers") as e:
        run(r, labelled("carry", wait(3)))
    assert e.value.label == "carry" and r.carrying is None and not r.moving()


def test_the_arm_follows_its_command(kit):
    """Failures H4 and H6: the hand trailed its command by up to 26 mm and cut corners."""
    r, worst = kit.robot, [0.0]
    r.watch.append(watch := lambda r: worst.append(float(np.linalg.norm(r.arm.fk(r.joints())[0] - r.arm.fk(r.q)[0]))))
    try:
        kit.robot.reset()
        for hand in (Hand(0.42, 0.0, 1.05, 0.0, math.radians(45)), Hand(0.5, 0.2, 0.7, 0.5, 0.5), Hand(0.45, -0.2, 0.6)):
            run(r, motion.reach(kit, hand))
        run(r, motion.line(kit, Hand(0.45, 0.2, 0.75, 0.6)))
        run(r, motion.tuck(kit))
    finally:
        r.watch.remove(watch)
    assert max(worst) < 0.0035


def test_checked_paths_keep_their_clearance(kit):
    """Failure H7: MuJoCo's first filter has a margin of its own; without it the clearance was skipped for some pairs."""
    from house_fetch.kit import CLEARANCE_M

    s = kit.house.surfaces["counter_south"]
    pose = np.array([*s.approach, s.heading])
    q = kit.robot.arm.solve(find.look_hand(s, 0.5, 0.5, 0.0), TUCK)
    path = motion.joint_path(kit, TUCK, q, pose)
    m, d = kit.world.model, kit.check.data
    robot = [g for g in np.nonzero(kit.world.is_hand)[0] if m.geom_contype[g] or m.geom_conaffinity[g]]
    closest = 1.0
    for joints in path:
        assert kit.check.clash(pose, joints) is None
        closest = min(closest, *(mujoco.mj_geomDistance(m, d, g, m.geom(s.name).id, 0.2, np.zeros(6)) for g in robot))
    assert CLEARANCE_M - 5e-4 <= closest < 0.1


def test_the_check_knows_closed_fingers(kit):
    """Failure H5: closed on a block the fingertips reach 12 mm lower than open."""
    q = kit.robot.arm.solve(Hand(0.45, 0.0, 0.045), READY)
    pose = np.array([2.5, 3.0, 0.0])
    assert kit.check.clash(pose, q) is None
    assert "floor" in (kit.check.clash(pose, q, closed=True) or "")


def test_a_jolt_does_not_make_the_arm_swing(kit):
    """H15: one step of full speed in joint 3 with the wrist at its limit made the motors overshoot, and the block flew."""
    w = kit.world
    q = np.radians([0, 21.4, 180.6, -38.9, -0.3, -119.7, 90.3])
    w.data.qpos[w.arm_q] = q
    mujoco.mj_forward(w.model, w.data)
    base, off = np.array(w.base_pose()), 0.0
    jolt = np.radians([27, 3, -57, 4, 24, -1, -14]) * limits.TICK_S
    for i in range(100):
        dq = jolt if i % 10 == 0 else -jolt if i % 10 == 1 else np.zeros(7)
        w.advance(np.r_[base, np.zeros(3), q, dq, 1.0])
        q = q + dq
        off = max(off, float(np.abs(w.data.qpos[w.arm_q] - q).max()))
    assert math.degrees(off) < 1.0
    assert np.abs(w.data.qvel[w.arm_v]).max() < math.radians(5)


def test_no_joint_is_told_to_go_onto_its_hard_stop(arm, kit):
    m = kit.world.model
    for name, q in {"tuck": TUCK, "ready": READY, "wrist": arm.descend(Hand(0.42, 0.0, 0.87, 0.0, 0.0), READY)}.items():
        for j, a in zip(arm_joints(m), q, strict=True):
            if m.jnt_limited[j]:
                assert m.jnt_range[j][0] + math.radians(0.9) < a < m.jnt_range[j][1] - math.radians(0.9), name


def arm_joints(m):
    return [m.joint(f"joint_{i}").id for i in range(1, 8)]


def test_by_hand_the_spare_motion_is_slow(arm):
    """At the wrist's limit the joints may not jump through the one motion that leaves the hand where it is (H15)."""
    q = arm.descend(Hand(0.42, 0.0, 0.86, 0.0, 0.0), READY)
    q = q + np.radians([3, 0, -6, 0, 3, 0, 0])                         # away from where the solver likes to be
    q = arm.descend(Hand(*arm.fk(q)[0], 0.0, 0.0), q, drift=0.0)
    drift = math.radians(10) * limits.TICK_S
    for i in range(1, 6):
        new = arm.descend(Hand(0.42 + 0.001 * i, 0.0, 0.86, 0.0, 0.0), q, 12, drift)
        if new is None:
            return
        assert np.abs(new - q)[[0, 2, 4]].max() < 3 * drift
        q = new


def test_an_arm_that_is_not_where_it_was_told_to_be_stops_the_robot(kit):
    r = kit.robot
    r.tick()
    kit.world.data.qpos[kit.world.arm_q[3]] += math.radians(5)
    with pytest.raises(Stop, match="degrees from where it was told to be"):
        r.tick()
