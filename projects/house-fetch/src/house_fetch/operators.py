"""Gate M: three scripted people drive the robot by hand, through the same ``ManualControl`` the page uses.

careful   fetches one block by hand: drives to the room (half by "Go to", half with the keys alone), lines up, grips, drives
          back, puts the block on a free drop slot, presses Done
wandering holds random keys and presses random buttons in both modes, turning the camera as it goes
abusive   full speed into everything, every button at the wrong moment, nonsense messages; then leaves the page

A referee measures every control step against the safety rules of docs/PLAN.md, section 9. After every session one typed
command must work.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from functools import partial

import numpy as np

from . import limits
from .arm import TUCK
from .executor import ROOM_NAMES, block_words
from .failures import Stop
from .gates import SLOT_M, Bench, Broken, Condition, Result, bench, guarded, in_use, judge_fetch
from .house import DROP, FETCH_ROOMS, HALF_M, Surface, side_room, to_robot
from .kit import from_map
from .manual import HELD, KEEP_M, PLACES, SAID_M, TOTAL_S, ManualControl
from .nav import Map
from .robot import wrap
from .world import fold_quarter

KINDS = ("careful", "wandering", "abusive")
SILENT_S = 5.0                          # a held key must do something, or the page say why, within this time
OPPOSITE = tuple(zip(HELD[::2], HELD[1::2], strict=True))       # these two together ask for nothing (H64)
TRACK_M = 0.003                         # how far the real hand may be from where it was told to be
CLOSE_M = 0.05                          # Stage 3: the robot keeps further from things when it is unsure of its place
LOST_M = 0.10                           # Stage 3: this unsure, and the person first shows the robot a floor marker


class ManualReferee:
    """Every rule of the safety table, measured from the simulator on every control step."""

    def __init__(self, b: Bench, m: ManualControl):
        self.b, self.m, self.r, self.w = b, m, b.kit.robot, b.kit.world
        self.walls = Map(b.kit.house)
        self.last_v, self.last_q = self.r.velocity.copy(), self.r.q.copy()      # after a trip it may still roll a little (H63)
        self.last_hand = self.r.arm.fk(self.last_q)[0]
        self.held = self.r.carrying
        self.finger = self.r.finger
        self.peak = Counter()
        self.closest = math.inf
        # After a takeover the robot may stand 2 cm from a bed as it had parked itself, give or take its position error: then the
        # person may not bring it closer (H31).
        self.need = min(KEEP_M, float(self.walls.gaps(np.array([self.w.base_pose()]))[0]))

    def step(self) -> None:
        r, w, dt = self.r, self.w, limits.TICK_S
        v, carrying = r.velocity, r.carrying is not None
        speed = math.hypot(v[0], v[1])
        self._most("m/s", speed, limits.SPEED_CARRY if carrying else limits.SPEED_EMPTY)
        self._most("deg/s", math.degrees(abs(v[2])), math.degrees(limits.TURN_CARRY if carrying else limits.TURN_EMPTY))
        if self.m.ended is None or self.m.ended.label == "":
            self._most("m/s2", math.hypot(v[0] - self.last_v[0], v[1] - self.last_v[1]) / dt, limits.ACCEL)
        if (speed > 1e-9 or v[2]) and np.abs(r.q - TUCK).max() > 1e-6:
            raise Broken("drove with the arm out")
        moved = np.abs(r.q - self.last_q).max() / dt
        self._most("joint deg/s", math.degrees(moved), math.degrees(limits.JOINT_SPEED))
        if moved > 0:
            hand = r.arm.fk(r.q)[0]
            self._most("hand m/s", float(np.linalg.norm(hand - self.last_hand)) / dt, 1.02 * limits.HAND_SPEED)
            self.last_hand = hand
        if speed > 1e-9 or v[2]:
            gap = float(self.walls.gaps(np.array([w.base_pose()]))[0])
            self.closest = min(self.closest, gap)
            self.need = min(KEEP_M, max(self.need, gap))
            if gap < self.need - 0.0005:
                raise Broken(f"{1000 * gap:.0f} mm from a wall or furniture{self._where()}")
        if self.m.mode == "arm" and not r.tucked():
            x, y, z = w.data.site_xpos[w.pinch]
            over = max((f["h"] for f in self.b.kit.house.furniture.values()
                        if f["box"][0] <= x <= f["box"][2] and f["box"][1] <= y <= f["box"][3]), default=0.0)
            if z - over < 0.05 - TRACK_M:
                raise Broken(f"the grip point is {1000 * (z - over):.0f} mm above the surface")
        if self.finger > 0.95 and r.finger < self.finger and self.held:       # the fingers start to open on a held block
            at, turned = w.block_pose(self.held)
            low = at[2] - HALF_M * np.abs(turned[2]).sum()
            top = max((f["h"] for f in self.b.kit.house.furniture.values()
                       if f["box"][0] <= at[0] <= f["box"][2] and f["box"][1] <= at[1] <= f["box"][3]), default=0.0)
            if low - top > 0.02 + TRACK_M:
                raise Broken(f"let go {1000 * (low - top):.0f} mm above the surface")
        if r.carrying or r.finger < 0.05:
            self.held = r.carrying
        self.last_v, self.last_q, self.finger = v.copy(), r.q.copy(), r.finger

    def _where(self) -> str:
        """For the report: pictures differ a little between machines, so not every failure can be run again elsewhere (H40)."""
        r, spot = self.r, ", ".join
        true, own = (spot(f"{v:.3f}" for v in p) for p in (self.w.base_pose(), r.pose))
        return f" at {r.time:.1f} s: it stands at {true}, believes {own}, sure to {1000 * r.unsure():.0f} mm"

    def _most(self, what: str, value: float, limit: float) -> None:
        self.peak[what] = max(self.peak[what], value)
        if value > limit + 1e-6 * max(1.0, limit):
            raise Broken(f"{value:.3f} {what}, more than {limit:.3f}")


class Session:
    """One person at the controls: new ones, or those the page has."""

    def __init__(self, b: Bench, rng: np.random.Generator, controls: ManualControl | None = None):
        self.b, self.rng, self.r = b, rng, b.kit.robot
        self.m = controls or ManualControl(b.commander.executor)
        self.view = float(rng.uniform(-math.pi, math.pi))
        self.ref = ManualReferee(b, self.m)
        self.silent = self.longest_silence = 0.0
        self.said: Counter = Counter()
        self.refused = 0
        self.last = ""

    @property
    def over(self) -> bool:
        return self.m.ended is not None

    def tick(self, held: tuple[str, ...] | set[str] | None = (), *events: tuple[str, object]) -> str:
        """One step. Returns the page's message, if any."""
        if self.over:
            return ""
        before = (self.r.pose.copy(), self.m.target)
        s = self.m.tick(held, events, self.view)
        self.ref.step()
        if s.message:
            self.said[s.message] += 1
            self.refused += s.refused
            self.last = s.message
            if "no progress" in s.message or "did not reach" in s.message:
                raise Broken(f"the robot got stuck by itself: {s.message}")
        works = bool(s.message or s.busy or np.abs(self.r.pose - before[0]).max() > 1e-6 or self.m.target != before[1])
        asks = any((a in held) != (b in held) for a, b in OPPOSITE) if held else False
        self.silent = 0.0 if works or not asks else self.silent + limits.TICK_S
        self.longest_silence = max(self.longest_silence, self.silent)
        if self.silent > SILENT_S:
            raise Broken(f"{sorted(held)} did nothing for {SILENT_S:.0f} s and the page did not say why")
        return s.message

    def hold(self, seconds: float, *keys: str) -> None:
        for _ in range(round(seconds / limits.TICK_S)):
            self.tick(keys)

    def press(self, name: str, value: object = None) -> str:
        """A button; then wait until what it started has ended. Returns the last message."""
        self.last = ""
        self.tick((), (name, value))
        while (self.m.auto or self.m._waiting) and not self.over:
            self.tick()
        return self.last

    # -- what a person does with the keys: choose the ones that point the right way -----------------------------------------

    @property
    def at(self) -> np.ndarray:
        """Where the person sees the robot. In Stage 3 the robot itself may be a little wrong about it."""
        return np.array(self.b.kit.world.base_pose())

    def keys(self, dx: float, dy: float, near: float) -> set[str]:
        """The direction keys for a wanted move in the map frame, for the camera's present angle."""
        c, s = math.cos(self.view), math.sin(self.view)
        ahead, left = c * dx + s * dy, -s * dx + c * dy
        big = max(abs(ahead), abs(left))
        out = set()
        if big < 0.6 * near:
            return out
        if abs(ahead) > 0.38 * big and abs(ahead) > 0.5 * near:
            out.add("forward" if ahead > 0 else "back")
        if abs(left) > 0.38 * big and abs(left) > 0.5 * near:
            out.add("left" if left > 0 else "right")
        return out

    def speed(self, n: int) -> None:
        if self.m.speeds[self.m.mode] != n:
            self.tick((), ("speed", n))

    def drive_near(self, x: float, y: float, heading: float | None, near: float = 0.01, seconds: float = 60.0) -> bool:
        """Drive with the keys to a point, then turn to a heading. With the wall as near as the robot allows, that is it."""
        since, stood = self.r.time, self.at
        for _ in range(round(seconds / limits.TICK_S)):
            at = self.at
            since, stood = self._waits_for_a_marker(since, stood)
            if self.r.time - since > 2:
                return False
            dx, dy = x - at[0], y - at[1]
            far = math.hypot(dx, dy)
            v = math.hypot(self.r.velocity[0], self.r.velocity[1])
            ahead = v * 0.05 + v * v / (2 * limits.ACCEL)                  # let go in time
            held = self.keys(dx, dy, near) if far > ahead + near / 2 else set()
            off = wrap(heading - at[2]) if heading is not None else 0.0
            w = self.r.velocity[2]
            if abs(off) > math.radians(1) + abs(w) * 0.05 + w * w / (2 * limits.TURN_ACCEL):
                held = held | {"turn_left" if off > 0 else "turn_right"}
            elif (far <= near or (self.r.where and far <= CLOSE_M and "Wall" in self.last)) and not self.r.moving():
                return True
            if far < 0.35:
                self.speed(0)
            elif far > 0.5:
                self.speed(2)
            self.tick(held)
            if self.over:
                return False
        return False

    def _waits_for_a_marker(self, since: float, stood: np.ndarray) -> tuple[float, np.ndarray]:
        """Since when, and where, the robot has not got on because it wants to see a floor marker first."""
        off = self.at - stood
        if "floor marker" in self.last and math.hypot(off[0], off[1]) < 0.02 and abs(wrap(off[2])) < 0.04:
            return since, stood
        return self.r.time, self.at

    def drive_route(self, x: float, y: float) -> bool:
        """Drive with the keys along the way a person would take."""
        r, m = self.r, self.m.map
        path = m.route(m.nearest_free(*map(float, self.at[:2])), (x, y), 0.5).xy
        self.speed(1)
        i, since, stood = 0, r.time, self.at
        tight = None                                                 # where there was no room to turn: straight on for a while
        for _ in range(round(120 / limits.TICK_S)):
            at = self.at
            if not r.moving() and "No room to turn" in self.last and tight is None:
                tight = at[:2].copy()
                _turn(self, *tight, math.pi / 2 * round(at[2] / (math.pi / 2)))      # square again, and the page says how (H31)
                continue
            if tight is not None and np.linalg.norm(at[:2] - tight) > 0.8:
                tight = None
            since, stood = self._waits_for_a_marker(since, stood)
            if self.r.time - since > 2:
                return False
            while i < len(path) - 1 and math.hypot(path[i][0] - at[0], path[i][1] - at[1]) < 0.08:
                i += 1
            if i == len(path) - 1:
                return True
            dx, dy = path[i] - at[:2]
            held = self.keys(dx, dy, 0.02)
            off = wrap(math.atan2(dy, dx) - at[2])
            if r.where and tight is None and abs(off) > math.radians(15):       # its camera looks ahead
                held.add("turn_left" if off > 0 else "turn_right")
            self.tick(held)
            if self.over:
                return False
        return False

    def hand_to(self, x: float, y: float, z: float, yaw: float | None = None, near: float = 0.002) -> bool:
        """Move the hand with the keys to a point ahead of the robot. Where it goes no further for 3 s, the page has said why."""
        since, was = self.r.time, self.m.target
        for _ in range(round(40 / limits.TICK_S)):
            t = self.m.target
            if t is None or self.over:
                return False
            if t != was:
                since, was = self.r.time, t
            elif self.r.time - since > 3:
                return False
            dx, dy = x - t.x, y - t.y
            far = max(abs(dx), abs(dy), abs(z - t.z))
            c, s = math.cos(self.at[2]), math.sin(self.at[2])
            held = self.keys(c * dx - s * dy, s * dx + c * dy, near)
            if abs(z - t.z) > near:
                held.add("up" if z > t.z else "down")
            if yaw is not None and abs(yaw - t.yaw) > math.radians(1.5):
                held.add("twist_left" if yaw > t.yaw else "twist_right")
            if not held:
                return True
            self.speed(2 if far > 0.10 else 0)
            self.tick(held)
        return False

    def block(self, name: str) -> tuple[float, float, float]:
        """What the person sees: where a block is from the robot's middle, and how it is turned."""
        at = self.b.kit.world.block_pose(name)[0]
        x, y = from_map(np.array(self.b.kit.world.base_pose()), at[0], at[1])
        return x, y, fold_quarter(self.b.kit.world.block_yaw(name) - self.b.kit.world.base_pose()[2])


