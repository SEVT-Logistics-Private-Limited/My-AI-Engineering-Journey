"""Which way the swing turns between stations (``motion.choose_turn``): the shorter way round whenever joint 1 can take
it, the other way only when the shorter one passes its limit, and never silently.

The user's recording (21 Dec 2026): block at C, "move it to B": the arm turned 260 deg through D and the front
instead of 100 deg past the back. The Panda's joint 1 stops at +-166 deg (158 with the margin), and C (-130) to B
(+130) the short way would need it at -230: the long way is the only one the arm has. These tests pin that down.
"""

import math

import pytest

from pickplace_abcd.motion import choose_turn
from pickplace_abcd.stations import load_layout

LAYOUT = load_layout()
STATIONS = {s.name[-1]: s for s in LAYOUT.stations}
Q_MAX = math.radians(LAYOUT.limits.joint1_limit_deg - LAYOUT.limits.margin_deg)
PAIRS = [(a, b) for a in "ABCD" for b in "ABCD" if a != b]


@pytest.mark.parametrize("a,b", PAIRS)
def test_every_pair_turns_the_shorter_way_unless_joint_1_cannot(a, b):
    sa, sb = STATIONS[a], STATIONS[b]
    t = choose_turn(sa.theta, sa.theta, sb.theta, Q_MAX)
    assert t.delta is not None
    assert t.delta == sb.theta - sa.theta              # bit for bit the turn every gate ran: no gate result changes
    short_fits = abs(sa.theta + t.shortest) <= Q_MAX
    assert t.long_way == (not short_fits)
    if short_fits:
        assert abs(t.delta) == pytest.approx(abs(t.shortest)) and abs(t.delta) <= math.pi
    assert abs(sa.theta + t.delta) <= Q_MAX            # the whole turn stays inside the limit (it is monotonic)


def test_only_b_and_c_go_the_long_way_and_say_why():
    long_pairs = [(a, b) for a, b in PAIRS
                  if choose_turn(STATIONS[a].theta, STATIONS[a].theta, STATIONS[b].theta, Q_MAX).long_way]
    assert long_pairs == [("B", "C"), ("C", "B")]
    t = choose_turn(STATIONS["C"].theta, STATIONS["C"].theta, STATIONS["B"].theta, Q_MAX)
    assert round(math.degrees(t.delta)) == 260 and round(math.degrees(t.shortest)) == -100
    assert "short way (100 deg) passes behind the robot" in t.why and "260 deg" in t.why


def test_with_room_behind_the_robot_it_takes_the_short_way():
    """The rule, not the layout: given a joint that could turn past the back, C to B is the 100 deg turn."""
    c, b = STATIONS["C"].theta, STATIONS["B"].theta
    t = choose_turn(c, c, b, math.radians(359))
    assert round(math.degrees(t.delta)) == -100 and not t.long_way and t.why == ""


def test_no_turn_when_neither_way_fits():
    t = choose_turn(math.radians(150), math.radians(150), math.radians(-170), math.radians(155))   # 40 or 320 deg
    assert t.delta is None and not t.long_way
    assert choose_turn(math.radians(170), 0.0, 0.1, math.radians(158)).delta is None   # already past the limit


def test_the_demo_moves_c_to_b_the_only_way_it_can_and_tells_the_page():
    """The recording's command, for real: the plan event carries the turn and why; the swing is the 260 deg one."""
    from pickplace_abcd.web.sim import DemoSim

    events: list[tuple[str, dict]] = []
    sim = DemoSim(lambda k, p: events.append((k, p)), planner_url=None, pace=False, seed=1)
    try:
        assert sim.new_block("STATION_C", seed=12010) == "STATION_C"
        r = sim.run("move the block to station B", seed=12011)
        assert r["outcome"] == "success" and r["block_at"] == "STATION_B"
        turn = next(p for k, p in events if k == "plan")["turn"]
        assert turn == {"from": "STATION_C", "to": "STATION_B", "long_way": True, "deg": 260, "shortest_deg": 100,
                        "why": turn["why"]} and "behind the robot" in turn["why"]
        assert sim.turn_between("STATION_A", "STATION_D")["long_way"] is False
        assert sim.turn_between("STATION_B", "STATION_B") is None
    finally:
        sim.close()
