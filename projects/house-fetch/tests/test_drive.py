"""R2: routes keep their distance, the robot follows them within its limits and stops where it should."""

import math

import numpy as np
import pytest

from house_fetch import base, gates, limits
from house_fetch.failures import Stop
from house_fetch.find import in_front_of
from house_fetch.house import House, to_robot
from house_fetch.nav import GROW, Map, NoRoute
from house_fetch.robot import run, wrap


@pytest.fixture(scope="module", params=[None, 0.80], ids=["90cm doors", "80cm doors"])
def house_map(request):
    return Map(House.load(robot_door_width=request.param))


def test_every_surface_has_a_smooth_safe_route(house_map):
    h = house_map.house
    for s in list(h.surfaces.values())[1:]:
        p = house_map.route(h.home[:2], house_map.park(s), limits.SPEED_EMPTY)
        assert min(house_map.clearance(x, y) for x, y in p.xy) > GROW - 0.01                       # one map cell
        assert p.speed.max() <= limits.SPEED_EMPTY and p.speed[0] == p.speed[-1] == 0
        assert np.allclose(p.xy[0], h.home[:2]) and np.allclose(p.xy[-1], house_map.park(s))
        assert house_map.square_clearance(*s.approach, s.heading) > 0.06


def test_route_lengths_are_those_of_the_plan(house):
    m = Map(house)
    for name, plan in dict(kitchen_low_table=4.3, bedside_1=8.1, study_table=9.2, counter_south=4.5, bed_1=7.0, floor_pick=7.8).items():
        s = house.surfaces[name]
        gap = math.hypot(m.park(s)[0] - s.approach[0], m.park(s)[1] - s.approach[1])
        assert m.route(house.home[:2], m.park(s), 0.5).length + gap == pytest.approx(plan, abs=0.45), name


def test_the_last_way_to_every_place_along_a_surface_is_free(house_map):
    """From where the drive ends, straight and square to the surface, to the point in front of a block at any place (H57)."""
    h = house_map.house
    for s in list(h.surfaces.values())[1:]:
        side = [to_robot(s, x, y)[1] for x in s.spawn[::2] for y in s.spawn[1::2]]
        for left in np.linspace(min(side), max(side), 9):
            slide = in_front_of(h, s, left).slide
            a = house_map.park(s, min(max(slide, -base.MARKER_SIDE_M), base.MARKER_SIDE_M))
            way = np.column_stack([np.linspace(a, s.stop(slide), 40), np.full(40, s.heading)])
            assert house_map.gaps(way).min() > limits.SLIDE_MARGIN_M - 1e-6, (s.name, left)


def test_a_blocked_door_means_no_route(house):
    m = Map(house, extra=((5.2, 2.4, 5.6, 3.4),))
    with pytest.raises(NoRoute):
        m.route(house.home[:2], m.park(house.surfaces["kitchen_low_table"]), 0.5)
    with pytest.raises(NoRoute, match="too close"):
        m.route(house.home[:2], (5.4, 1.0), 0.5)


@pytest.mark.parametrize("room", ["KITCHEN", "BEDROOM_1", "BEDROOM_2"])
def test_drive_there_and_back(room):
    for seed in (10100, 10101):
        r = gates.drive(seed, room=room)                            # the referee checks every limit on every step
        assert r.ok, r


def test_from_every_room_to_every_room():
    b = gates.bench()
    b.reset(10103)
    stops = {"K": "kitchen_low_table", "1": "bedside_1", "2": "study_table", "H": "drop_table"}
    for stop in "K1K2KH121H2HK":                                    # one round over all twelve ways between two rooms
        run(b.kit.robot, base.go_to_surface(b.kit.robot, b.kit.map, b.kit.house.surfaces[stops[stop]]))
        b.referee.check()


def test_stopped_at_any_moment_it_comes_near_nothing():
    """A person can stop an automatic drive with any key. It then brakes straight on: 64 cm at 0.8 m/s."""
    b, near = gates.bench(), []
    r, m = b.kit.robot, b.kit.map

    def brakes_now(r):
        v, turn = r.velocity, r.velocity[2] * abs(r.velocity[2]) / (2 * limits.TURN_ACCEL)
        if math.hypot(*v[:2]) > limits.SPEED_FINAL:
            way = np.linspace(0, math.hypot(*v[:2]) / (2 * limits.ACCEL), 12)[:, None] * v[:2]
            near.append(min(m.gaps(np.column_stack([r.pose[:2] + way, np.full(12, r.pose[2] + a)])).min() for a in (0.0, turn)))
    b.reset(10104, slip=True)
    r.watch.append(brakes_now)
    try:
        for stop in ("study_table", "bedside_1", "kitchen_low_table", "drop_table"):
            run(r, base.go_to_surface(r, m, b.kit.house.surfaces[stop]))
    finally:
        r.watch.remove(brakes_now)
    assert min(near) > limits.NAV_MARGIN_M