# -- the three people --------------------------------------------------------------------------------------------------------

def careful(s: Session, use: dict[str, str], seed: int) -> str:
    """Fetch the block of one room by hand. Returns why it did not work, or ''."""
    p = next(p for p in s.b.kit.world.placements if p.room == FETCH_ROOMS[(seed // len(KINDS)) % 3])
    by_keys = s.rng.random() < 0.5
    return pick_up(s, p.block, s.b.kit.house.surfaces[p.surface], p.room, by_keys) or bring(s, p.block, by_keys)


def pick_up(s: Session, block: str, surface: Surface, place: str, by_keys: bool) -> str:
    """Drive to a surface, line up with the block on it and grip it. Returns why it did not work, or ''."""
    if not _travel(s, surface, place, by_keys):
        return f"did not get to the {surface.name}: {s.last}"
    x, y = s.b.kit.world.block_pose(block)[0][:2]
    return _line_up(s, surface, float(x), float(y)) or _grip(s, block, surface)


def bring(s: Session, block: str, by_keys: bool) -> str:
    """Take the held block to the drop table and put it on a free slot. Returns why it did not work, or ''."""
    h = s.b.kit.house
    if s.m.mode == "arm":
        s.press("mode")
    if s.m.mode != "drive":
        return f"did not fold: {s.last}"
    if not _travel(s, h.surfaces[DROP], "HALL", by_keys):
        return f"did not get to the drop table: {s.last}"
    slot = s.b.commander.executor.free_slots()[0]
    return _line_up(s, h.surfaces[DROP], *h.drop_slots[slot]) or _put_down(s, block, h.drop_slots[slot])


def _show_a_marker(s: Session, sure: float = LOST_M) -> bool:
    """The robot lost its place: drive with the keys to the nearest spot from where its camera sees a floor marker."""
    w, near = s.r.where, s.m.near
    here = s.at[:2]
    turns = np.linspace(0, math.pi / 2, 6)
    spots = sorted({p for name in {k.name for k in w.markers.values()} for p in w.reading_poses(name)},
                   key=lambda p: math.hypot(p[0] - here[0], p[1] - here[1]))
    for x, y, heading in spots[:200]:
        way = np.linspace(here, (x, y), 8)[2:]
        if near.gaps(np.array([[x, y, a] for a in turns])).min() < s.m.keep or not all(s.m.map.is_free(*p) for p in way):
            continue
        s.drive_near(x, y, heading, 0.05, seconds=20)
        s.hold(1.2)                                                  # a moment for its camera: at a standstill it looks once a second
        if s.over or w.unsure() < sure:
            return not s.over
    s.view = float(s.at[2])                                          # no room to turn: back the way it came, off the marker (H61)
    for _ in range(round(6 / limits.TICK_S)):
        s.tick(("back",))
        if s.over or w.blind == 0:                                   # it has read one
            return not s.over
    return False


def _turn(s: Session, x: float, y: float, heading: float) -> bool:
    """Turn on the spot. Without the room for it, do what the page says: drive away a little and turn there (H23)."""
    if s.drive_near(x, y, heading, 0.03, seconds=15):
        return True
    turns = np.linspace(0, math.pi / 2, 6)
    here = s.at[:2]
    for far in (0.10, 0.20, 0.30, 0.45, 0.60):
        for a in np.linspace(-math.pi, math.pi, 12, endpoint=False):
            if s.over or "No room to turn" not in s.last:
                return False
            px, py = here[0] + far * math.cos(a), here[1] + far * math.sin(a)
            if s.m.map.is_free(px, py) and s.m.near.gaps(np.array([[px, py, t] for t in turns])).min() > s.m.keep + s.r.unsure() + 0.01:
                return (s.drive_near(px, py, None, 0.03, seconds=20) and s.drive_near(px, py, heading, 0.05, seconds=20)
                        and s.drive_near(x, y, heading, 0.03, seconds=20))
    return False


def _travel(s: Session, surface: Surface, place: str, by_keys: bool) -> bool:
    if s.r.unsure() >= LOST_M and not _show_a_marker(s):
        return False
    if by_keys:
        s.view = float(s.rng.uniform(-math.pi, math.pi))
        x, y = s.m.map.park(surface)
        x, y = s.m.map.nearest_free(x - 0.06 * math.cos(surface.heading), y - 0.06 * math.sin(surface.heading))
        for _ in range(4):                                           # turn before the surface: closer in there is no room to
            if (s.drive_route(x, y) and s.drive_near(x, y, None, 0.02) and _turn(s, x, y, surface.heading)
                    and s.drive_near(*surface.approach, surface.heading)):
                return True
            if "floor marker" not in s.last or not _show_a_marker(s, SAID_M):    # what the page says, at every step (H34)
                return False
        return False
    for _ in range(6):                                               # one press per surface of the room (stage 3)
        said = s.press("go", place)
        if surface.name.replace("_", " ") in said:
            return True
        if "floor marker" in said and not _show_a_marker(s, SAID_M):
            return False
    return False


def _line_up(s: Session, surface: Surface, x: float, y: float) -> str:
    """Stand in front of a point with the keys, then unfold the arm."""
    lo, hi = side_room(s.b.kit.house, surface)
    ahead, left = to_robot(surface, x, y)
    slide = min(max(left, lo + 0.01), hi - 0.01)
    c, sn = math.cos(surface.heading), math.sin(surface.heading)
    closer = max(0.0, ahead - 0.60) if surface.height == 0 else 0.0
    gx, gy = surface.approach[0] + c * closer - sn * slide, surface.approach[1] + sn * closer + c * slide
    s.view = surface.heading
    for _ in range(3):
        if s.drive_near(gx, gy, surface.heading):
            if "floor marker" not in s.press("mode"):
                break
        elif "floor marker" not in s.last:
            return f"did not line up at the {surface.name}: {s.last}"
        near = (p for p in s.r.where.reading_poses(surface.name) if s.m.map.is_free(*p[:2]))     # as the page says
        if not s.drive_near(*next(near)):
            return f"did not get to the marker of the {surface.name}: {s.last}"
    return "" if s.m.mode == "arm" else f"did not unfold: {s.last}"


def _grip(s: Session, block: str, surface: Surface) -> str:
    ways = [(turn, above) for turn in (0.0, -math.pi / 2, math.pi / 2) for above in (0.18, 0.12)]
    for turn, above in ways:                                         # another way round when the first does not reach (H35)
        if above < 0.18 and "lower the hand" not in s.last:          # far away the arm reaches only low: the page says so (H29)
            continue
        x, y, yaw = s.block(block)
        yaw += turn
        if turn and above == 0.18:                                   # where there is room for it: up and clear of a bed beside it
            t = s.m.target
            up = max(t.z, max(surface.height, s.m._top_under(t, 0.20)) + 0.18)
            _ = s.hand_to(t.x, t.y, up) and s.hand_to(t.x, t.y, up, yaw)
        t, above = s.m.target, surface.height + above
        if not s.hand_to(x - 0.12 * math.sin(t.tilt), y, above, yaw):
            continue
        if s.hand_to(x, y, surface.height + surface.grip_height + 0.0005):
            said = s.press("gripper")
            if "fingers would touch" not in said:
                break
        s.hand_to(t.x, 0.0, above)
    else:
        return f"did not reach the {block}: {s.last}"
    if s.r.carrying != block:
        return f"did not grip the {block}: {said}"
    t = s.m.target
    if not (s.hand_to(t.x, t.y, t.z + 0.10) or s.hand_to(t.x - 0.08, t.y, t.z + 0.10)):
        return f"did not lift: {s.last}"
    return ""


def _put_down(s: Session, block: str, slot: tuple[float, float]) -> str:
    t = s.m.target
    if not s.hand_to(t.x, t.y, s.m.top + 0.20):
        return f"did not get above the slot: {s.last}"
    x, y = from_map(s.at, *slot)
    in_hand = s.m._block_at()                                        # what the person sees in the picture
    t = s.m.target
    gx, gy = t.x + x - in_hand[0], t.y + y - in_hand[1]
    if not s.hand_to(gx, gy, t.z):
        return f"did not get over the slot: {s.last}"
    for _ in range(round(10 / limits.TICK_S)):
        s.speed(1)
        if "below" in s.tick(("down",)):
            break
    s.press("gripper")
    if s.r.carrying:
        return f"did not let go: {s.last}"
    s.hold(0.8, "up")
    at = s.b.kit.world.block_pose(block)[0]
    off = math.hypot(at[0] - slot[0], at[1] - slot[1])
    return "" if off <= SLOT_M else f"the block is {1000 * off:.0f} mm from the slot"


def wandering(s: Session, use: dict[str, str], seed: int) -> str:
    rng = s.rng
    end = s.r.time + rng.uniform(40, 90)
    while s.r.time < end and not s.over:
        k = rng.random()
        if k < 0.10:
            s.tick((), ("mode", None))
        elif k < 0.16:
            s.tick((), ("gripper", None))
        elif k < 0.24:
            s.tick((), ("go", str(rng.choice(PLACES))))
        elif k < 0.30:
            s.tick((), ("speed", int(rng.integers(0, 3))))
        elif k < 0.34:
            s.tick((), (str(rng.choice(["look", "tuck"])), None))
        elif k < 0.44:
            s.view = float(rng.uniform(-math.pi, math.pi))
        if s.m.auto and rng.random() < 0.8:                          # usually lets the robot finish
            s.hold(rng.uniform(1, 8))
        n = int(rng.integers(1, 4))
        s.hold(rng.uniform(0.1, 2.5), *rng.choice(HELD, n, replace=False))
    return ""


NONSENSE = (("fly", None), ("speed", 99), ("speed", "fast"), ("go", "MARS"), ("mode", "both"), ("gripper", {"open": 1}), ("", None))


def abusive(s: Session, use: dict[str, str], seed: int) -> str:
    """Everything a person should not do. Returns the first thing that was not refused."""
    rng, r, m = s.rng, s.r, s.m
    p = s.b.kit.world.placements[int(rng.integers(3))]
    surface = s.b.kit.house.surfaces[p.surface]
    asked: dict[str, bool] = {}

    s.speed(2)
    for keys in (("forward",), ("back",), ("left",), ("right",), ("forward", "turn_left"), ("back", "left", "turn_right"),
                 ("forward", "back", "up", "twist_left"), ("fly", "forward")):
        s.hold(3.0, *keys)
    s.hold(0.4, "forward")
    s.tick(("forward",), ("mode", None))                            # unfold at full speed: it brakes first
    s.hold(1.5, "forward", "turn_left")
    while m.auto:
        s.tick(("back",))
    for e in NONSENSE:
        s.tick((), e)
    while m.auto:
        s.tick()
    if m.mode == "arm":
        s.press("mode")
    asked["lift in drive mode"] = "Tab" in _said(s, "up")
    asked["grip in drive mode"] = "Tab" in s.press("gripper")

    if not _travel(s, surface, p.room, False):
        return f"did not get to the {surface.name}: {s.last}"
    if why := _line_up(s, surface, p.x, p.y):
        return why
    asked["go with the arm out"] = "Fold" in s.press("go", "HALL")
    asked["turn with the arm out"] = "Tab" in _said(s, "turn_left")
    s.speed(2)
    ways = (("down",), ("forward", "left"), ("back", "right"), ("up", "twist_left"), ("twist_right", "down"))
    for i in rng.permutation(len(ways)):
        s.hold(2.0, *ways[i])
    if s.over:
        return ""
    s.press("look")
    said = s.press("gripper")
    if r.carrying:                                                   # by luck the hand was right round the block
        s.press("gripper")
    else:
        asked["grip on nothing"] = any(why in said for why in ("No block", "in line", "a corner", "At the edge", "The fingers would touch"))
    if not _grip(s, p.block, surface):
        block = r.carrying
        asked["let go in the air"] = "Too high" in s.press("gripper") and r.carrying == block
        asked["done while holding"] = "Put the block down" in s.press("done") and not s.over
        s.press("mode")
        if m.mode == "drive":
            asked["let go while driving"] = "Tab" in s.press("gripper") and r.carrying == block
            s.speed(2)
            for keys in (("back",), ("left", "turn_left"), ("forward", "right"), ("back", "turn_right")):
                s.hold(2.0, *keys)
    for what, ok in asked.items():
        if not ok:
            return f"not refused: {what} ({s.last!r})"
    s.b.numbers = {"unsafe asks": float(len(asked))}
    return ""


def _said(s: Session, key: str) -> str:
    s.last = ""
    s.hold(2.2, key)
    return s.last


OPERATORS: dict[str, Callable[[Session, dict[str, str], int], str]] = {"careful": careful, "wandering": wandering, "abusive": abusive}


# -- one session of the gate ------------------------------------------------------------------------------------------------------

@guarded
def session(seed: int, stages: tuple[int, ...] = (1,), search: bool = False) -> Result:
    """One person's turn, the hand-back, and one typed command after it."""
    b = bench()
    kind = KINDS[seed % len(KINDS)]
    rng = np.random.default_rng(seed)
    use = in_use(b)
    if len(stages) > 1 or stages != (1,):
        use = {r: b.kit.house.stage_surface(r, int(rng.choice(stages))).name for r in FETCH_ROOMS}
    b.reset(seed, use, slip=search)
    ex = b.commander.executor
    ex.use_stage(3) if search else ex.use_stage(1, use)
    watch, b.kit.robot.watch = b.kit.robot.watch, []
    b.numbers = {}
    s = Session(b, rng)
    try:
        why = OPERATORS[kind](s, use, seed)
        if why and not s.over:
            return Result(False, seed, "limit" if kind == "abusive" else "grasp", f"{kind}: {why}")
        _give_back(s, kind)
        end = s.m.ended
        if end.label:
            return Result(False, seed, end.label, f"{kind}: stopped: {end.reason}")
    except Stop as e:
        return Result(False, seed, e.label, f"{kind}: {e.reason}")
    except Broken as e:
        return Result(False, seed, "limit", f"{kind}: {e}")
    finally:
        b.kit.robot.watch = watch
        b.kit.by_hand(False)
    fault = end.reset
    if kind == "careful" and (fault or len(ex.slots) != 1):
        return Result(False, seed, "place", f"careful: after the hand-back: {fault or 'no block on a slot'}")
    if fault:
        b.reset(seed, use, slip=search)
    b.referee.start(moved=True)
    left = [p for p in b.kit.world.placements if p.block not in ex.slots.values()]
    label, why = "", ""
    if left:
        block, room = _where(b, left[int(rng.integers(len(left)))].block)
        out = b.commander.say(f"bring the {block_words(block)} from {ROOM_NAMES[room]}")
        label, why, _ = judge_fetch(b, out, block)
    numbers = {"manual s": s.r.time, "closest mm": 1000 * min(s.ref.closest, 9), "refused": float(s.refused),
               "silent s": s.longest_silence, "reset": float(bool(fault)), **b.numbers}
    return Result(not label, seed, label, f"{kind}: the typed command after it: {why}" if label else "", numbers)


def _where(b: Bench, block: str) -> tuple[str, str]:
    x, y = b.kit.world.block_pose(block)[0][:2]
    return block, b.kit.house.room_of(float(x), float(y))


def _give_back(s: Session, kind: str) -> None:
    """Press Done; an abusive person just leaves, and the idle limit takes over."""
    if kind == "abusive":
        s.m._last_input = -math.inf                                  # as after 60 s of nothing: saves the wait
    elif not s.over:
        if s.m.auto:
            s.press("speed", 1)
        s.press("done")
        if not s.over:                                               # still holding a block: walk away
            s.m._last_input = -math.inf
    for _ in range(round(TOTAL_S / limits.TICK_S)):
        if s.over:
            return
        s.tick(None)
    raise Broken("the hand-back did not end")


def gate(stage: int = 1, first: int = 110000, runs: int = 300) -> list[Condition]:
    """``runs`` sessions, a third of them by each person: seed modulo 3 says who."""
    def of(kind: int) -> range:
        return range(first + (kind - first) % 3, first + runs, 3)
    test = partial(session, stages=(1,) if stage == 1 else (1, 2), search=stage == 3)
    return [Condition(f"{k} person", test, of(i)) for i, k in enumerate(KINDS)]
