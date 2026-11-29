import pytest

from pickplace.remote.protocol import ControlsMsg, EventMsg
from pickplace.remote.ws_input import WebSocketInput
from pickplace.teleop import Event


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def controls(seq, *held):
    return ControlsMsg(type="controls", seq=seq, held=held)


def event(seq, name, value=None):
    return EventMsg(type="event", seq=seq, name=name, value=value)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def inp(clock):
    return WebSocketInput(deadman_s=0.3, clock=clock)


def test_held_set_is_replaced_by_each_message(inp):
    inp.feed(controls(1, "forward", "up"))
    assert inp.poll().held == {"forward", "up"}
    inp.feed(controls(2, "left"))
    assert inp.poll().held == {"left"}                 # not merged with the previous set
    inp.feed(controls(3))
    assert inp.poll().held == frozenset()


def test_dead_man_stops_movement_after_silence(inp, clock):
    inp.feed(controls(1, "forward"))
    clock.t += 0.29
    assert inp.poll().held == {"forward"}
    clock.t += 0.02                                     # 310 ms without a message
    assert inp.poll().held == frozenset() and inp.deadman_tripped
    inp.feed(controls(2, "forward"))                    # connection back: movement resumes
    assert inp.poll().held == {"forward"}


def test_repeated_event_seq_fires_once(inp):
    for _ in range(3):
        inp.feed(event(5, "toggle_gripper"))            # the same message delivered three times
    assert inp.poll().events == (Event("toggle_gripper"),)
    assert inp.poll().events == ()                      # events are consumed by the poll


def test_stale_controls_are_ignored(inp):
    inp.feed(controls(10, "up"))
    assert not inp.feed(controls(9, "down"))            # reordered: older than what is applied
    assert inp.poll().held == {"up"}


def test_reset_for_a_new_controller_accepts_low_seq_again(inp):
    inp.feed(controls(500, "up"))
    inp.reset()
    assert inp.poll().held == frozenset()               # nothing carried over from the old controller
    assert inp.feed(controls(1, "left"))
    assert inp.poll().held == {"left"} and inp.last_seq == 1


def test_last_seq_tracks_the_newest_accepted_input(inp):
    inp.feed(controls(3, "up"))
    inp.feed(event(4, "speed", 2))
    assert inp.last_seq == 4
    assert inp.poll().events == (Event("speed", 2),)


def test_pending_events_are_bounded(inp):
    for seq in range(100):
        inp.feed(event(seq, "pause"))
    assert len(inp.poll().events) <= 32
