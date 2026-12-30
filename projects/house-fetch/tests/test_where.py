"""Stage 3: wheels that slip, markers on the floor, and what the robot makes of them."""

import itertools
import math

import mujoco
import numpy as np
import pytest

from house_fetch import base, gates, limits, where
from house_fetch.failures import Stop
from house_fetch.nav import GROW
from house_fetch.robot import labelled, run, wrap
from house_fetch.where import Slip, Where, read


def off(kit):
    now, pose = kit.world.base_pose(), kit.robot.pose
    return math.hypot(pose[0] - now[0], pose[1] - now[1]), abs(wrap(pose[2] - now[2]))


def test_every_surface_and_door_has_a_marker(house):
    names = [m.name for m in house.markers]
    assert set(house.surfaces) <= set(names)
    assert all(names.count(d) >= 2 for d in names if d not in house.surfaces)       # one on each side
    assert len({m.id for m in house.markers}) == len(house.markers)


def test_one_picture_gives_the_place_of_a_marker(bench, kit, house):
    bench.reset(1, slip=True)
    poses = [(m, p) for m in house.markers if m.name in house.surfaces
             for p in list(kit.robot.where.reading_poses(m.name))[:20] if kit.map.is_free(*p[:2])]
    assert {m.name for m, _ in poses} == set(house.surfaces)
    for m, (x, y, a) in poses[::4]:
        a += 0.1
        bench.reset(1, start=(x, y, a))
        c, s, dx, dy = math.cos(a), math.sin(a), m.x - x, m.y - y
        found = {k: (ahead, left, turned) for k, ahead, left, turned in read(kit.floor_camera)}
        ahead, left, turned = found[m.id]
        assert math.hypot(ahead - (c * dx + s * dy), left - (-s * dx + c * dy)) < 0.001
        assert abs(wrap(turned - (m.heading - a))) < math.radians(0.3)


@pytest.mark.parametrize("pose", [(6.5933, 7.03, 2.3474), (3.0145, 7.6797, 1.3387), (2.2952, 4.1788, -0.7931), (2.1484, 5.3001, -0.4808)])
def test_a_marker_far_away_does_not_mislead_the_robot(bench, kit, house, pose):
    """H40: one corner found a pixel off turned a marker by 5 degrees. After a long way without any, the robot believed it."""
    bench.reset(1, start=pose)
    w = Where(house, (pose[0] + 0.1, pose[1] - 0.05, pose[2] + math.radians(4)), lambda: kit.floor_camera, 1)
    w.p[:3, :3] = np.diag([0.1 ** 2, 0.1 ** 2, math.radians(4) ** 2])
    assert w.look() == 1
    off = math.hypot(w.x[0] - pose[0], w.x[1] - pose[1]) + abs(wrap(w.x[2] - pose[2])) * limits.BASE_RADIUS_M
    assert off < 0.3 * w.unsure() and off < 0.01


@pytest.mark.parametrize("name,pose,block,at", [
    ("kitchen_low_table", (6.7, 2.22, 1.047), "GREEN_BLOCK", (6.908, 2.663, 0.35)),
    ("floor_pick", (7.35, 6.45, 3.142), "RED_BLOCK", (6.829, 6.549, -2.09)),
    ("bed_1", (1.1, 6.175, 0.524), "BLUE_BLOCK", (1.812, 6.649, 0.44))])
def test_a_block_on_a_marker_does_not_turn_it(bench, kit, house, name, pose, block, at):
    """H42: a block that covers a bit of its white edge pulled the reading round by half a degree, the same way every time."""
    bench.reset(1, start=pose)
    w, m = kit.world, next(m for m in house.markers if m.name == name)
    i = w.block_q[block]
    w.data.qpos[i:i + 7] = at[0], at[1], house.block_size / 2, math.cos(at[2] / 2), 0, 0, math.sin(at[2] / 2)
    mujoco.mj_forward(w.model, w.data)
    (ahead, left, turned), = [r[1:] for r in read(kit.floor_camera) if r[0] == m.id]
    off, _ = Where._against(m, np.array([*pose, 0, 0]), ahead, left, turned)
    assert np.abs(off[:2]).max() < 0.0005 and abs(off[2]) < math.radians(0.15)


