"""Driving by hand: a person's held keys and button presses, with every safety rule checked on every 20 ms step.

There is no web code here: ``tick(held, events, view)`` is called once per control step by the page's loop, the scripted
operators of gate M, and tests. ``held`` is None when no message arrived since the last step (dead-man).

Two modes. **Drive**: the arm is folded and the base moves; a guard keeps it able to stop 2 cm from everything it knows.
**Arm**: the base stands still and the hand moves inside a box in front of the robot. What the hand should do is a held
target (``self.target``), never the measured hand, so errors cannot add up. Bigger moves (folding, going to a room,
handing back) are the same skills typed commands use.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace

import numpy as np

from . import base, limits
from .arm import READY, Hand
from .executor import ROOM_NAMES, Executor, block_words
from .failures import CannotMove, Lost, Stop, Touched, Trouble
from .house import DROP, FETCH_ROOMS, FLOOR_PICK, HALF_M, Box, Surface
from .kit import CLEARANCE_M, CLEARANCE_UNSURE_M, from_map, to_map
from .motion import fingers, hand_line, hand_now, held, joint_path, line, play, reach, tuck
from .nav import Map
from .perception import held_block
from .robot import Runner, Skill, labelled, wait
from .world import fold_quarter

MOVES = {"forward": (1, 0), "back": (-1, 0), "left": (0, 1), "right": (0, -1)}
TURNS = {"turn_left": 1, "turn_right": -1}
LIFTS = {"up": 1, "down": -1}
TWISTS = {"twist_left": 1, "twist_right": -1}
HELD = (*MOVES, *TURNS, *LIFTS, *TWISTS)
EVENTS = ("gripper", "mode", "speed", "go", "look", "tuck", "done")
PLACES = (*FETCH_ROOMS, "HALL")

DRIVE_SPEEDS = (0.15, 0.30, 0.50)
ARM_SPEEDS = (0.06, 0.12, 0.24)
TWIST_SPEEDS = tuple(math.radians(a) for a in (15, 30, 45))      # with the hand's speed: slow is for lining up (H18)
TWIST_ACCEL = math.radians(225)
WRIST_MAX = math.radians(140)           # a cube can be held all four ways: beside a bed the wrist camera must be on the free side
DEADMAN_S = 0.3
IDLE_S = 60.0
TOTAL_S = 600.0
KEEP_M = 0.02                           # the base can always stop this far from everything
SPARE_M = 0.003                         # for the wheels not following exactly
LAG_S = 0.02                            # the wheels react this much later (measured: under 3 mm at 0.5 m/s)
RELEASE_M = 0.02                        # the gripper opens only this close above a surface
# The box in front of the robot in which the hand may move, and where it goes when Arm mode starts.
BOX_X, BOX_Y, BOX_Z = (0.28, 0.70), (-0.32, 0.32), 1.12
START_X, START_ABOVE = 0.42, (0.28, 0.24, 0.20, 0.16)    # the first of these heights with room to move ahead, up to ROOMY_X
ROOMY_X = 0.55
DRIFT_RAD = math.radians(10) * limits.TICK_S         # the arm's spare motion, by hand: at most 10 degrees a second
ELBOW, BENT = 3, math.radians(8)         # a straight elbow cannot tell which way back is: by hand it stays bent this much
UNDER_M = 0.09                          # the open gripper is this wide around the grip point
# First steps before folding, one after the other until the arm can fold: hand no further ahead than, height above furniture
# within. Clear of what is below; above everything beside it; then closer in, and higher (H38).
FOLD_FROM = ((9.0, 0.16, UNDER_M), (9.0, 0.0, 0.0), (9.0, 0.16, 0.35), (0.50, 0.0, 0.0), (0.42, 0.0, 0.0), (0.42, 0.16, 0.35),
             (0.34, 0.0, 0.0), (0.34, 0.16, 0.35), (0.34, 0.30, 0.35))
UNTWIST = (0.5, 0.0)                    # and at last with the hand turned back, half or all the way: twisted, it may not fold (H51)
TRAIL_M = 0.005                         # the real hand may be this far from where it was told to be
ALONG, ALONG_LAST = 0.02, 0.001         # as near to something as allowed, the hand may still slide along it, getting nearer by at
                                        # most this share of its way; the second when half the clearance is used up
BLOCK_M = 0.029                         # a block turned any way, from its centre
LOW_X, LOW_Z = 0.42, 0.20               # near the floor the hand stays this far ahead: a pushed block must not meet the base
PUSH_M = 0.04                           # nor may one be pushed over the near edge of a table
NEAR_HAND_M = 0.09                      # closer than this to the grip point the hand may be pushing it
EDGE_M = 0.05                           # so close to it a block may only be gripped: tipped over, it lies 4 cm further on
TOUCHING_M = 0.063                      # two blocks whose middles are closer than this may push each other
LOOK_CLEAR_M = 0.12                     # this high above the table, a hand with or without a block passes over the others
SQUARE_M, SQUARE_TURN = 0.015, math.radians(20)     # there the fingers close only on a block they hold by two faces
FIRM = 0.15                             # with less of the finger pads on it, a block slowly creeps out of the hand (H50)
SAY_AGAIN_S = 2.0
ARM_SURE_M = 0.02                       # Stage 3: the arm unfolds only when the robot knows its place this well
SAID_M = 0.025                          # and less sure than this, it says that a floor marker would let it get closer (H48)
SLOWER = "The arm cannot follow that way: try another direction"       # said only if it cannot even at the lowest speed


@dataclass
class Status:
    """What the page shows."""

    mode: str                           # drive, arm
    speed: int
    holding: str | None
    busy: str                           # an automatic move in progress ("driving to the kitchen"), or ""
    moving: bool
    near: str | None                    # the surface in front
    message: str = ""
    refused: bool = False
    seconds_left: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Ended:
    """How a turn at the controls ended."""

    ok: bool                            # typed commands work again
    reason: str
    label: str = ""                     # set when it ended in a safe stop
    reset: str = ""                     # why the world must be reset, or ''


class ManualControl:
    def __init__(self, executor: Executor):
        self.executor, self.kit, self.robot = executor, executor.kit, executor.kit.robot
        self.mode = "drive"
        self.speeds = {"drive": 1, "arm": 1}
        self.target: Hand | None = None                     # where the hand should be, arm mode
        self.auto: Runner | None = None
        self.auto_name, self.auto_cancels = "", False
        self.surface: Surface | None = None                 # in front, fixed while in arm mode
        self.top, self.tilt = 0.0, 0.0
        self.ended: Ended | None = None
        self.view = 0.0
        self._held: frozenset[str] = frozenset()
        self._last_controls = self._last_input = self.start = self.robot.time
        self._message, self._refused, self._said = "", False, {}
        self._visits: dict[str, int] = {}
        self._stuck: tuple[object, str] = (None, "")
        self._unfold_q: np.ndarray | None = None            # the joints where Arm mode began: folding from there is safe
        self.hand_v = np.zeros(4)                           # the target's velocity: x, y, z, turn
        self._fragile: frozenset[str] = frozenset()         # blocks that the hand may only grip
        self._waiting: list[tuple[str, object]] = []        # buttons pressed while the hand still moves
        self.kit.by_hand(True)
        # What the base keeps away from: walls, furniture and blocks on the floor, but not an empty pick-up area.
        self._walls = Map(self.kit.house)
        self._blocks: list[tuple[float, float, float, float]] = []
        self.near, self.map = self._walls, self.kit.map
        self._say("You are driving")
        r = self.robot
        if not r.tucked() or (r.finger > 0 and not r.carrying):     # taking over after a safe stop, wherever that was
            self._start(self._from_here(), "getting the arm ready")

    # -- one step --------------------------------------------------------------------------------------------------------

    def tick(self, held: Iterable[str] | None = (), events: Iterable[tuple[str, object]] = (), view: float | None = None) -> Status:
        """One control step. ``self.ended`` is set when the turn is over. Never raises ``Stop``."""
        if self.ended:
            raise RuntimeError("manual control has ended")
        self._message, self._refused = "", False
        r = self.robot
        if held is not None:
            self._held, self._last_controls = frozenset(h for h in held if h in HELD), r.time
        elif r.time - self._last_controls > DEADMAN_S:
            self._held = frozenset()
        if view is not None:
            self.view = float(view)
        self._watch_floor()
        events = list(events)
        if self._held or events:
            self._last_input = r.time
        try:
            self._waiting += events
            if not self.hand_v.any():                       # the hand stops first: at most 0.2 s
                now, self._waiting = self._waiting, []
                for name, value in now:
                    self._event(name, value)
                self._timeouts()
            self._step()
        except Stop as e:
            r.freeze()
            self.auto = None
            self._finish(Ended(False, e.reason, label=e.label, reset=f"manual control stopped: {e.reason}"))
        return self.status()

    def _step(self) -> None:
        r = self.robot
        if self.auto and self.auto_cancels and self._held:
            self.auto.cancel()
            self.auto = None
            self._say("Stopped. You are driving")
        if self.auto:
            if self._held and not self.auto.done:
                self._say(f"Wait: {self.auto_name}")
            if self.auto.step():
                after, self.auto, self.auto_name = self.auto.result, None, ""
                if callable(after):
                    after()
            return
        label = "carry" if r.carrying else "navigation" if self.mode == "drive" else "grasp"
        if r.where:                                                # a person sees the room: no safe stop for want of markers
            r.where.alone = 0.0
        try:
            self._drive() if self.mode == "drive" else self._arm()
            r.tick()
        except Touched as e:
            raise Stop(label, f"contact: {e}") from e
        except Lost as e:
            raise Stop("carry", str(e)) from e

    def _timeouts(self) -> None:
        t = self.robot.time
        if self.auto and self.auto_name == "handing back":
            return
        if t - self.start > TOTAL_S:
            self._hand_back("time is up", force=True)
        elif t - self._last_input > IDLE_S:
            self._hand_back(f"no input for {IDLE_S:.0f} s", force=True)

    def _watch_floor(self) -> None:
        """Blocks lying on the floor are obstacles. Where they are comes from the simulation: the person driving sees them."""
        w = self.kit.world
        now = [(float(p[0]) - BLOCK_M, float(p[1]) - BLOCK_M, float(p[0]) + BLOCK_M, float(p[1]) + BLOCK_M)
               for p in (w.data.xpos[w.block_ids[x.block]] for x in w.placements if x.block != self.robot.carrying) if p[2] < 0.15]
        if len(now) != len(self._blocks) or (now and np.abs(np.subtract(now, self._blocks)).max() > 0.003):
            self._blocks = now
            self.near, self.map = self._walls.plus(now), self.kit.map.plus(now)

    # -- drive mode --------------------------------------------------------------------------------------------------------

    def _drive(self) -> None:
        r, held = self.robot, self._held
        if held & set(LIFTS) or held & set(TWISTS):
            self._say("Press Tab to move the arm", True)
        x, y = _direction(held)
        c, s = math.cos(self.view), math.sin(self.view)
        v = DRIVE_SPEEDS[self.speeds["drive"]]
        want = np.array([v * (c * x - s * y), v * (s * x + c * y), limits.TURN_EMPTY * sum(TURNS[h] for h in held & set(TURNS))])
        go = self._guard(want)
        if want[2] and not go[2]:
            self._say("No room to turn here: drive away a little first", True)
        elif np.linalg.norm(go[:2]) < 0.5 * np.linalg.norm(want[:2]):
            self._say(self._wall(), True)
        r.drive(*go)

    def _wall(self) -> str:
        r = self.robot
        if r.unsure() <= SAID_M:
            return "Wall ahead"
        side = r.where.nearest()
        return f"Wall near, and I know my place only to {_cm(r.unsure())}. " + (
            f"Turn {'left' if side > 0 else 'right'} to the floor marker" if side is not None else "Drive to a floor marker")

    def _guard(self, want: np.ndarray) -> np.ndarray:
        """The wanted velocity, or the nearest one after which the robot can still stop 2 cm from everything.

        Everything in the house is square to the map, so sliding along it means moving along one map axis; at a corner the
        robot slips past in a direction up to 70 degrees off."""
        turn = want[2]
        tries = [want]
        for k in (0.6, 0.3):
            tries.append(np.array([k * want[0], k * want[1], turn]))
        tries += [np.array([want[0], 0.0, turn]), np.array([0.0, want[1], turn])]
        for off in (35, -35, 70, -70):
            c, s = 0.6 * math.cos(math.radians(off)), 0.6 * math.sin(math.radians(off))
            tries.append(np.array([c * want[0] - s * want[1], s * want[0] + c * want[1], turn]))
        for k in (0.4, 0.15):
            tries += [np.array([k * want[0], 0.0, turn]), np.array([0.0, k * want[1], turn])]
        tries += [np.array([0.0, 0.0, turn]), np.array([want[0], want[1], 0.0]), np.array([0.3 * want[0], 0.3 * want[1], 0.0]),
                  np.array([want[0], 0.0, 0.0]), np.array([0.0, want[1], 0.0])]
        if not np.any(want):
            return want
        poses = np.concatenate([self._braking(self.robot.limited(t)) for t in tries])
        gaps = self.near.gaps(np.vstack([self.robot.pose, poses]))

        def clear(poses: np.ndarray, gap: np.ndarray) -> np.ndarray:
            """Already closer than 2 cm (parked at furniture), any move that does not get closer is fine. When unsure: may_go."""
            least, here, w = KEEP_M + SPARE_M, gaps[0] - 1e-6, self.robot.where
            return w.may_go(poses, gap, here, least) if w else gap >= min(least, here)

        good = clear(poses, gaps[1:]).reshape(len(tries), -1).all(axis=1)
        for t, ok in zip(tries, good, strict=True):
            # Slipping past a corner, the closest point can lie between two of the points above: look again, finely (H28).
            if ok and np.any(t) and clear(fine := self._braking(self.robot.limited(t), 64), self.near.gaps(fine)).all():
                return t
        return np.zeros(3)

    @property
    def keep(self) -> float:
        """How far the base keeps from things: more when the robot is unsure where it is (Stage 3)."""
        r = self.robot
        return KEEP_M + SPARE_M + (float(r.where.room(r.unsure())) if r.where else 0.0)

    def _braking(self, v: np.ndarray, n: int = 8) -> np.ndarray:
        """Where the robot passes when it moves one more step at ``v`` and then brakes. Turning ends later than driving."""
        speed, first = math.hypot(v[0], v[1]), limits.TICK_S + LAG_S
        t = np.linspace(0, max(speed / limits.ACCEL, abs(v[2]) / limits.TURN_ACCEL), n)
        t1, t2 = np.minimum(t, speed / limits.ACCEL), np.minimum(t, abs(v[2]) / limits.TURN_ACCEL)
        far = speed * (first + t1) - limits.ACCEL * t1 ** 2 / 2
        turn = math.copysign(1.0, v[2]) * (abs(v[2]) * (first + t2) - limits.TURN_ACCEL * t2 ** 2 / 2)
        way = v[:2] / speed if speed > 1e-9 else np.zeros(2)
        return self.robot.pose + np.column_stack([far * way[0], far * way[1], turn])

    # -- arm mode ----------------------------------------------------------------------------------------------------------

    def _arm(self) -> None:
        """Move the hand's target at the wanted velocity, as far as it can still stop in time everywhere."""
        r, held = self.robot, self._held if not self._waiting else frozenset()
        r.halt()
        if held & set(TURNS):
            self._say("Press Tab to drive", True)
        x, y = _direction(held)
        a = self.view - float(r.pose[2])
        v, spin = ARM_SPEEDS[self.speeds["arm"]], TWIST_SPEEDS[self.speeds["arm"]]
        want = np.array([v * (math.cos(a) * x - math.sin(a) * y), v * (math.sin(a) * x + math.cos(a) * y),
                         v * sum(LIFTS[h] for h in held & set(LIFTS)), spin * sum(TWISTS[h] for h in held & set(TWISTS))])
        want[:3] *= min(1.0, v / max(float(np.linalg.norm(want[:3])), 1e-9))
        if not want.any() and not self.hand_v.any():
            return
        asked = tuple(np.round(want, 4)), self.target
        if asked == self._stuck[0]:                                # nothing changed since the last refusal
            return self._say(self._stuck[1], True)
        why, self._fragile = "", self._near_edge()
        for k, part in enumerate(_shares(want)):
            go = _slewed(self.hand_v, part)
            problem = self._try(go)
            if not problem:
                self.hand_v = go
                if k >= FULL_SHARES and why:                       # one of the keys does nothing here: say why
                    self._say(why, True)
                return
            why = problem if why in ("", SLOWER) else why
        self.hand_v[:] = 0.0
        self._stuck = asked, why
        self._say(why, True)

    def _try(self, go: np.ndarray) -> str:
        """Move the target at this velocity for one step if it can go there and stop there. Returns why not, or ''."""
        r, t, dt = self.robot, self.target, limits.TICK_S
        stop = go[:3] * float(np.linalg.norm(go[:3])) / (2 * limits.HAND_ACCEL)
        spin = go[3] * abs(go[3]) / (2 * TWIST_ACCEL)
        new = replace(t, x=t.x + go[0] * dt, y=t.y + go[1] * dt, z=t.z + go[2] * dt, yaw=t.yaw + go[3] * dt)
        end = replace(new, x=new.x + stop[0], y=new.y + stop[1], z=new.z + stop[2], yaw=new.yaw + spin)
        if why := self._not_there(t, new, go) or self._not_there(t, end, go):       # a corner can lie between the two
            return why
        # Going down, the hand comes near no block: a finger on top of one would drag it along (H47).
        self.kit.check.guarded = frozenset(self.kit.house.block_types) if go[2] < 0 else self._fragile
        q = r.arm.descend(new, r.q, 12, DRIFT_RAD)                 # at most 5 mm away: more rounds would not help
        if q is None:
            return self._no_reach(new, go)
        if np.abs(q - r.q).max() > limits.JOINT_SPEED * dt:
            return SLOWER
        last = r.arm.descend(end, q, 20, DRIFT_RAD) if np.abs(end.pos - new.pos).max() > 1e-4 or spin else q
        if last is None:
            return self._no_reach(end, go)
        if abs(last[ELBOW]) < min(BENT, abs(r.q[ELBOW])):
            return self._no_reach(end, go)
        for joints, there in ((q, new), (last, end)):
            if touch := self._touches(joints, float(np.linalg.norm(there.pos - t.pos)) + UNDER_M * abs(there.yaw - t.yaw)):
                return f"That would touch the {_thing(touch)}"
        r.arm_to(q)
        self.target = r.hand = new
        return ""

    def _no_reach(self, hand: Hand, go: np.ndarray) -> str:
        """The higher the hand, the less far ahead the arm reaches: say what helps, coming closer or going lower."""
        def can(other: Hand) -> bool:
            return other.z > self._lowest(other) and self.robot.arm.descend(other, self.robot.q) is not None
        if go[2] > 0 and can(replace(hand, x=hand.x - 0.08)):
            return "The arm reaches no higher this far out: bring the hand back first"
        if can(replace(hand, z=hand.z - 0.08)):
            return "The arm reaches no further at this height: lower the hand first"
        return "The arm reaches no further here"

    def _touches(self, q: np.ndarray, way: float = 0.0) -> str | None:
        """What the arm would touch, ``way`` metres of hand movement from here. In Stage 3 also with the robot standing as far off
        to any side as it may be; how high things are it knows for certain, so it may still work close above a table. Where it is
        as near as allowed already, it can always move along or away (H35)."""
        r, check, block = self.robot, self.kit.check, held(self.kit)
        with check.keeping(CLEARANCE_M):
            for base_at in self._stands(q):
                gap, what = check.nearest(base_at, q, block, r.finger > 0.5)
                if not what:
                    continue
                nearer = min(check.nearest(base_at, r.q, block, r.finger > 0.5)[0], CLEARANCE_M) - gap
                if nearer > way * (ALONG if gap > CLEARANCE_M / 2 else ALONG_LAST):
                    return what
        return None

    def _stands(self, q: np.ndarray) -> list[np.ndarray]:
        """Where the robot may stand: where it thinks, and in Stage 3 as far off to each side as the hand may be."""
        pose = self.robot.pose
        if not self.robot.where:
            return [pose]
        a, b = (max(CLEARANCE_UNSURE_M - CLEARANCE_M, far) for far in self._hand_unsure(self.robot.arm.fk(q)[0]))
        return [pose + (x, y, 0) for x, y in ((0, 0), (a, 0), (-a, 0), (0, b), (0, -b))]

    def _fingers_meet(self, q: np.ndarray, letting_go: bool = False) -> str:
        """Why the fingers can't close with the arm at ``q``, or let go of a block there, or ''. On the way their tips swing
        inward and down, by up to 13 mm (H37). The arm stands still meanwhile, so half the clearance is enough."""
        check = self.kit.check
        ways = [joints for gap, joints in check.closing if not letting_go or gap > self.kit.house.block_size]
        with check.keeping(CLEARANCE_M / 2):
            what = next((t for at in self._stands(q) for way in ways if (t := check.nearest(at, q, fingers=way)[1])), "")
        return f"The fingers would touch the {_thing(what)} here: move the hand away first" if what else ""

    def _not_there(self, t: Hand, new: Hand, go: np.ndarray) -> str:
        """Why the hand may not go from ``t`` to ``new``, or ''."""
        if new.z < LOW_Z and new.x < LOW_X and new.x <= t.x + 1e-9:
            return "The arm comes no closer here"
        if self._would_push_off(go):
            return "That would push the block off the table"
        if not (BOX_X[0] <= new.x <= BOX_X[1] and BOX_Y[0] <= new.y <= BOX_Y[1] and new.z <= BOX_Z) and not self._back_in(t, new):
            return "The arm reaches no further here"
        short = self._lowest(new) - new.z                          # how far below its lowest point here the hand would be
        if short > 1e-9 and short > self._lowest(t) - t.z - 1e-9:  # never deeper; already below, along or up is fine (H21)
            return "The table is right below" if self._below(new) > 0 else "The floor is right below"
        if abs(new.yaw) > WRIST_MAX and abs(new.yaw) > abs(t.yaw):
            return "The wrist turns no further"
        return ""

    def _would_push_off(self, go: np.ndarray) -> bool:
        """Is the hand next to a block at the near edge, and moving toward the robot?"""
        return bool(go[0] < 0 or go[3]) and bool(self._at_near_edge())

    def _would_squeeze_off(self) -> bool:
        """Would closing now catch a block at the near edge by its corner? It jumps out sideways, onto the robot (H13)."""
        t = self.target
        c, s = math.cos(t.yaw), math.sin(t.yaw)
        return any(abs(fold_quarter(yaw - t.yaw)) > SQUARE_TURN or abs(c * (ahead - t.x) + s * (left - t.y)) > SQUARE_M
                   for ahead, left, yaw in self._at_near_edge())

    def _at_near_edge(self) -> list[tuple[float, float, float]]:
        """Blocks close to the hand and to the near edge of the surface: ahead, left and yaw as the robot sees them."""
        w, pose, out = self.kit.world, self.robot.pose, []
        if self.top == 0 or self.target.z - self.top > 0.10:
            return out
        for p in w.placements:
            x, y, z = w.data.xpos[w.block_ids[p.block]]
            if p.block == self.robot.carrying or abs(z - self.top) > 0.06:
                continue
            ahead, left = from_map(pose, x, y)
            if math.hypot(ahead - self.target.x, left - self.target.y) > NEAR_HAND_M:
                continue
            x, y = to_map(pose, ahead - PUSH_M, left)
            if self._top_at(x, y) < self.top:
                out.append((ahead, left, w.block_yaw(p.block) - float(pose[2])))
        return out

    def _near_edge(self) -> frozenset[str]:
        """Blocks close to the near edge, and those that lie against one: pushed about, they would fall onto the robot (H47)."""
        w, pose = self.kit.world, self.robot.pose
        at = {p.block: w.data.xpos[w.block_ids[p.block]] for p in w.placements if p.block != self.robot.carrying}
        at = {b: from_map(pose, x, y) for b, (x, y, z) in at.items() if self.top > 0 and abs(z - self.top) < 0.06}
        out = {b for b, (ahead, left) in at.items() if self._top_at(*to_map(pose, ahead - EDGE_M, left)) < self.top}
        for _ in at:
            out |= {b for b in at if any(math.dist(at[b], at[o]) < TOUCHING_M for o in out)}
        return frozenset(out)

    @staticmethod
    def _back_in(old: Hand, new: Hand) -> bool:
        """Outside the box is only allowed on the way back in."""
        def out(h: Hand) -> float:
            return (max(BOX_X[0] - h.x, h.x - BOX_X[1], 0) + max(BOX_Y[0] - h.y, h.y - BOX_Y[1], 0) + max(h.z - BOX_Z, 0))
        return out(new) < out(old)

    def _lowest(self, hand: Hand) -> float:
        """The lowest grip point here: 5 cm above whatever is below, or the held block just touching it."""
        r = self.robot
        top = self._below(hand)
        low = top + (self.surface.grip_height if self.surface else self.kit.house.surfaces[DROP].grip_height)
        if r.carrying:
            low = max(low, top + self._hangs() + 0.001)
        return low

    def _hangs(self) -> float:
        """How far the held block's lowest point is below the grip point."""
        r = self.robot
        tilt = Hand(0, 0, 0, 0.0, self.target.tilt if self.target else 0.0)
        pos, turned = tilt.rot @ r.grip[0], tilt.rot @ r.grip[1]
        return float(-pos[2] + HALF_M * np.abs(turned[2]).sum())

    def _below(self, hand: Hand) -> float:
        """Height of what the hand has to stay above. At a table: everything the open gripper is over. At the floor: only what the
        grip point may really be over, because a block there may lie 9 cm from a bed (H35)."""
        return self._top_under(hand, UNDER_M if self.top > 0 else TRAIL_M + max(self._hand_unsure(hand.pos)))

    def _hand_unsure(self, at: np.ndarray) -> tuple[float, float]:
        """How far off the hand may be along the map's x and y, for a grip point in the robot's frame."""
        r = self.robot
        c, s = math.cos(r.pose[2]), math.sin(r.pose[2])
        return r.where.unsure_at(c * at[0] - s * at[1], s * at[0] + c * at[1]) if r.where else (0.0, 0.0)

    def _top_under(self, hand: Hand, radius: float = 0.0) -> float:
        """Height of the highest furniture within ``radius`` of the point below the hand (0: floor)."""
        return self._top_at(*to_map(self.robot.pose, hand.x, hand.y), radius)

    def _top_at(self, x: float, y: float, radius: float = 0.0) -> float:
        return max((f["h"] for f in self.kit.house.furniture.values() if _beside(f["box"], x, y) <= radius), default=0.0)

    # -- buttons -----------------------------------------------------------------------------------------------------------

    def _event(self, name: str, value: object) -> None:
        if name not in EVENTS:
            return
        if self.auto:
            if name == "speed":
                pass
            elif not self.auto_cancels:
                return self._say(f"Wait: {self.auto_name}", True)
            else:
                self.auto.cancel()
                self.auto = None
        if name == "speed":
            n = value if isinstance(value, int) and 0 <= value < 3 else (self.speeds[self.mode] + 1) % 3
            self.speeds[self.mode] = n
            v = (DRIVE_SPEEDS if self.mode == "drive" else ARM_SPEEDS)[n]
            return self._say(f"Speed {v:.2f} m/s")
        if name == "mode":
            to = value if value is not None else "arm" if self.mode == "drive" else "drive"
            if to == self.mode or to not in ("drive", "arm"):
                return
            return self._to_arm() if to == "arm" else self._to_drive()
        if name == "done":
            return self._hand_back("handed back")
        if name == "go":
            return self._go(str(value))
        if self.mode == "drive":
            return self._say({"gripper": "Press Tab to use the gripper", "look": "Press Tab to use the arm",
                              "tuck": "The arm is folded"}[name], True)
        if name == "gripper":
            if self.robot.finger > 0.5:
                return self._open()
            if self._would_squeeze_off():
                return self._say("At the edge: put the hand square over the block first", True)
            if why := self._fingers_meet(self.robot.q):
                return self._say(why, True)
            return self._start(self._closing(), "closing the gripper")
        if name == "tuck":
            return self._to_drive()
        self._start(self._looking(), "looking")

    def _start(self, skill: Skill, name: str, label: str = "grasp", cancels: bool = False) -> None:
        self.auto_name, self.auto_cancels = name, cancels
        self.kit.check.guarded = self._near_edge()
        self.auto = Runner(self.robot, self._labelled(label, skill))
        if self.auto.done:                                         # nothing to do
            after, self.auto, self.auto_name = self.auto.result, None, ""
            if callable(after):
                after()

    def _labelled(self, label: str, skill: Skill) -> Skill:
        return labelled("carry" if self.robot.carrying else label, skill)

    def _to_arm(self) -> None:
        """Unfold in front of the robot. Refused, with nothing moved, where there is no room for the arm."""
        r = self.robot
        if r.unsure() > ARM_SURE_M:
            return self._say(f"I know my place only to {_cm(r.unsure())}. Turn to a floor marker first", True)
        self.surface, self.top = self._in_front()
        self.tilt = r.grip_tilt if r.carrying else self._tilt_for(self.top)
        heights = [min(self.top + above, 1.05) for above in START_ABOVE]
        z = next((z for z in heights if r.arm.descend(Hand(ROOMY_X, 0.0, z, 0.0, self.tilt), READY) is not None), heights[-1])
        start = Hand(START_X, 0.0, z, 0.0, self.tilt)

        def go() -> Skill:
            r.halt()
            while r.moving():
                yield
            for h in (start, replace(start, x=0.36), replace(start, x=0.36, z=min(start.z + 0.08, 1.08)), replace(start, x=0.32)):
                try:
                    yield from reach(self.kit, h)
                except CannotMove:
                    if not r.tucked():
                        raise
                    continue
                return lambda: self._unfolded(h)
            return lambda: self._say("No room for the arm here. Drive back a little", True)
        self._start(go(), "unfolding the arm")

    def _unfolded(self, hand: Hand) -> None:
        self.mode, self.target, self._unfold_q = "arm", hand, self.robot.q.copy()
        where = f" over the {self.surface.name.replace('_', ' ')}" if self.surface else ""
        self._say(f"Arm mode{where}")

    def _from_here(self) -> Skill:
        """The arm is out: give the hand to the person where it is, or fold it if it stopped halfway round a turn. Fingers
        that closed on nothing are opened."""
        r = self.robot
        if r.finger > 0 and not r.carrying:
            yield from self._fingers(closed=False)
        now = None if r.tucked() else hand_now(self.kit)
        if now is not None:
            def take() -> None:
                self.surface, self.top = self._in_front()
                self.tilt = now.tilt
                self._unfolded(now)
            return take
        if (yield from self._folding()):
            return lambda: self._say("You are driving")
        return lambda: self._finish(Ended(False, "the arm is stuck", reset="the arm could not be folded safely"))

    def _folding(self) -> Skill:
        """Fold the arm, directly or by way of where it was unfolded, after as many of the first steps as it takes. False: no
        safe way."""
        r = self.robot
        if r.tucked():
            return True
        for ahead, up, around, twist in [(*way, 1.0) for way in FOLD_FROM] + [(9.0, 0.0, 0.0, k) for k in UNTWIST]:
            try:
                if now := hand_now(self.kit):
                    clear = min(max(now.z, self._top_under(now, around) + up), BOX_Z) if up else now.z
                    if clear > now.z + 0.005 or ahead < now.x - 0.005 or twist < 1:
                        r.hand = now
                        yield from line(self.kit, replace(now, x=min(ahead, now.x), z=clear, yaw=twist * now.yaw), 0.15,
                                        check=around != UNDER_M)
            except CannotMove:                                     # out of reach or no room: the next step may work from here
                pass
            for via in (None, self._unfold_q):
                try:
                    if via is not None:
                        yield from play(self.kit, joint_path(self.kit, r.q, via))
                    yield from tuck(self.kit)
                    return True
                except CannotMove:
                    continue
        r.hand = hand_now(self.kit)
        return False

    def _to_drive(self) -> None:
        def done() -> None:
            self.mode, self.target = "drive", None
            self._say("Drive mode")

        def go() -> Skill:
            if (yield from self._folding()):
                return done
            return lambda: self._at(hand_now(self.kit), "The arm cannot fold from here: bring the hand closer first", True)
        self._start(go(), "folding the arm")

    def _looking(self) -> Skill:
        """Back to a look pose above the surface in front, where the wrist camera sees most of it. First straight up: on a slanted
        way a low hand would push a block along (H47)."""
        h = replace(self.target, x=0.36, y=0.0, z=min(self.top + 0.35, 1.05), yaw=0.0)
        up, check = replace(self.target, z=self.top + LOOK_CLEAR_M), self.kit.check
        if up.z > self.target.z:
            try:
                check.sees_blocks = False                          # up is away from every block, even from one at the fingers
                path = hand_line(self.kit, self.robot.q, self.target, up)
            except CannotMove:
                path = None
            finally:
                check.sees_blocks = True
            if path is not None:
                yield from play(self.kit, path)
                self.target = self.robot.hand = up
        for hand in (h, replace(h, z=h.z - 0.08), replace(h, x=0.42)):
            try:
                yield from line(self.kit, hand)
            except CannotMove:
                continue
            return lambda: self._at(hand, "Looking from above")
        return lambda: self._say("No room to look from here", True)

    def _at(self, hand: Hand | None, text: str, refused: bool = False) -> None:
        self.target = hand or self.target
        self._say(text, refused)

    def _closing(self) -> Skill:
        """Close, then believe it only if the gap and the wrist camera say there is a block, and enough of the fingers is on it."""
        r = self.robot
        rest = yield from labelled("grasp", self._fingers(closed=True))
        block = held_block(self.kit.camera.take()) if rest and r.gripping() else None
        if block and self.kit.world.on_pads(block) >= FIRM:
            top = self._top_under(self.target)
            hand = Hand(0, 0, self.target.z, 0, self.target.tilt)
            down = np.array([0.0, 0.0, top + HALF_M - self.target.z])
            r.grip = hand.rot.T @ down, hand.rot.T @ Hand(0, 0, 0, 0).rot
            r.grip_tilt, r.carrying = self.target.tilt, block
            return lambda: self._say(f"Holding the {block_words(block)}")
        why = "Only a corner is held: put the hand lower and right over the block"
        if not block:
            closed = rest and r.finger_gap() < limits.FINGER_GAP_MIN_M
            why = "No block between the fingers" if closed else "Turn the hand in line with the block"
        yield from labelled("grasp", self._fingers(closed=False))
        return lambda: self._say(why, True)

    def _fingers(self, closed: bool) -> Skill:
        """Open or close. False: they still move after 5 s, on a block caught by its corner. No reason to end a person's turn (H49)."""
        try:
            yield from fingers(self.kit, closed)
        except CannotMove:
            return False
        return True

    def _open(self) -> None:
        """Let go, only where the block can stand: within 2 cm above one flat surface."""
        r = self.robot
        if r.carrying:
            if why := self._cannot_release() or self._fingers_meet(r.q, letting_go=True):
                return self._say(why, True)
        self._start(self._opening(), "opening the gripper")

    def _opening(self) -> Skill:
        r = self.robot
        block, r.carrying = r.carrying, None
        yield from labelled("grasp", self._fingers(closed=False))
        yield from wait(0.1)
        return lambda: self._say(f"Put down the {block_words(block)}" if block else "Gripper open")

    def _block_at(self) -> np.ndarray:
        """The held block's centre in the robot's frame."""
        return self.target.pos + self.target.rot @ self.robot.grip[0]

    def _cannot_release(self) -> str:
        at = self._block_at()
        x, y = to_map(self.robot.pose, at[0], at[1])
        under = [f for f in self.kit.house.furniture.values()
                 if f["box"][0] - 0.03 < x < f["box"][2] + 0.03 and f["box"][1] - 0.03 < y < f["box"][3] + 0.03]
        top = max((f["h"] for f in under), default=0.0)
        if self.target.z - self._hangs() - top > RELEASE_M:
            return "Too high to let go: lower the block first"
        for f in under:
            b = f["box"]
            if not (b[0] + 0.03 < x < b[2] - 0.03 and b[1] + 0.03 < y < b[3] - 0.03):
                return "Too close to the edge to let go"
        return ""

    # -- what is in front ----------------------------------------------------------------------------------------------------

    def _in_front(self) -> tuple[Surface | None, float]:
        """The surface the hand will be over, and its height (0: the floor). Furniture ahead comes first, then the floor spot,
        then furniture beside it."""
        h, ahead = self.kit.house, [to_map(self.robot.pose, x, 0.0) for x in (0.40, 0.50, 0.60)]

        def gap(b: Box) -> float:
            return min(_beside(b, x, y) + 0.004 * i for i, (x, y) in enumerate(ahead))
        found = [(gap(f["box"]), f["h"], name) for name, f in h.furniture.items() if gap(f["box"]) < 0.10]
        if (floor := h.surfaces.get(FLOOR_PICK)) and gap(floor.box) < 0.15:
            found.append((gap(floor.box) + 0.02, 0.0, FLOOR_PICK))
        if not found:
            return None, 0.0
        _, height, name = min(found)
        return h.surfaces.get(name), height

    def _tilt_for(self, height: float) -> float:
        """The gripper tilt for a height, from the surfaces in the YAML: that of the one nearest in height."""
        s = self.surface or min(self.kit.house.surfaces.values(), key=lambda s: abs(s.height - height))
        return s.tilt

    # -- going places --------------------------------------------------------------------------------------------------------

    def _go(self, place: str) -> None:
        """Drive to a room's surface; pressed again, to its next one. Any movement key stops it."""
        if place not in PLACES:
            return
        if self.mode == "arm":
            return self._say("Fold the arm to drive (Tab)", True)
        table = self.kit.house.surfaces[DROP]
        options = [table] if place == "HALL" else self.executor.surfaces[place]
        n = self._visits.get(place, -1) + 1
        self._visits[place] = n
        s = options[n % len(options)]
        r = self.robot

        def go() -> Skill:
            r.halt()
            while r.moving():
                yield
            try:
                if why := (yield from base.find_place(r, self.near)):
                    return lambda: self._say(f"Cannot go there: {why}", True)
                yield from base.go_to_surface(r, self.map, s)
            except Stop as e:
                if r.touched:
                    raise
                return lambda why=e.reason: self._say(f"Cannot go there: {why}", True)
            return lambda: self._say(f"In {ROOM_NAMES[place]}, at the {s.name.replace('_', ' ')}")
        self._start(go(), f"driving to {ROOM_NAMES[place]}", "navigation", cancels=True)

    def _hand_back(self, reason: str, force: bool = False) -> None:
        r = self.robot
        if self.auto:                                              # forced only: whatever was running ends here
            self.auto.cancel()
            self.auto = None
        if r.carrying and not force:
            return self._say("Put the block down first, then press Done", True)

        def go() -> Skill:
            r.halt()
            while r.moving():
                yield
            if r.carrying:
                if not (yield from self._lower()):
                    r.freeze()
                    return lambda: self._finish(Ended(False, reason, reset="the block could not be put down"))
            elif r.finger > 0:                                     # stopped while closing: the block stands there still
                yield from labelled("grasp", self._fingers(closed=False))
            if not (yield from self._labelled("grasp", self._folding())):
                r.freeze()
                return lambda: self._finish(Ended(False, reason, reset="the arm could not be folded safely"))
            home = self.kit.house.home
            try:
                if why := (yield from labelled("navigation", base.find_place(r, self.near))):
                    return lambda: self._finish(Ended(False, reason, reset=f"no way home: {why}"))
                yield from labelled("navigation", base.go_to(r, self.map, home[:2], home[2]))
            except Stop as e:
                if r.touched:
                    raise
                return lambda why=e.reason: self._finish(Ended(False, reason, reset=f"no way home: {why}"))
            return lambda: self._finish(Ended(True, reason))
        self._start(go(), "handing back")

    def _finish(self, ended: Ended) -> None:
        if ended.ok and (why := blocks_fault(self.executor)):      # typed commands need the blocks where they can be found
            ended = Ended(False, ended.reason, reset=why)
        self.ended = ended
        self.kit.by_hand(False)

    def _lower(self) -> Skill:
        """Put a held block down on the surface in front, straight below the hand if possible. False: not possible."""
        r = self.robot
        if self.mode == "drive":
            self.surface, self.top = self._in_front()
        tilt = r.grip_tilt
        spots = [] if self.target is None else [(self.target.x, self.target.y, self.target.yaw)]
        spots += [(x, y, 0.0) for x in (0.50, 0.45, 0.55, 0.42, 0.60) for y in (0.0, 0.08, -0.08)]
        for x, y, yaw in spots:
            self.target = Hand(x, y, 1.0, yaw, tilt)
            down = replace(self.target, z=self._top_under(self.target) + self._hangs() + 0.004)
            self.target = down
            q = r.arm.solve(down, r.q)
            if self._cannot_release() or q is None or self._fingers_meet(q, letting_go=True):
                continue
            try:
                up = replace(down, z=down.z + 0.10)
                if self.mode == "arm" and (now := hand_now(self.kit)):
                    path = hand_line(self.kit, r.q, now, up)
                    hand_line(self.kit, path[-1], up, down, check=False)
                    r.hand = now
                    yield from line(self.kit, up)
                else:
                    yield from reach(self.kit, up)
                yield from line(self.kit, down, 0.10, check=False)
            except CannotMove:
                continue
            except Trouble as e:
                raise Stop("carry", str(e)) from e
            yield from self._opening()
            return True
        return False

    # -- reporting -------------------------------------------------------------------------------------------------------------

    def _say(self, text: str, refused: bool = False) -> None:
        """A message for the page. The same refusal is repeated at most every 2 s."""
        t = self.robot.time
        if refused and t - self._said.get(text, -math.inf) < SAY_AGAIN_S:
            return
        if refused:
            self._said[text] = t
        self._message, self._refused = text, refused

    def status(self) -> Status:
        r = self.robot
        left = max(0.0, min(TOTAL_S - (r.time - self.start), IDLE_S - (r.time - self._last_input)))
        return Status(self.mode, self.speeds[self.mode], r.carrying, self.auto_name if self.auto else "",
                      r.moving() or bool(np.abs(r.q - r.q_want).max() > 1e-6),
                      self.surface.name if self.surface and self.mode == "arm" else None,
                      self._message, self._refused, int(left))


