import pytest

from pickplace.remote.sessions import CONTROLLER, REPLACED, SPECTATOR, Room, RoomFull, TokenBucket


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


def test_first_controls_later_ones_watch_in_order(clock):
    room = Room(clock=clock)
    assert room.join("a") == [("a", CONTROLLER)]
    assert room.join("b") == [("b", SPECTATOR)]
    assert room.join("c") == [("c", SPECTATOR)]
    assert room.controller == "a" and room.spectators == ["b", "c"]
    assert room.position("b") == 1 and room.position("c") == 2 and room.position("a") is None


def test_longest_waiting_spectator_takes_over(clock):
    room = Room(clock=clock)
    for cid in "abc":
        room.join(cid)
    assert room.leave("a") == [("b", CONTROLLER)]
    assert room.role("b") == CONTROLLER and room.spectators == ["c"]
    assert room.leave("c") == []                       # a spectator leaving changes no roles
    assert room.leave("b") == [] and room.controller is None
    assert room.leave("nobody") == []


def test_double_join_is_an_error(clock):
    room = Room(clock=clock)
    room.join("a")
    with pytest.raises(ValueError):
        room.join("a")


def test_viewer_cap(clock):
    room = Room(max_viewers=1, clock=clock)
    room.join("a")
    room.join("b")
    with pytest.raises(RoomFull):
        room.join("c")
    room.leave("b")
    assert room.join("c") == [("c", SPECTATOR)]


def test_public_turns_rotate_only_when_someone_waits(clock):
    room = Room(public=True, turn_limit_s=180, clock=clock)
    room.join("a")
    clock.t += 500
    assert room.tick() == []                           # nobody waiting: keep playing
    room.join("b")
    assert room.turn_remaining() == 0
    assert room.tick() == [("a", SPECTATOR), ("b", CONTROLLER)]
    assert room.spectators == ["a"]                    # back of the line
    assert room.turn_remaining() == 180                # a fresh turn for b
    clock.t += 179
    assert room.tick() == []


def test_private_rooms_have_no_turn_limit(clock):
    room = Room(public=False, turn_limit_s=1, clock=clock)
    room.join("a")
    room.join("b")
    clock.t += 1000
    assert room.tick() == [] and room.turn_remaining() is None


def test_idle_time_counts_from_the_last_departure(clock):
    room = Room(clock=clock)
    clock.t += 5
    assert room.idle_for() == 5                        # a new room is empty until someone joins
    room.join("a")
    room.join("b")
    clock.t += 100
    assert room.idle_for() == 0
    room.leave("a")
    assert room.idle_for() == 0                        # b is still here
    room.leave("b")
    clock.t += 30
    assert room.idle_for() == 30


def test_token_bucket_allows_bursts_then_the_rate(clock):
    bucket = TokenBucket(rate=50, clock=clock)
    assert sum(bucket.take() for _ in range(80)) == 50     # one burst
    clock.t += 0.1
    assert sum(bucket.take() for _ in range(80)) == 5      # 50/s refills 5 in 100 ms
    clock.t += 10
    assert sum(bucket.take() for _ in range(80)) == 50     # never more than the burst


def test_bad_arguments():
    with pytest.raises(ValueError):
        TokenBucket(rate=0)
    with pytest.raises(ValueError):
        Room(turn_limit_s=0)


def test_a_dropped_controller_keeps_the_seat_for_its_tab(clock):
    room = Room(public=True, resume_grace_s=5, clock=clock)
    room.join("a", resume="tab-a")
    room.join("b", resume="tab-b")
    clock.t += 30                                       # 30 s into a's turn
    assert room.leave("a") == [] and room.seat_held     # b does not take over at once
    assert room.controller is None and room.spectators == ["b"]
    clock.t += 2
    assert room.join("a2", resume="tab-a") == [("a2", CONTROLLER)]
    assert room.turn_remaining() == 180 - 32            # the same turn, not a fresh one
    assert room.spectators == ["b"] and not room.seat_held


def test_the_seat_goes_to_the_next_in_line_when_the_grace_runs_out(clock):
    room = Room(resume_grace_s=5, clock=clock)
    room.join("a", resume="tab-a")
    room.join("b", resume="tab-b")
    room.leave("a")
    clock.t += 4.9
    assert room.tick() == []
    room.join("c")                                      # a newcomer waits in line during the grace
    clock.t += 0.2
    assert room.tick() == [("b", CONTROLLER)]
    assert room.join("a2", resume="tab-a") == [("a2", SPECTATOR)]     # too late: back of the line
    assert room.spectators == ["c", "a2"]


def test_without_a_tab_id_or_a_grace_control_passes_on_at_once(clock):
    room = Room(resume_grace_s=5, clock=clock)
    room.join("a")
    room.join("b")
    assert room.leave("a") == [("b", CONTROLLER)]
    room = Room(resume_grace_s=0, clock=clock)
    room.join("a", resume="tab-a")
    room.join("b")
    assert room.leave("a") == [("b", CONTROLLER)]


def test_the_same_tab_reconnecting_replaces_its_stale_connection(clock):
    room = Room(resume_grace_s=5, clock=clock)
    room.join("a", resume="tab-a")
    room.join("b", resume="tab-b")
    room.join("c", resume="tab-c")
    clock.t += 10
    assert room.join("a2", resume="tab-a") == [("a", REPLACED), ("a2", CONTROLLER)]
    assert room.join("b2", resume="tab-b") == [("b", REPLACED), ("b2", SPECTATOR)]
    assert room.spectators == ["b2", "c"]               # the same place in line
    assert room.leave("a") == [] and room.controller == "a2"         # the stale one leaving changes nothing
    assert len(room) == 3
