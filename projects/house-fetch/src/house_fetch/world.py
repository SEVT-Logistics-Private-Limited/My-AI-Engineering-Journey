"""The simulated house: walls, furniture, three blocks and the TidyBot, built with ``MjSpec`` from a ``House``.

A compiled model keeps old collision data when a size is edited, so every change of size means a new ``World``.
``reset(seed)`` puts one block in each fetch room; colour, spot and rotation come from the seed alone.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import mujoco
import numpy as np

from . import limits
from .house import BLOCK_RGB, FETCH_ROOMS, HALF_M, PROJECT, WALL_HEIGHT, House, Marker, Surface

ROBOT_XML = PROJECT / "assets" / "stanford_tidybot" / "tidybot.xml"
BASE_JOINTS = ("joint_x", "joint_y", "joint_th")
ARM_JOINTS = tuple(f"joint_{i}" for i in range(1, 8))
PARK = (-3.0, -3.0)                     # blocks that are not in play wait outside the house
SETTLE_S = 0.4
PAD_FACE_M = 0.004 * 2                  # both pads' half thickness: from pad centres to the gap between them
MOTOR_INERTIA = 0.1                     # kg m2, ours
BLOCK_MASS = 0.05                       # 50 g, as in the plan's gripping trial
UPRIGHT_COS = math.cos(math.radians(5))

WALL_RGB = (0.90, 0.89, 0.86)
FLOOR_RGB = (0.62, 0.60, 0.57)


@dataclass(frozen=True)
class Placement:
    """Where one block starts."""

    block: str
    room: str
    surface: str
    x: float
    y: float
    yaw: float


class World:
    """One house with one robot. All poses are the simulator's truth; what the robot knows is in ``robot.py``."""

    def __init__(self, house: House | None = None):
        self.house = house or House.load()
        self.model = build_spec(self.house).compile()
        self.data = mujoco.MjData(self.model)
        m = self.model
        self.base_q = np.array([m.joint(n).qposadr[0] for n in BASE_JOINTS])
        self.arm_q = np.array([m.joint(n).qposadr[0] for n in ARM_JOINTS])
        self.arm_v = np.array([m.joint(n).dofadr[0] for n in ARM_JOINTS])
        self.base_u = np.array([m.actuator(n).id for n in BASE_JOINTS])
        self.arm_u = np.array([m.actuator(n).id for n in ARM_JOINTS])
        self.finger_u = m.actuator("fingers_actuator").id
        # A motor's own damping makes it trail its command by damping / stiffness seconds (0.05 to 0.1 s, up to 2 cm at the
        # hand). Asking for the place it should be at that much later takes the lag out (docs/failures.md, H4).
        self._lead_arm = -m.actuator_biasprm[self.arm_u, 2] / m.actuator_gainprm[self.arm_u, 0]
        self._lead_base = -m.actuator_biasprm[self.base_u, 2] / m.actuator_gainprm[self.base_u, 0]
        self.driver_q = np.array([m.joint(n).qposadr[0] for n in ("left_driver_joint", "right_driver_joint")])
        self.block_ids = {b: m.body(b).id for b in self.house.block_types}
        self.block_q = {b: m.joint(f"{b}_free").qposadr[0] for b in self.house.block_types}
        self.block_v = {b: m.joint(f"{b}_free").dofadr[0] for b in self.house.block_types}
        self.wrist_cam = m.camera("wrist").id
        self.pinch = m.site("pinch_site").id
        self.pads = {side: np.array([m.geom(f"{side}_pad{i}").id for i in (1, 2)]) for side in ("left", "right")}
        self._classify()
        self.placements: list[Placement] = []
        self.tap: Any = None                                # the recorder, told before and after every control step

    def _classify(self) -> None:
        """Which pairs of shapes may touch. Everything else the robot touches is a contact."""
        m = self.model
        n = m.ngeom
        root = m.body_rootid[m.geom_bodyid]
        self.is_robot = root == m.body("base_link").id
        hand = m.body("base").id                                # the gripper's own body, below the wrist
        in_hand = np.zeros(m.nbody, bool)
        for b in range(m.nbody):
            p = b
            while p and p != hand:
                p = m.body_parentid[p]
            in_hand[b] = p == hand
        self.is_hand = in_hand[m.geom_bodyid]
        self.is_block = np.isin(m.geom_bodyid, list(self.block_ids.values()))
        self.block_of_geom = {int(m.body_geomadr[i]): b for b, i in self.block_ids.items()}
        allowed = np.ones((n, n), bool)
        robot, hand_g, block = self.is_robot, self.is_hand, self.is_block
        allowed[robot, :] = False
        allowed[:, robot] = False
        allowed[np.ix_(hand_g, hand_g)] = True
        allowed[np.ix_(hand_g, block)] = True
        allowed[np.ix_(block, hand_g)] = True
        self.allowed = allowed
        self.contact_ids = np.zeros((0, 2), int)

    # -- state -------------------------------------------------------------------------------------------------------

    def place_blocks(self, placements: list[Placement]) -> None:
        """Put blocks just above their surfaces; blocks not named wait outside."""
        d, half = self.data, self.house.block_size / 2
        named = {p.block: p for p in placements}
        for i, b in enumerate(self.house.block_types):
            q, v = self.block_q[b], self.block_v[b]
            if b in named:
                p = named[b]
                x, y, yaw, z = p.x, p.y, p.yaw, self.house.surfaces[p.surface].height + half + 0.001
            else:
                x, y, yaw, z = PARK[0] - 0.2 * i, PARK[1], 0.0, half + 0.001
            d.qpos[q:q + 7] = [x, y, z, math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
            d.qvel[v:v + 6] = 0
        self.placements = list(placements)

    def set_robot(self, pose: tuple[float, float, float], arm: np.ndarray) -> None:
        d = self.data
        d.qpos[self.base_q] = pose
        d.qpos[self.arm_q] = arm
        d.ctrl[self.base_u] = pose
        d.ctrl[self.arm_u] = arm
        d.ctrl[self.finger_u] = 0

    def reset(self, seed: int, surfaces: dict[str, str] | None = None, arm: np.ndarray | None = None,
              start: tuple[float, float, float] | None = None, empty: tuple[str, ...] = (),
              put: tuple[str, str] | None = None) -> list[Placement]:
        """A new world from the seed: robot at home (or ``start``), one block per fetch room except ``empty`` ones.

        ``surfaces`` says which surface is in use in each room (default: the Stage 1 surfaces). ``put`` is a block and
        the room it must be in: it changes places with the one the seed put there."""
        rng = np.random.default_rng(seed)
        surfaces = surfaces or {r: self.house.stage_surface(r, 1).name for r in FETCH_ROOMS}
        blocks = rng.permutation(self.house.block_types)
        if put:
            i, k = FETCH_ROOMS.index(put[1]), list(blocks).index(put[0])
            blocks[[i, k]] = blocks[[k, i]]
        placements = []
        for room, block in zip(FETCH_ROOMS, blocks, strict=True):
            s = self.house.surfaces[surfaces[room]]
            x, y, yaw = random_spot(rng, s)                     # drawn even when unused: the other rooms don't change
            if room not in empty:
                placements.append(Placement(str(block), room, s.name, x, y, yaw))
        mujoco.mj_resetData(self.model, self.data)
        self.set_robot(start or self.house.home, np.zeros(7) if arm is None else arm)
        self.place_blocks(placements)
        mujoco.mj_forward(self.model, self.data)
        mujoco.mj_step(self.model, self.data, round(SETTLE_S / limits.PHYSICS_S))
        self.data.time = 0.0
        return placements

    def advance(self, sent: np.ndarray) -> tuple[int, int] | None:
        """One control step of physics: wheels, arm and fingers move evenly to where they are told to be. Everything that
        moves the simulation is in ``sent`` (base start 3, base move 3, joint start 7, joint move 7, fingers 1), so a list of
        them and the start state replay a run exactly. Returns a forbidden contact, if there was one."""
        if self.tap:
            self.tap.before(sent)
        d, bad = self.data, None
        start, move, q0, dq = sent[:3], sent[3:6], sent[6:13], sent[13:20]
        d.ctrl[self.finger_u] = 255 * sent[20]
        for i in range(limits.SUBSTEPS):
            part = (i + 1) / limits.SUBSTEPS
            d.ctrl[self.base_u] = start + move * (part + self._lead_base / limits.TICK_S)
            d.ctrl[self.arm_u] = q0 + dq * (part + self._lead_arm / limits.TICK_S)
            mujoco.mj_step(self.model, d)
            bad = bad or self.forbidden()
        if self.tap:
            self.tap.after()
        return bad

    # -- truth, for checks and gates; the robot's own decisions never use it ------------------------------------------

    def base_pose(self) -> tuple[float, float, float]:
        x, y, th = self.data.qpos[self.base_q]
        return float(x), float(y), float(th)

    def block_pose(self, block: str) -> tuple[np.ndarray, np.ndarray]:
        i = self.block_ids[block]
        return self.data.xpos[i].copy(), self.data.xmat[i].reshape(3, 3).copy()

    def block_yaw(self, block: str) -> float:
        """Rotation about the vertical, folded to -45..45 degrees (a cube looks the same every quarter turn). It may have
        rolled onto another face, so the edge that lies flattest counts."""
        r = self.block_pose(block)[1]
        i = int(np.abs(r[2]).argmin())
        return fold_quarter(math.atan2(r[1, i], r[0, i]))

    def block_upright(self, block: str) -> bool:
        """One face is flat (any face: a cube has no top)."""
        return bool(np.abs(self.block_pose(block)[1][2]).max() >= UPRIGHT_COS)

    def block_still(self, block: str, linear: float = 0.01, angular: float = 0.1) -> bool:
        v = self.data.qvel[self.block_v[block]:self.block_v[block] + 6]
        return bool(np.linalg.norm(v[:3]) < linear and np.linalg.norm(v[3:]) < angular)

    def block_touching(self, block: str) -> set[str]:
        """What a block touches: 'hand' and/or names of things in the house."""
        out = set()
        bid = self.block_ids[block]
        gb = self.model.geom_bodyid
        for g1, g2 in self.data.contact.geom[:self.data.ncon]:
            for a, b in ((g1, g2), (g2, g1)):
                if gb[a] == bid:
                    out.add("hand" if self.is_hand[b] else self.model.geom(b).name or self.model.body(gb[b]).name)
        return out

    def pad_gap(self, d: mujoco.MjData | None = None) -> float:
        """Distance between the finger pads' faces."""
        x = (d or self.data).geom_xpos
        return float(np.linalg.norm(x[self.pads["left"]].mean(0) - x[self.pads["right"]].mean(0))) - PAD_FACE_M

    def on_pads(self, name: str) -> float:
        """How much of the finger pads' faces lies on this block between them, 0 to 1."""
        d, (at, turned), on = self.data, self.block_pose(name), []
        for a, b in zip(self.pads["left"], self.pads["right"], strict=True):
            (wide, _, long), turn = self.model.geom_size[a], d.geom_xmat[a].reshape(3, 3)
            u, v = np.meshgrid(np.linspace(-wide, wide, 12), np.linspace(-long, long, 10))
            points = (d.geom_xpos[a] + d.geom_xpos[b]) / 2 + u.reshape(-1, 1) * turn[:, 0] + v.reshape(-1, 1) * turn[:, 2]
            on.append((np.abs((points - at) @ turned) <= HALF_M).all(axis=1))
        return float(np.mean(on))

    def forbidden(self) -> tuple[int, int] | None:
        """The first pair of shapes touching that must not, or None."""
        n = self.data.ncon
        if not n:
            return None
        g = self.data.contact.geom[:n]
        ok = self.allowed[g[:, 0], g[:, 1]]
        if ok.all():
            return None
        i = int(np.argmin(ok))
        return int(g[i, 0]), int(g[i, 1])

    def describe(self, pair: tuple[int, int]) -> str:
        m = self.model
        return " and ".join(m.geom(g).name or m.body(m.geom_bodyid[g]).name for g in pair)


def fold_quarter(a: float) -> float:
    return (a + math.pi / 4) % (math.pi / 2) - math.pi / 4


def random_spot(rng: np.random.Generator, s: Surface) -> tuple[float, float, float]:
    return (float(rng.uniform(s.spawn[0], s.spawn[2])), float(rng.uniform(s.spawn[1], s.spawn[3])),
            float(rng.uniform(-math.pi, math.pi)))


def build_spec(house: House) -> mujoco.MjSpec:
    """The whole simulation as an editable spec: the vendored robot, then the house around it."""
    spec = mujoco.MjSpec.from_file(str(ROBOT_XML))
    spec.modelname = "house_fetch"
    spec.option.timestep = limits.PHYSICS_S
    # The real arm's controller cancels its own weight; the vendored model does not, and sags up to 0.2 degrees.
    for body in spec.bodies:
        if body.name not in ("world", "base_link"):
            body.gravcomp = 1.0
    # A motor behind a 100:1 gear feels like this much inertia at the joint. The vendored model leaves it out; without it a jolt
    # makes the motors overshoot on every physics step and the arm throws what it holds (docs/failures.md, H15).
    for j in spec.joints:
        if j.name in ARM_JOINTS:
            j.armature = MOTOR_INERTIA
    while spec.keys:
        spec.delete(spec.keys[0])                       # keyframes no longer fit once blocks are added
    cx, cy = house.size[0] / 2, house.size[1] / 2
    spec.stat.extent, spec.stat.center = 1.0, [cx, cy, 0.5]
    spec.visual.map.znear, spec.visual.map.zfar = 0.02, 30.0
    spec.visual.quality.shadowsize = 0
    spec.visual.headlight.ambient = [0.45, 0.45, 0.45]
    spec.visual.headlight.diffuse = [0.35, 0.35, 0.35]
    spec.visual.headlight.specular = [0, 0, 0]
    w = spec.worldbody
    w.add_light(pos=[cx, cy, 4.0], dir=[0.15, 0.1, -1], type=mujoco.mjtLightType.mjLIGHT_DIRECTIONAL,
                diffuse=[0.35, 0.35, 0.35], specular=[0, 0, 0], castshadow=False)
    w.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[0, 0, 0.05], rgba=[*FLOOR_RGB, 1])
    for i, box in enumerate(house.walls()):
        _box(w, f"wall_{i}", box, WALL_HEIGHT, WALL_RGB)
    for name, f in house.furniture.items():
        _box(w, name, f["box"], f["h"], f["colour"])
    for k in house.markers:
        _marker(spec, k, house.marker_size)
    for c in house.ceiling.values():                    # a camera that is not turned looks straight down
        w.add_camera(name=f"ceiling_{c.room}", pos=[c.x, c.y, c.z], fovy=math.degrees(c.view))
    h = house.block_size / 2
    for i, b in enumerate(house.block_types):
        body = w.add_body(name=b, pos=[PARK[0] - 0.2 * i, PARK[1], h])
        body.add_freejoint(name=f"{b}_free")
        body.add_geom(name=f"{b}_box", type=mujoco.mjtGeom.mjGEOM_BOX, size=[h, h, h], mass=BLOCK_MASS,
                      rgba=[*BLOCK_RGB[b], 1])
    return spec