def test_a_marker_that_does_not_look_like_its_number_is_not_believed(bench, kit, house, monkeypatch):
    m = next(m for m in house.markers if m.name == "study_table")
    bench.reset(1, start=(m.x - 0.7 * math.cos(m.heading), m.y - 0.7 * math.sin(m.heading), m.heading))
    assert [r[0] for r in read(kit.floor_camera)] == [m.id]
    right = where._pattern
    monkeypatch.setattr(where, "_pattern", lambda marker: right(marker + 1))
    assert read(kit.floor_camera) == []


def test_the_wheels_are_two_percent_off_each_way():
    seen = {tuple(round(k, 3) for k in (s.distance, s.turning)) for s in map(Slip, range(40))}
    assert seen == {(a, b) for a in (0.98, 1.02) for b in (0.98, 1.02)}
    s, n = Slip(7), 400
    way = np.array([s(0.01, 0.0, 0.002) for _ in range(n)]).sum(0)
    assert way[0] == pytest.approx(0.01 * n * s.distance, abs=0.02)
    assert way[2] == pytest.approx(0.002 * n * s.turning, abs=0.04)


def test_the_robot_plans_with_its_own_estimate_and_corrects_it(bench, kit, house):
    bench.reset(15001, slip=True)
    s = house.surfaces["study_table"]
    run(kit.robot, labelled("navigation", base.go_to_surface(kit.robot, kit.map, s)))
    bench.referee.check()                                    # never further off than it claims, on any step
    assert bench.referee.off_m > 0.02                        # it was off on the way ...
    far, turn = off(kit)
    assert far < 0.01 and turn < math.radians(2)             # ... and is not at the table
    assert kit.robot.where.names[-1] == "study_table"


def test_every_arrival_is_within_a_centimetre():
    r = gates.arrive(15300)
    assert r.ok, r


def test_one_marker_is_enough_after_a_long_way(house):
    """H12: 6 degrees off, one reading from the side: the estimate must land where the robot is."""
    m = house.markers[0]
    truth = np.array([m.x - 0.9 * math.cos(m.heading + 0.4), m.y - 0.9 * math.sin(m.heading + 0.4), m.heading + 0.2])
    w = Where(house, (truth[0] + 0.15, truth[1] - 0.10, truth[2] + math.radians(6)), lambda: None, 1)
    w.p[:3, :3] = np.diag([0.1 ** 2, 0.1 ** 2, math.radians(4) ** 2])
    c, s, d = math.cos(truth[2]), math.sin(truth[2]), np.array([m.x, m.y]) - truth[:2]
    assert w._correct(m.id, c * d[0] + s * d[1], -s * d[0] + c * d[1], wrap(m.heading - truth[2]))
    assert np.linalg.norm(w.x[:2] - truth[:2]) < 0.005
    assert np.linalg.norm(w.x[:2] - truth[:2]) < w.unsure() < 0.05


def test_a_reading_that_cannot_be_right_is_not_believed(house):
    m = house.markers[0]
    w = Where(house, (m.x - 0.8, m.y, m.heading), lambda: None, 1)
    before = w.x.copy()
    assert not w._correct(m.id, 0.8, 1.5, 0.0)
    assert np.array_equal(w.x, before)
    for _ in range(where.CONVINCED + 1):                     # but the same news again and again is
        done = w._correct(m.id, 0.8, 0.5, 0.0)
    assert done


def test_a_step_with_the_arm_out_never_waits_for_a_turn(bench, kit, house):
    """H11: a marker read during the step changes the heading it believes; with the arm out it may not turn."""
    r = gates.fetch(20019, surface="bedside_1", stage=3)
    assert r.ok, r