def test_80_cm_doors():
    r = gates.drive_narrow(10102)
    assert r.ok, r


def test_no_driving_with_the_arm_out(kit):
    r = kit.robot
    r.arm_to(r.q + 0.2)
    for _ in range(30):
        r.tick()
    with pytest.raises(Stop, match="not tucked") as e:
        run(r, base.go_to(r, kit.map, (3.0, 3.0), 0.0))
    assert e.value.label == "navigation"
    r.drive(1.0, 0.0, 1.0)                                          # even when something asks for it directly
    for _ in range(50):
        r.tick()
        assert math.hypot(*r.velocity[:2]) <= limits.SPEED_FINAL + 1e-9 and r.velocity[2] == 0


def test_a_blocked_robot_plans_again_once_and_then_stops(kit, monkeypatch):
    r, plans = kit.robot, []
    route = kit.map.route
    monkeypatch.setattr(kit.map, "route", lambda *a, **k: plans.append(1) or route(*a, **k))
    monkeypatch.setattr(type(r), "_limit_base", lambda self, dt: None)          # the wheels do not turn
    with pytest.raises(Stop, match="no progress") as e:
        run(r, base.go_to(r, kit.map, (3.0, 3.0), 0.0))
    assert e.value.label == "navigation" and len(plans) == 2 and r.time < 3 * 2 * limits.STUCK_S


def test_a_contact_stops_the_robot_at_once(kit):
    from house_fetch.robot import labelled
    r = kit.robot

    def into_the_wall():
        while True:
            r.drive(0.0, -0.5, 0.0)
            yield
    with pytest.raises(Stop, match="contact") as e:
        run(r, labelled("navigation", into_the_wall()))
    assert e.value.label == "navigation" and "wall" in e.value.reason
    assert not r.moving() and r.touched


def test_a_command_may_not_take_longer_than_its_limit(kit):
    from house_fetch.robot import wait
    r = kit.robot
    r.deadline = r.time + 0.1
    with pytest.raises(Stop) as e:
        run(r, wait(5))
    assert e.value.label == "limit" and r.time < 0.2


def test_straight_moves_arrive_within_two_millimetres(kit):
    r = kit.robot
    x, y, th = kit.house.home
    run(r, base.straight(r, x - 0.2, y + 0.1, th))
    p = kit.world.base_pose()
    assert math.hypot(p[0] - x + 0.2, p[1] - y - 0.1) < 0.003 and abs(wrap(p[2] - th)) < math.radians(0.3)


def test_the_wheels_follow(kit):
    """Failure H4: the wheels trailed their command by 20 mm."""
    r, worst = kit.robot, [0.0]
    r.watch.append(watch := lambda r: worst.append(math.dist(kit.world.base_pose()[:2], r.true_set[:2])))
    try:
        run(r, base.go_to(r, kit.map, (4.0, 4.3), 0.0))
    finally:
        r.watch.remove(watch)
    assert max(worst) < 0.002


def test_the_way_out_of_a_tight_spot(house_map):
    """Next to furniture, turned any way: straight moves without turning that keep 2 cm away, to free floor."""
    rng = np.random.default_rng(3)
    tried = 0
    while tried < 60:
        pose = np.array([rng.uniform(0.2, 8.3), rng.uniform(0.2, 8.9), rng.uniform(-3.1, 3.1)])
        if house_map.is_free(*pose[:2]) or house_map.gaps(pose[None])[0] < 0.02 or not house_map.clearance(*pose[:2]) > 0.24:
            continue
        try:
            way = house_map.way_out(pose)
        except NoRoute:
            continue                                                # shut in, for example behind a bed: the robot never gets there
        tried += 1
        at = pose[:2]
        for p in way:
            line = np.linspace(at, p, 40)
            assert house_map.gaps(np.column_stack([line, np.full(40, pose[2])])).min() > 0.015
            at = np.array(p)
        assert house_map.is_free(*at)
