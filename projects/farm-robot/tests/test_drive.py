"""R2: the route, the robot's limits in a lane, its place from repeating floor markers, and every safe stop of the plan."""

import math

import numpy as np
import pytest
import yaml
from house_fetch import limits
from house_fetch.arm import TUCK
from house_fetch.failures import Stop
from house_fetch.robot import run

from farm_robot import drive, gates
from farm_robot.camera import FieldCamera
from farm_robot.drive import FieldRobot, move_arm, survey
from farm_robot.field import Field
from farm_robot.lanes import Leg, route
from farm_robot.world import PARK, FieldWorld


@pytest.fixture
def robot() -> FieldRobot:
    """In a field of 2 rows with 6 plants each, at its start place."""
    world = FieldWorld(Field.load(rows=2, plants_per_row=6), 10000, markers=1)
    world.reset()
    r = FieldRobot(world)
    r.start(10000)
    yield r
    r.floor.close()


def nothing(plant, leg):
    yield


def lane(robot: FieldRobot, row: int) -> list[int]:
    f = robot.world.field
    return [i for i, k in enumerate(f.markers) if k.y == f.lane_y(row)]


def stop_of(robot: FieldRobot) -> Stop:
    with pytest.raises(Stop) as e:
        run(robot, survey(robot, route(robot.world.field), nothing))
    assert robot.touched is None and not robot.moving()
    return e.value


# -- the route -------------------------------------------------------------------------------------------------------


def test_odd_rows_forwards_even_rows_back_then_home():
    f = Field.load(rows=3, plants_per_row=4)
    legs = route(f)
    assert [(leg.row, leg.way) for leg in legs] == [(1, 1), (2, -1), (3, 1), (3, -1)]
    assert [p.no for p in legs[0].plants] == [1, 2, 3, 4] and [p.no for p in legs[1].plants] == [4, 3, 2, 1]
    assert legs[3].plants == ()                                     # the way home
    assert [leg.side for leg in legs[:2]] == ["left", "right"]


def test_few_plants_leave_out_rows_without_work():
    f = Field.load()
    legs = route(f, ["POP12-R5-P2", "POP12-R2-P9", "POP12-R5-P7"])
    assert [(leg.row, leg.way, [p.no for p in leg.plants]) for leg in legs] == [(2, 1, [9]), (5, -1, [7, 2])]
    assert [(leg.row, leg.way) for leg in route(f, ["POP12-R4-P1"])] == [(4, 1), (4, -1)]
    assert route(f, []) == []
    with pytest.raises(ValueError, match="POP12-R9-P1"):
        route(f, ["POP12-R9-P1"])


@pytest.mark.parametrize("per_row", [2, 5, 6, 20, 50])
def test_from_where_it_turns_the_robot_reads_the_first_marker_and_before_the_leaves_the_second(per_row):
    f, robot = Field.load(plants_per_row=per_row), drive.yaml.safe_load(drive.CONFIG.read_text())
    (near, far), s = robot["floor"]["reads"], robot["lane"]
    x = [k.x for k in f.markers if k.y == f.lane_y(1)]
    for beyond in ([-v for v in x], [v - f.length for v in reversed(x)]):           # from both ends of the lane
        assert near < s["turn_at"] - beyond[0] < far and beyond[0] == pytest.approx(0.5)
        assert s["enter_at"] - beyond[1] < far - 0.05               # on the last 5 cm it looks at least once
    assert np.diff(x).max() <= 1.0 + 1e-9


# -- arm and limits --------------------------------------------------------------------------------------------------


def test_in_both_photo_positions_the_camera_is_where_it_must_be_and_the_arm_stays_over_the_base(robot):
    w, f = robot.world, robot.world.field
    camera = FieldCamera(robot)
    for side, heading in (("left", 0.0), ("right", math.pi)):
        for name, high, down in (("low", 0.95, 30), ("high", 1.04, 0)):
            w.reset(start=(0.6, f.lane_y(1), heading), arm=robot.photo_arm[side][name])
            robot.reset()
            eye, axes = camera.pose()
            look, out = -axes[:, 2], 1 if side == "left" else -1
            assert eye[2] == pytest.approx(high, abs=0.003)
            assert (eye[1] - f.lane_y(1)) * (1 if heading == 0 else -1) == pytest.approx(-0.025 * out, abs=0.003)
            assert math.degrees(math.asin(-look[2])) == pytest.approx(down, abs=0.5)
            assert look[1] * (1 if heading == 0 else -1) * out > 0.8 and abs(look[0]) < 0.01      # towards the plants, square
            assert abs(axes[2, 0]) > 0.8                                                          # upright: its long side is vertical
            wide = max(np.abs(w.data.geom_xpos[g][1] - f.lane_y(1)) for g in np.flatnonzero(w.is_robot))
            assert w.forbidden() is None and wide < limits.BASE_HALF_M
    camera.close()