def _marker(spec: mujoco.MjSpec, k: Marker, size: float) -> None:
    """A picture lying on the floor: nothing can touch it."""
    from .where import SHEET_M, picture

    name, image = f"marker_{k.id}", picture(k.id)
    t = spec.add_texture(name=name, type=mujoco.mjtTexture.mjTEXTURE_2D, width=image.shape[1], height=image.shape[0], nchannel=3)
    t.data = np.repeat(image[:, :, None], 3, 2).tobytes()
    paint = spec.add_material(name=name, reflectance=0, specular=0, shininess=0)
    paint.textures[mujoco.mjtTextureRole.mjTEXROLE_RGB] = name
    half = size * 2 / 3                                             # 6 modules and a white rim of one
    spec.worldbody.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_PLANE, size=[half, half, 0.01], pos=[k.x, k.y, SHEET_M],
                            quat=[math.cos(k.heading / 2), 0, 0, math.sin(k.heading / 2)], contype=0, conaffinity=0, material=name)


def _box(parent, name: str, box, height: float, rgb) -> None:
    x0, y0, x1, y1 = box
    parent.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX, pos=[(x0 + x1) / 2, (y0 + y1) / 2, height / 2],
                    size=[(x1 - x0) / 2, (y1 - y0) / 2, height / 2], rgba=[*rgb, 1])