def test_without_markers_it_slows_down_and_stops(bench, kit, house, monkeypatch):
    bench.reset(15002, slip=True)
    monkeypatch.setattr(where, "read", lambda camera: [])
    r, fast, changes, last = kit.robot, [], [], np.zeros(3)

    def watch(r):
        fast.append((r.where.blind, math.hypot(*r.velocity[:2])))
        changes.append(math.hypot(*(r.velocity - last)[:2]) / limits.TICK_S)
        last[:] = r.velocity
    r.watch.append(watch)
    try:
        with pytest.raises(Stop, match="sure of its place only to .* cm here: no floor marker seen for") as at_the_door:
            run(r, labelled("navigation", base.go_to_surface(r, kit.map, house.surfaces["bedside_1"])))
        a, b = kit.map.nearest_free(2.2, 2.6), kit.map.nearest_free(3.4, 2.6)
        bench.reset(15002, slip=True, start=(*a, 0.0))
        with pytest.raises(Stop, match="no floor marker seen for 6 m") as in_the_open:
            for _ in range(4):
                run(r, labelled("navigation", base.go_to(r, kit.map, b, 0.0)))
                run(r, labelled("navigation", base.go_to(r, kit.map, a, 0.0)))
        assert np.abs(last).max() < 0.01                             # it brakes in time instead of stopping dead (H24)
        bench.reset(15002, slip=True, start=(*a, 0.0))
        r.where.blind = r.where.alone = 5.8
        with pytest.raises(Stop, match="no floor marker seen for 6 m"):
            run(r, base.straight(r, *b, 0.0))
        assert np.abs(last).max() < 0.01                             # on every kind of movement (H30)
    finally:
        r.watch.pop()
    assert at_the_door.value.label == in_the_open.value.label == "navigation"
    assert max(changes) <= limits.ACCEL + 1e-6
    slow = limits.BLIND_SLOW_M + (limits.SPEED_EMPTY ** 2 - limits.SPEED_BLIND ** 2) / (2 * limits.ACCEL) + 0.1  # braking takes a while
    assert max(v for b, v in fast if b > slow) <= limits.SPEED_BLIND + 1e-9
    assert max(v for b, v in fast if b < limits.BLIND_SLOW_M) > 0.8 * limits.SPEED_EMPTY


def test_a_marker_read_while_it_brakes_lets_it_go_on(bench, kit, house, monkeypatch):
    """H58: unsure of its place it began to brake, then read the next marker, and gave up all the same."""
    bench.reset(15002, slip=True)
    read, must_stop, covered = where.read, base.must_stop, [True]

    def watched(*a, **k):
        why = must_stop(*a, **k)
        covered[0] &= not why                                        # the lens is free from the moment it brakes
        return why
    monkeypatch.setattr(where, "read", lambda camera: [] if covered[0] else read(camera))
    monkeypatch.setattr(base, "must_stop", watched)
    run(kit.robot, base.go_to_surface(kit.robot, kit.map, house.surfaces["bedside_1"]))
    assert not covered[0] and kit.robot.where.read > 0


def test_it_goes_no_faster_before_it_faces_its_way(bench, kit, house, monkeypatch):
    """H59: going home with a block it passed a marker still half turned, did not see it, and drove 3.8 m by its wheels alone."""
    r, blind = kit.robot, []
    bench.reset(16001, slip=True)
    run(r, base.go_to_surface(r, kit.map, house.surfaces["floor_pick"]))
    monkeypatch.setattr(type(r), "gripping", lambda self: True)     # as with a block in its hand
    monkeypatch.setattr(r, "carrying", "RED_BLOCK")
    monkeypatch.setattr(r, "watch", [*r.watch, lambda r: blind.append(r.where.blind)])
    run(r, base.go_to_surface(r, kit.map, house.surfaces["drop_table"]))
    assert max(blind) < limits.BLIND_SLOW_M


def test_a_surface_is_entered_only_right_after_its_marker(bench, kit, house, monkeypatch):
    s = house.surfaces["kitchen_low_table"]
    bench.reset(15003, slip=True, start=(*kit.map.park(s), s.heading + math.pi))
    kit.robot.where.blind = 2.0
    run(kit.robot, base.go_near(kit.robot, kit.map, s))
    assert kit.robot.where.blind <= where.FRESH_M
    monkeypatch.setattr(where, "read", lambda camera: [])
    kit.robot.where.blind = 2.0
    with pytest.raises(Stop, match="the floor marker of the kitchen low table was not seen"):
        run(kit.robot, base.go_near(kit.robot, kit.map, s))