def blocks_fault(executor: Executor) -> str:
    """After a hand-back: why the blocks are not as typed commands need them, or ''. Also notes which slots are taken, and by
    blocks from which rooms.

    Each block must lie flat in an allowed area, at most one per room, or on a drop slot. This is the demo's referee
    looking at the simulation, not something the robot knows."""
    w, h = executor.kit.world, executor.kit.house
    slots: dict[int, str] = {}
    rooms: dict[str, str] = {}
    for p in w.placements:
        name = block_words(p.block)
        (x, y, z), _ = w.block_pose(p.block)
        if not w.block_upright(p.block) or not w.block_still(p.block):
            return f"the {name} does not lie flat"
        slot = next((i for i, s in enumerate(h.drop_slots) if math.hypot(x - s[0], y - s[1]) <= 0.05), None)
        if slot is not None and abs(z - h.surfaces[DROP].height - HALF_M) < 0.005:
            if slot in slots:
                return "two blocks are on one drop slot"
            slots[slot] = p.block
            continue
        where = next((s for s in (s for r in FETCH_ROOMS for s in executor.surfaces[r])
                      if s.spawn[0] - 0.01 <= x <= s.spawn[2] + 0.01 and s.spawn[1] - 0.01 <= y <= s.spawn[3] + 0.01
                      and abs(z - s.height - HALF_M) < 0.005), None)
        if where is None:
            return f"the {name} is outside the marked areas"
        if where.room in rooms:
            return f"two blocks are in {ROOM_NAMES[where.room]}"
        rooms[where.room] = p.block
    executor.slots = slots
    executor.came_from = {p.block: p.room for p in w.placements} | executor.came_from | {block: room for room, block in rooms.items()}
    return ""