def test_the_arm_moves_freely_between_folded_and_both_photo_positions(robot):
    w, f = robot.world, robot.world.field
    for side, heading in (("left", 0.0), ("right", math.pi)):
        w.reset(start=(0.6, f.lane_y(1), heading))
        robot.reset()
        poses = robot.photo_arm[side]
        for goal in (poses["low"], poses["high"], poses["low"], TUCK, poses["high"], TUCK):
            run(robot, move_arm(robot, goal))                       # a touch would raise
            assert robot.ready_for_lane()


def test_limits_in_the_lane_and_beside_it(robot):
    fast = np.array([2.0, 0.0, 2.0])

    def end(want: np.ndarray) -> np.ndarray:
        robot.velocity[:] = 0
        for _ in range(200):
            robot.velocity = robot.limited(want)
        return robot.velocity

    assert end(fast) == pytest.approx([limits.SPEED_EMPTY, 0, limits.TURN_EMPTY])
    robot.lane = 1
    assert end(fast) == pytest.approx([0.3, 0, math.radians(5)])
    robot.velocity[:] = 0
    run(robot, move_arm(robot, robot.photo_arm["left"]["low"]))
    assert end(fast) == pytest.approx([0.3, 0, math.radians(5)])
    robot.q = robot.q + 0.1                                         # the arm is on its way: the robot stands
    assert end(fast) == pytest.approx([0, 0, 0])


# -- its place -------------------------------------------------------------------------------------------------------


def test_of_two_markers_with_the_same_number_the_near_one_counts(monkeypatch):
    world = FieldWorld(Field.load(rows=9, plants_per_row=8), 10000)
    world.reset()
    r = FieldRobot(world)
    same = [k for k in world.field.markers if k.id == 9]
    assert len(same) > 1
    for k in same:
        r.reset((k.x - 0.7, k.y, 0.0))
        r.where = drive.FieldWhere(r, (k.x - 0.7, k.y, 0.0), 1)
        monkeypatch.setattr(drive, "read", lambda camera: [(9, 0.69, 0.004, 0.0)])
        assert r.where.look() == 1 and r.where.x[0] == pytest.approx(k.x - 0.69, abs=0.002)
        before = r.where.x.copy()
        monkeypatch.setattr(drive, "read", lambda camera: [(9, 0.7, 0.55, 0.0)])            # 55 cm beside its place: not this one
        r.where.blind = 1.0
        assert r.where.look() == 0 and (r.where.x == before).all() and r.where.blind == 1.0
    r.floor.close()


# -- safe stops ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [10000, 10002, 10003, 10010])          # wheels that are off in all four ways
def test_with_the_first_marker_of_every_lane_covered_it_goes_straight_in_and_finds_home(seed):
    world = FieldWorld(Field.load(rows=3, plants_per_row=5), seed)
    f = world.field
    gates.cover(world, [i for i, k in enumerate(f.markers) if k.x in (-0.5, f.length + 0.5)])
    world.reset(start=(f.home[0] - 0.03, f.home[1] + 0.03, math.radians(3)))
    robot = FieldRobot(world)
    robot.start(seed)
    askew, far = [], f.length / 2 + drive.leaves_from(robot)
    robot.watch.append(lambda r: askew.append(abs(math.sin(world.base_pose()[2])) if abs(world.base_pose()[0] - f.length / 2) < far else 0))
    run(robot, survey(robot, route(f, ["POP12-R3-P2"]), nothing))
    w = robot.where
    assert abs(1 + w.x[3] - 1 / w.slip.distance) < 0.003 and abs(1 + w.x[4] - 1 / w.slip.turning) < 0.004      # of 0.02
    assert max(askew) < math.sin(math.radians(1.5))
    off, turned = gates.gap(world.base_pose(), f.home)
    assert off < 0.012 and turned < math.radians(1)
    robot.floor.close()