@pytest.mark.parametrize("seed", [20055, 20061])
def test_an_empty_room_and_another_colour(seed, house):
    names = tuple(s.name for r in gates.FETCH_ROOMS for s in house.fetch_surfaces(r))
    r = gates.missing(seed, surfaces=names, stage=3)
    assert r.ok, r


@pytest.mark.parametrize("start", [None, (4.47, 0.48, 4.71), (3.90, 0.69, 4.11)])
def test_unsure_of_its_place_it_reads_a_marker_before_it_sets_off(bench, kit, house, monkeypatch, start):
    """After a person has turned it round and round at home, no marker is in sight: it goes to one first (H24)."""
    def lose(pose):
        bench.reset(15003, slip=True, start=pose)
        w = kit.robot.where
        w.p[:3, :3] += np.diag([0.02 ** 2, 0.02 ** 2, math.radians(4) ** 2])
        w.x[:3] += 0.03, -0.02, math.radians(5)
        kit.robot.pose = w.x[:3].copy()
        assert kit.robot.unsure() > 0.10
    lose(start)
    assert run(kit.robot, base.find_place(kit.robot, kit.map)) == ""
    far, turned = off(kit)
    assert kit.robot.unsure() < base.LOST_M and far < 0.02 and turned < math.radians(1.5)
    monkeypatch.setattr(where, "read", lambda camera: [])
    lose(start)
    assert run(kit.robot, base.find_place(kit.robot, kit.map)) == base.NO_MARKER


def test_after_much_turning_it_reads_a_marker_first(bench, kit):
    """H41: it knew its place to 4 cm, but its heading only to 7 degrees. Half a metre on, that was 11 cm."""
    bench.reset(15003, slip=True)
    w = kit.robot.where
    w.p[2, 2] = math.radians(2.2) ** 2
    assert w.unsure() < base.LOST_M and not base._sure_enough(w)
    assert run(kit.robot, base.find_place(kit.robot, kit.map)) == ""
    assert w.read > 0 and base._sure_enough(w)


def test_with_slipping_wheels_routes_keep_to_the_middle(kit, house):
    """H43: the shortest way touches the least distance allowed, all along a bed. Where there is room, it now keeps 7 cm more."""
    ends = {**{n: kit.map.park(s) for n, s in house.surfaces.items()}, "home": house.home[:2]}
    for a, b in itertools.permutations(ends, 2):
        short, roomy = (kit.map.route(ends[a], ends[b], limits.SPEED_EMPTY, k) for k in (False, True))
        assert np.allclose(roomy.xy[[0, -1]], [ends[a], ends[b]]) and roomy.length < 1.1 * short.length + 0.05, (a, b)
        room = np.array([kit.map.clearance(*p) for p in roomy.xy])
        assert room.min() > GROW - 0.01 and (len(room) < 60 or room[20:-20].min() > 0.44), (a, b)


@pytest.mark.parametrize("start", [(7.0, 2.6, math.pi / 2), (6.3, 2.75, 0.3), (7.3, 2.7, math.pi)])
def test_it_has_turned_before_it_stands_close_to_something(bench, kit, house, monkeypatch, start):
    """H43: across its corners the robot is 20 cm wider than straight on. It passed a bed at 19 mm while it was still turning."""
    bench.reset(15004, slip=True, start=start)
    monkeypatch.setattr(where, "read", lambda camera: [])
    r, s, spare = kit.robot, house.surfaces["counter_south"], []
    r.where.p[:2, :2] = np.eye(2) * 0.01 ** 2                       # 3 cm unsure: with its corner to the counter it has 4
    watch = [*r.watch]
    r.watch.append(lambda r: spare.append(float(kit.map.gaps(r.pose[None])[0]) - r.where.unsure()))
    try:
        run(r, base.go_to(r, kit.map, kit.map.park(s), s.heading))
    finally:
        r.watch = watch
    assert min(spare) > 0.02
    assert abs(wrap(r.pose[2] - s.heading)) < 0.01