def _direction(held: frozenset[str]) -> tuple[float, float]:
    x, y = (sum(MOVES[h][i] for h in held if h in MOVES) for i in (0, 1))
    n = math.hypot(x, y)
    return (x / n, y / n) if n else (0.0, 0.0)


FULL_SHARES = 4                         # the first so many ways of ``_shares`` move in the wanted direction


def _shares(want: np.ndarray) -> list[np.ndarray]:
    """The wanted hand velocity, then slower ones, then one direction at a time (up or down first); at the end none."""
    out = [k * want for k in (1.0, 0.5, 0.2, 0.05)]
    sideways = np.abs(want[:2])
    for i in (2, *np.argsort(-sideways), 3):
        one = np.zeros(4)
        one[i] = want[i]
        if i < 2 and sideways[i] < 0.1 * sideways.max():           # only the camera's angle: nobody asked for that direction
            continue
        if want[i] and np.count_nonzero(want) > 1:
            out += [one, 0.3 * one]
    return [*out, np.zeros(4)]


def _slewed(now: np.ndarray, want: np.ndarray) -> np.ndarray:
    """The hand velocity one step later, within its acceleration limits."""
    change = want - now
    size = float(np.linalg.norm(change[:3]))
    if size > limits.HAND_ACCEL * limits.TICK_S:
        change[:3] *= limits.HAND_ACCEL * limits.TICK_S / size
    change[3] = min(max(change[3], -TWIST_ACCEL * limits.TICK_S), TWIST_ACCEL * limits.TICK_S)
    out = now + change
    out[np.abs(out) < 1e-9] = 0.0
    return out


def _beside(b: Box, x: float, y: float) -> float:
    """How far a point is from a box on the map (0: inside)."""
    return math.hypot(max(b[0] - x, x - b[2], 0), max(b[1] - y, y - b[3], 0))


def _cm(far: float) -> str:
    return f"{math.ceil(100 * far)} cm"


def _thing(touch: str) -> str:
    """'kitchen_low_table and bracelet_link' in a person's words."""
    a = touch.split(" and ")[0]
    b = touch.split(" and ")[-1]
    name = next((x for x in (a, b) if not x.endswith(("_link", "_pad1", "_pad2")) and x not in ("base", "base_link")), a)
    return "wall" if name.startswith("wall_") else name.removesuffix("_box").lower().replace("_", " ")