def test_the_less_it_knows_its_place_the_further_from_the_leaves_it_stays(robot):
    robot.where.p[:3, :3] = 0
    assert drive.up_to_leaves(robot) == robot.settings["lane"]["enter_at"]
    robot.where.p[0, 0] = 0.04 ** 2
    assert drive.up_to_leaves(robot) - robot.where.unsure() == pytest.approx(drive.leaves_from(robot)) and robot.where.unsure() > 0.1


@pytest.mark.parametrize("seed", [10002, 10010])
@pytest.mark.parametrize("askew", [-4, 4])
def test_lost_at_the_start_it_does_not_turn_and_takes_no_plant_for_a_thing_in_its_way(seed, askew):
    """Seeds 37010 and 37064 of practice: it turned once around without a marker, stood 10 degrees askew and saw a stem in its lane."""
    world = FieldWorld(Field.load(rows=3, plants_per_row=5), seed)
    f = world.field
    gates.cover(world, gates.around_home(f))
    world.reset(start=(f.home[0], f.home[1] + math.copysign(0.05, askew), math.radians(askew)))
    robot = FieldRobot(world)
    robot.start(seed)
    turned = []
    robot.watch.append(lambda r: turned.append(abs(world.base_pose()[2])))
    assert "no floor marker seen before lane 1" in stop_of(robot).reason and max(turned) < math.radians(8)
    robot.floor.close()


@pytest.mark.parametrize("rows, last", [(5, 5), (12, 11)])
def test_past_many_lanes_with_their_first_marker_covered_it_looks_for_the_second_one(rows, last):
    """Gate seed 211010: on its way home it passed five lanes and read nothing for 6 m. Here on both sides of the field."""
    world = FieldWorld(Field.load(rows=rows, plants_per_row=5), 10000)
    f = world.field
    gates.cover(world, [i for i, k in enumerate(f.markers) if k.x in (-0.5, f.length + 0.5)])
    world.reset(start=f.home)
    robot = FieldRobot(world)
    robot.start(10000)
    blind = []
    robot.watch.append(lambda r: blind.append(r.where.blind))
    run(robot, survey(robot, route(f, ["POP12-R1-P2", f"POP12-R{last}-P2"]), nothing))
    assert max(blind) < 4.5
    off, turned = gates.gap(world.base_pose(), f.home)
    assert off < 0.012 and turned < math.radians(1)
    robot.floor.close()


def test_with_every_marker_there_it_passes_the_lanes_without_looking(robot):
    f = robot.world.field
    robot.where.blind = 2.0
    assert [drive.lane_to_look(robot, row) for row in (1, f.rows)] == [None, None]
    robot.where.blind = 2.5
    assert drive.lane_to_look(robot, 1) is None and drive.lane_to_look(robot, f.rows) == 1


def test_the_judge_excuses_a_stop_beside_the_field_only_where_no_marker_can_be_read():
    f = Field.load(rows=5, plants_per_row=5)
    s, legs = yaml.safe_load(drive.CONFIG.read_text()), route(f, ["POP12-R5-P2"])
    lane = [[i for i, k in enumerate(f.markers) if k.y == f.lane_y(row)] for row in range(1, 6)]
    way = lambda n: gates.longest_beside(f, s["lane"], s["floor"]["reads"][0], legs, {i for ids in lane for i in ids[:n]})    # noqa: E731
    assert way(0) < 3 and way(1) < 4 and way(2) > 6


def test_without_a_marker_it_does_not_go_in(robot):
    gates.cover(robot.world, lane(robot, 1)[:3])
    e = stop_of(robot)
    assert e.label == "navigation" and "before lane 1" in e.reason
    assert robot.world.base_pose()[0] < -0.4                        # in front of the first leaves


def test_three_covered_markers_stop_it_in_the_lane():
    world = FieldWorld(Field.load(rows=1, plants_per_row=9), 10000)
    world.reset()
    r = FieldRobot(world)
    r.start(10000)
    gates.cover(world, [2, 3, 4])
    e = stop_of(r)
    assert e.label == "navigation" and "no floor marker seen for 1.75 m in lane 1" in e.reason and 1.55 < r.where.blind <= 1.75
    r.floor.close()