def test_a_lens_that_is_clean_again_is_used_at_once(bench, kit, house, monkeypatch):
    """H44: standing still it did not look again, although the marker was right in front of it."""
    r, k = kit.robot, house.markers[0]
    bench.reset(15006, slip=True, start=(k.x - 0.6 * math.cos(k.heading), k.y - 0.6 * math.sin(k.heading), k.heading))
    r.where.p[:2, :2] += np.eye(2) * 0.09 ** 2
    with monkeypatch.context() as covered:
        covered.setattr(where, "read", lambda camera: [])
        for _ in range(100):
            r.tick()
        assert r.unsure() > 0.25
    for _ in range(60):
        r.tick()
    assert r.unsure() < 0.02 and off(kit)[0] < 0.005


@pytest.mark.parametrize("start,sigma,through", [((4.0, 4.3, 0.0), 0.03, True), ((3.3, 2.6, math.pi / 2), 0.06, False)])
def test_lost_it_stays_where_it_can_turn_round(bench, kit, house, monkeypatch, start, sigma, through):
    """H44: with its lens covered it stopped in a door, sure of its place to 27 cm: there a person could not move it on."""
    bench.reset(15007, slip=True, start=start)
    monkeypatch.setattr(where, "read", lambda camera: [])
    r = kit.robot
    r.where.p[:2, :2] = np.eye(2) * sigma ** 2
    drive = labelled("navigation", base.go_to(r, kit.map, (6.15, 5.9), math.pi / 2))
    if through:
        run(r, drive)
        assert r.pose[1] > 5.5 and r.unsure() > base.LOST_M
        return
    with pytest.raises(Stop, match="sure of its place only to"):
        run(r, drive)
    assert r.pose[1] > 3.0 and base._room_to_turn(kit.map, *r.pose[:2]) > r.where.room(r.unsure()) + 0.02


def test_out_of_a_corner_it_drives_before_it_turns(bench, kit, house):
    """H44: 5 cm unsure in the corner beside the drop table there is no room to turn, but there is to drive away."""
    bench.reset(15008, slip=True, start=(3.88, 0.45, -1.05))
    r, s, spare = kit.robot, house.surfaces["kitchen_low_table"], []
    r.where.p[:3, :3] = np.diag([0.011 ** 2, 0.011 ** 2, math.radians(0.95) ** 2])
    assert 0.045 < r.unsure() < base.LOST_M
    watch = [*r.watch]
    r.watch.append(lambda r: spare.append(float(kit.map.gaps(r.pose[None])[0]) - base.SURE * r.where.unsure()))
    try:
        run(r, base.go_to(r, kit.map, kit.map.park(s), s.heading))
    finally:
        r.watch = watch
    assert min(spare) > base.SPARE_M


def test_it_knows_how_unsure_it_will_be_further_on(house):
    """H41: the forecast is what the robot really claims once it is there."""
    now, later = (Where(house, (4.4, 0.7, 0.0), lambda: None, 1) for _ in range(2))
    for w in (now, later):
        for _ in range(300):
            w._wheels(0.0, 0.0, math.radians(1))
    assert now.unsure_then(now.x[:3])[0] == pytest.approx(now.unsure())
    for way, turn in ((0.3, 0.0), (0.5, 0.7), (0.3, -1.2)):
        for _ in range(50):
            later._wheels(way / 50, 0.0, turn / 50)
        assert now.unsure_then(later.x[:3])[0] == pytest.approx(later.unsure(), rel=0.1)
    assert later.unsure() > 2.5 * now.unsure()


def test_the_claim_is_honest(house):
    """Long ways on the wheels alone: the error stays within what the robot claims, and the claim is no wild guess (H25)."""
    rng, shares = np.random.default_rng(5), []
    for seed in range(300):
        w = Where(house, (4.4, 0.7, 0.0), lambda: None, seed)
        true, turn, steps = np.array([4.4, 0.7, 0.0]), rng.uniform(-math.pi, math.pi), int(rng.uniform(60, 400))
        for _ in range(steps):
            t = turn / steps
            true += 0.01 * math.cos(true[2] + t / 2), 0.01 * math.sin(true[2] + t / 2), t
            w._wheels(*w.slip(0.01, 0.0, t))
        shares.append(math.hypot(*(true[:2] - w.x[:2])) / w.unsure())
    assert max(shares) < gates.CLAIM_MOST and np.mean(np.array(shares) > 1) < 0.01 and np.median(shares) > 0.2