@pytest.mark.parametrize("per_row", [5, 6, 7, 8, 9, 10, 20, 50])
def test_two_covered_markers_in_a_row_are_no_reason_to_stop_and_three_are(per_row):
    """Gate seeds 242097 and 242151: 2.8 and 2.3 m after the last marker it was 25 mm beside the middle, and the leaves are 30 mm
    away. With markers up to 70 cm apart, two covered ones are 1.5 m."""
    f = Field.load(rows=3, plants_per_row=per_row)
    s = yaml.safe_load(drive.CONFIG.read_text())
    near, far = s["floor"]["reads"]
    x = sorted(k.x for k in f.markers if k.y == f.lane_y(1))
    brake = 2 * s["floor"]["every"] + s["lane"]["speed"] ** 2 / 2 / limits.ACCEL
    assert 3 * (x[1] - x[0]) - (far - near) + brake < s["lane"]["blind"] < 4 * (x[1] - x[0]) - (far - near)


def test_something_in_the_lane_stops_it(robot):
    f = robot.world.field
    robot.world.put("marker_1", (1.5, f.lane_y(1) + 0.2, 0.0))
    e = stop_of(robot)
    assert e.label == "navigation" and "something stands in lane 1" in e.reason
    assert 0.1 < 1.5 - robot.world.base_pose()[0] - limits.BASE_HALF_M < 0.9


def test_it_goes_on_when_the_thing_has_gone_and_does_not_mind_things_beside_the_lane(robot):
    f, world, stood = robot.world.field, robot.world, [0]
    world.put("marker_1", (1.5, f.lane_y(1), 0.0))

    def take_away(r: FieldRobot) -> None:
        if r.in_the_way() is not None and not r.moving():
            stood[0] += 1
            if stood[0] == 50:
                world.put("marker_1", (*PARK, 0.0))
    robot.watch.append(take_away)
    seen = []
    run(robot, survey(robot, [Leg(1, 1, route(f)[0].plants), Leg(1, -1)], lambda p, leg: iter([seen.append(p.no)])))
    assert seen == [1, 2, 3, 4, 5, 6] and stood[0] > 100
    assert robot.tucked() and max(gates.gap(world.base_pose(), f.home)) < 0.01


# -- the judge -------------------------------------------------------------------------------------------------------


def test_the_test_knows_how_a_run_must_end():
    world = FieldWorld(Field.load(rows=2, plants_per_row=9), 10000)
    world.reset()
    r = FieldRobot(world)
    legs = route(world.field)
    for covered, ending in (((), gates.ARRIVE), ((1, 3, 5), gates.ARRIVE), ((2, 3), gates.ARRIVE), ((2, 3, 4), gates.STOP),
                            ((0, 1), gates.EITHER), ((12, 13, 14, 15), gates.STOP), (range(10, 20), gates.EITHER)):
        assert gates.right_ending(r, legs, set(covered)) == ending, covered
    r.floor.close()


def test_the_judge_sees_a_bad_robot(robot):
    f, w = robot.world.field, robot.world
    judge = gates.Referee(robot)

    def faults(x: float, side: float, heading: float, lane: int | None, v: tuple = (0, 0, 0)) -> str:
        judge.faults, judge.last, judge.leaves = [], np.array(v, float), 1.0
        w.data.qpos[w.base_q] = robot.pose[:] = x, f.lane_y(1) + side, heading
        robot.lane, robot.velocity = lane, np.array(v, float)
        judge(robot)
        return "; ".join(judge.faults)

    assert faults(1, 0, 0, 1) == faults(1, 0.02, 0, 1, (0.3, 0, 0)) == faults(-1, 0, 2, None, (0.5, 0, 0)) == ""
    assert "into the leaves" in faults(1, 0.035, 0, 1)
    assert "turned" in faults(1, 0, 0.06, 1)
    assert "too fast" in faults(1, 0, 0, 1, (0.4, 0, 0))
    assert "not in a lane" in faults(1, 0, 0, None)
    robot.q = robot.photo_arm["left"]["low"]
    assert "arm out" in faults(-1, 0, 0, None, (0.1, 0, 0))
    with pytest.raises(gates.Broken):
        judge.check()
    robot.pose[0] -= 0.3
    judge(robot)
    assert any("off its estimate" in line for line in judge.faults)


def test_a_robot_that_leaves_a_plant_out_fails_the_gate(monkeypatch):
    real = gates.survey

    def lazy(robot, legs, at):
        return real(robot, [Leg(leg.row, leg.way, leg.plants[1:]) for leg in legs], at)
    monkeypatch.setattr(gates, "survey", lazy)
    r = gates.drive(10002)                                          # a few plants of five rows
    assert not r.ok and "instead of" in r.why
