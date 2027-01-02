"""The simulated field: House Fetch's robot, with a tray on its back, among okra plants with labels.

Stem, stake and label of a plant are solid; leaves and pods are not (docs/design.md, D4). What the robot may touch is decided by
the kind of a shape, not pair by pair as in the house: a table of all pairs would need 300 MB for 1,000 plants.
"""

from __future__ import annotations

import math
from dataclasses import replace

import mujoco
import numpy as np
from house_fetch import limits
from house_fetch.arm import TUCK
from house_fetch.house import House
from house_fetch.where import SHEET_M, picture
from house_fetch.world import ARM_JOINTS, BASE_JOINTS, SETTLE_S, World, build_spec

from . import labels, shapes
from .field import Field, Plant
from .genetics import LOOKS, Truth, draw, grow

SCENERY, ROBOT, HAND, TRAY, LOAD = range(5)            # kinds of shapes
PARK = (-3.0, 3.0)                                      # markers and packets that are not in play wait outside the field
ON_SHEET = 250                                          # so many labels share one picture and one mesh
PIXELS = 4                                              # of a label's picture, for each module
LEAF_SIZES = (1.0, 0.92, 0.84, 0.76)                    # of the largest leaf
POD_M, POD_RADIUS = 0.10, 0.011
STAKE_ASIDE, STAKE_RADIUS = 0.09, 0.004                 # the stake stands beside the stem, in the row, out of reach of the pods
TOP_PLATE = 0.325                                       # height of the robot's base, without the arm's own plate
GOLDEN = math.radians(137.5)                            # from one leaf of a stem to the next

SKY, HAZE = (0.42, 0.62, 0.86), (0.86, 0.91, 0.95)
SOIL = (0.47, 0.36, 0.26, 1)
STEM = (0.36, 0.46, 0.20, 1)
STAKE = (0.72, 0.60, 0.40, 1)
GREEN, YELLOW = np.array([0.16, 0.40, 0.12]), np.array([0.86, 0.80, 0.24])
POD = (0.62, 0.80, 0.34, 1)
TRAY_RGBA = (0.20, 0.32, 0.46, 1)
LOAD_RGBA = {"marker": (0.90, 0.35, 0.10, 1), "packet": (0.93, 0.90, 0.82, 1)}

_G = mujoco.mjtGeom
_HARMLESS = {"contype": 0, "conaffinity": 0}


class FieldWorld(World):
    """One field with one robot. ``seed`` decides what the plants are like. ``markers`` and ``packets``: how many of them exist;
    they cost computer time, so a mission that only takes photos has none. ``light``: one of the kinds in the settings. ``hung``: what
    hangs at a plant instead of its own label: another code, or None if it has lost its label."""

    def __init__(self, field: Field, seed: int, markers: int = 0, packets: int = 0, light: str = "noon",
                 hung: dict[str, str | None] | None = None):
        self.hung = {p.code: p.code for p in field.plants} | (hung or {})
        self.field, self.seed, self.truth = field, seed, grow(field, seed)
        x0, y0, x1, y1 = field.ground
        s = field.settings
        self.house = House(size=(x1 - x0, y1 - y0), wall_thickness=0.0, rooms={}, doors={}, furniture={}, surfaces={}, drop_slots=(),
                           home=field.home, block_size=s["load"]["marker"]["size"][0], block_types=(), markers=field.markers,
                           marker_size=s["markers"]["size"])
        self.load = {f"{kind}_{i + 1}": kind for kind, n in (("marker", markers), ("packet", packets)) for i in range(n)}
        self._set_up(_build(self).compile())
        self.set_light(light)

    def _set_up(self, model: mujoco.MjModel) -> None:
        """What House Fetch's ``World`` and ``Robot`` look for in the model."""
        self.model, self.data = model, mujoco.MjData(model)
        m = model
        self.base_q = np.array([m.joint(n).qposadr[0] for n in BASE_JOINTS])
        self.arm_q = np.array([m.joint(n).qposadr[0] for n in ARM_JOINTS])
        self.arm_v = np.array([m.joint(n).dofadr[0] for n in ARM_JOINTS])
        self.base_u = np.array([m.actuator(n).id for n in BASE_JOINTS])
        self.arm_u = np.array([m.actuator(n).id for n in ARM_JOINTS])
        self.finger_u = m.actuator("fingers_actuator").id
        self._lead_arm = -m.actuator_biasprm[self.arm_u, 2] / m.actuator_gainprm[self.arm_u, 0]
        self._lead_base = -m.actuator_biasprm[self.base_u, 2] / m.actuator_gainprm[self.base_u, 0]
        self.driver_q = np.array([m.joint(n).qposadr[0] for n in ("left_driver_joint", "right_driver_joint")])
        self.block_ids = {n: m.body(n).id for n in self.load}
        self.block_q = {n: m.joint(f"{n}_free").qposadr[0] for n in self.load}
        self.block_v = {n: m.joint(f"{n}_free").dofadr[0] for n in self.load}
        self.wrist_cam = m.camera("wrist").id
        self.pinch = m.site("pinch_site").id
        self.pads = {side: np.array([m.geom(f"{side}_pad{i}").id for i in (1, 2)]) for side in ("left", "right")}
        self._classify()
        self.placements, self.tap = [], None

    def _classify(self) -> None:
        m, hand = self.model, self.model.body("base").id        # "base" is the gripper's own body, below the wrist
        in_hand = np.zeros(m.nbody, bool)
        for b in range(1, m.nbody):                             # a body always comes after its parent
            in_hand[b] = b == hand or in_hand[m.body_parentid[b]]
        self.is_robot = m.body_rootid[m.geom_bodyid] == m.body("base_link").id
        self.is_hand = in_hand[m.geom_bodyid]
        self.is_block = np.isin(m.geom_bodyid, list(self.block_ids.values()))
        names = np.array([m.geom(i).name for i in range(m.ngeom)])
        self.is_tray, self.is_leaf = np.strings.startswith(names, "tray_"), np.strings.startswith(names, "leaf_")
        # everything that stands in the field, one by one: not the ground, and not the sheets with the codes of 250 labels
        self.is_planted = (m.geom_bodyid == 0) & (names != "floor") & ~np.strings.startswith(names, "labels_")
        self.block_of_geom = {int(m.body_geomadr[i]): b for b, i in self.block_ids.items()}
        self.kind = np.select([self.is_block, self.is_hand, self.is_robot & ~self.is_tray, self.is_tray],
                              [LOAD, HAND, ROBOT, TRAY], SCENERY)
        ok = np.ones((5, 5), bool)
        for robot in (ROBOT, HAND, TRAY):
            ok[robot, :] = ok[:, robot] = False
        for a, b in ((HAND, HAND), (HAND, LOAD), (TRAY, LOAD)):
            ok[a, b] = ok[b, a] = True
        self.may_touch = ok

    def forbidden(self) -> tuple[int, int] | None:
        n = self.data.ncon
        if not n:
            return None
        g = self.data.contact.geom[:n]
        ok = self.may_touch[self.kind[g[:, 0]], self.kind[g[:, 1]]]
        if ok.all():
            return None
        i = int(np.argmin(ok))
        return int(g[i, 0]), int(g[i, 1])

    def reset(self, start: tuple[float, float, float] | None = None, arm: np.ndarray | None = None) -> None:
        """The robot at home (or ``start``) with its arm folded (or ``arm``); markers and packets outside the field."""
        m, d = self.model, self.data
        mujoco.mj_resetData(m, d)
        self.set_robot(start or self.field.home, np.asarray(TUCK if arm is None else arm, float))
        for i, n in enumerate(self.load):
            self.put(n, (PARK[0] - 0.15 * (i % 6), PARK[1] + 0.15 * (i // 6), 0.0))
        mujoco.mj_forward(m, d)
        mujoco.mj_step(m, d, round(SETTLE_S / limits.PHYSICS_S))
        d.time = 0.0

    def set_light(self, kind: str) -> None:
        """Where the sun stands, how bright it is, and how much light comes from everywhere."""
        m, s = self.model, self.field.settings["light"][kind]
        sun, glow = m.light("sun"), m.vis.headlight
        sun.dir[:] = np.array(s["sun_from"]) / -np.linalg.norm(s["sun_from"])
        sun.diffuse[:], sun.castshadow[:] = s["sun"], s["shadows"]
        glow.ambient[:], glow.diffuse[:] = s["around"], s["ahead"]
        mujoco.mj_camlight(m, self.data)                        # or the next picture still has the old shadows

    def put(self, name: str, at: tuple[float, float, float], yaw: float = 0.0) -> None:
        """Put a marker or packet with its foot just above this point."""
        q, v, half = self.block_q[name], self.block_v[name], self.field.settings["load"][self.load[name]]["size"][2] / 2
        self.data.qpos[q:q + 7] = [at[0], at[1], at[2] + half + 0.001, math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
        self.data.qvel[v:v + 6] = 0


# -- building the model --------------------------------------------------------------------------------------------------


def _build(world: FieldWorld) -> mujoco.MjSpec:
    """House Fetch's robot on empty ground (with its fixes for the arm), then tray, floor markers, plants and labels."""
    field = world.field
    spec = build_spec(replace(world.house, markers=()))
    spec.modelname = "farm_robot"
    x0, y0, x1, y1 = field.ground
    v = spec.visual
    v.global_.offwidth, v.global_.offheight = field.settings["photo"]
    v.global_.fovy = next(c for c in spec.cameras if c.name == "wrist").fovy
    v.quality.shadowsize, v.map.shadowclip = 4096, 1.5
    v.map.zfar = math.hypot(x1 - x0, y1 - y0) + 15
    spec.stat.center = [(x0 + x1) / 2, (y0 + y1) / 2, 0.5]
    sun = spec.lights[0]
    sun.name, sun.castshadow = "sun", True
    spec.add_texture(name="sky", type=mujoco.mjtTexture.mjTEXTURE_SKYBOX, builtin=mujoco.mjtBuiltin.mjBUILTIN_GRADIENT, rgb1=SKY,
                     rgb2=HAZE, width=256, height=1536)
    next(g for g in spec.geoms if g.name == "floor").rgba = SOIL
    _tray(spec, field)
    _floor_markers(spec, field)
    _load(spec, world)
    _plants(spec, world)
    _labels(spec, field, world.hung)
    return spec


def _tray(spec: mujoco.MjSpec, field: Field) -> None:
    """Fixed to the base. Its floor lies on the robot's top plate."""
    s, base = field.settings["tray"], next(b for b in spec.bodies if b.name == "base_link")
    (a, b), w, h, x, z = (v / 2 for v in s["size"]), s["wall"] / 2, s["height"] / 2, -s["behind"], TOP_PLATE + 0.0005
    for name, at, size in (("floor", (x, 0, z + w), (a, b, w)),
                           ("front", (x + a - w, 0, z + h), (w, b, h)), ("back", (x - a + w, 0, z + h), (w, b, h)),
                           ("left", (x, b - w, z + h), (a, w, h)), ("right", (x, -b + w, z + h), (a, w, h))):
        base.add_geom(name=f"tray_{name}", type=_G.mjGEOM_BOX, pos=at, size=size, rgba=TRAY_RGBA, mass=0.05)


def _floor_markers(spec: mujoco.MjSpec, field: Field) -> None:
    """Sheets on the ground. One picture for each number, however often it is used."""
    for number in sorted({k.id for k in field.markers}):
        _paint(spec, f"floor_marker_{number}", picture(number))
    half = field.settings["markers"]["size"] * 2 / 3                    # with its white rim, as in the house
    for i, k in enumerate(field.markers):
        spec.worldbody.add_geom(name=f"floor_marker_{i}", type=_G.mjGEOM_PLANE, size=[half, half, 0.01], pos=[k.x, k.y, SHEET_M],
                                quat=[math.cos(k.heading / 2), 0, 0, math.sin(k.heading / 2)], material=f"floor_marker_{k.id}",
                                **_HARMLESS)


def _load(spec: mujoco.MjSpec, world: FieldWorld) -> None:
    for name, kind in world.load.items():
        s = world.field.settings["load"][kind]
        body = spec.worldbody.add_body(name=name, pos=[*PARK, 0.1])
        body.add_freejoint(name=f"{name}_free")
        body.add_geom(name=f"{name}_box", type=_G.mjGEOM_BOX, size=[v / 2 for v in s["size"]], mass=s["mass"], rgba=LOAD_RGBA[kind])


def _plants(spec: mujoco.MjSpec, world: FieldWorld) -> None:
    reach = world.field.settings["plant"]["leaf_reach"]
    for i, part in enumerate(LEAF_SIZES):
        _mesh(spec, f"leaf{i}", *shapes.leaf(reach * part))
    _mesh(spec, "pod", *shapes.pod(POD_M, POD_RADIUS))
    for p in world.field.plants:
        _plant(spec, world, p, world.truth[p.code])


def _plant(spec: mujoco.MjSpec, world: FieldWorld, p: Plant, truth: Truth) -> None:
    """Shows its true scores: height and pods as they are, and a plant that resists the yellow vein disease badly is yellow.
    The top of the stem is the highest point of the plant."""
    w, s, lab, rng = spec.worldbody, world.field.settings["plant"], world.field.settings["label"], draw(
        world.seed, world.field.generation, p, LOOKS)
    h, r = truth.height, s["stem_radius"]
    w.add_geom(name=f"stem_{p.code}", type=_G.mjGEOM_CAPSULE, size=[r, 0, 0], fromto=[p.x, p.y, 0, p.x, p.y, h - r], rgba=STEM)
    sick = (9 - truth.scores["yvmv_resistance"]) / 8
    turn = rng.uniform(0, 2 * math.pi)
    for i in range(s["leaves"]):
        up = i / (s["leaves"] - 1)                                      # 0: the lowest leaf, 1: the highest
        size = min(int(rng.integers(0, 2) + 2.4 * up), len(LEAF_SIZES) - 1)
        part = np.clip(sick + rng.uniform(-0.12, 0.12), 0, 1)
        w.add_geom(name=f"leaf_{p.code}_{i}", type=_G.mjGEOM_MESH, meshname=f"leaf{size}", pos=[p.x, p.y, h * (0.24 + 0.68 * up)],
                   quat=_turn(turn + i * GOLDEN + rng.uniform(-0.3, 0.3), -rng.uniform(0.0, 0.35)),
                   rgba=[*(GREEN + part * (YELLOW - GREEN)) * rng.uniform(0.9, 1.1), 1], **_HARMLESS)
    turn = rng.uniform(0, 2 * math.pi)
    for i in range(truth.pods):
        a, up = turn + i * GOLDEN, 0.36 + 0.46 * (i + 0.5) / truth.pods
        w.add_geom(name=f"pod_{p.code}_{i}", type=_G.mjGEOM_MESH, meshname="pod", quat=_turn(a, rng.uniform(0.35, 0.6)),
                   pos=[p.x + r * math.cos(a), p.y + r * math.sin(a), h * up], rgba=POD, **_HARMLESS)
    z, x, back = lab["height"], p.x + STAKE_ASIDE, p.y - lab["out"] + 0.004 + STAKE_RADIUS
    for name, a, b in (("stake", (x, p.y, 0), (x, p.y, z + 0.04)), ("arm", (x, p.y, z), (x, back, z)),
                       ("bar", (x, back, z), (p.x, back, z))):
        w.add_geom(name=f"{name}_{p.code}", type=_G.mjGEOM_CAPSULE, size=[STAKE_RADIUS, 0, 0], fromto=[*a, *b], rgba=STAKE)


def _labels(spec: mujoco.MjSpec, field: Field, hung: dict[str, str | None]) -> None:
    """A solid white board for each plant, and the codes on shared sheets in front of them: MuJoCo has room for 1,000 materials."""
    s = field.settings["label"]
    modules = labels.MODULES + 2 * s["rim_modules"]
    half, cell = s["code"] * modules / labels.MODULES / 2, modules * PIXELS
    across = math.ceil(math.sqrt(ON_SHEET))
    for start in range(0, len(field.plants), ON_SHEET):
        sheet = np.full((across * cell, across * cell), 255, np.uint8)
        points, uv = [], []
        for i, p in enumerate(field.plants[start:start + ON_SHEET]):
            if (code := hung[p.code]) is None:
                continue
            row, col = divmod(i, across)
            sheet[row * cell:(row + 1) * cell, col * cell:(col + 1) * cell] = np.kron(
                labels.draw(code, s["rim_modules"]), np.ones((PIXELS, PIXELS), np.uint8))
            y, z = p.y - s["out"], s["height"]
            spec.worldbody.add_geom(name=f"label_{p.code}", type=_G.mjGEOM_BOX, pos=[p.x, y + 0.002, z], size=[half, 0.002, half],
                                    rgba=[1, 1, 1, 1])
            # seen from the lane, x runs to the right: upper left, upper right, lower right, lower left
            points += [(p.x + a * half, y - 0.0005, z + b * half) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
            uv += [((col + a) / across, (row + b) / across) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
        name = f"labels_{start // ON_SHEET}"
        _paint(spec, name, sheet)
        faces = np.array([(k, k + 3, k + 2, k, k + 2, k + 1) for k in range(0, len(points), 4)]).reshape(-1, 3)
        _mesh(spec, name, np.array(points), faces, np.array(uv))
        spec.worldbody.add_geom(name=name, type=_G.mjGEOM_MESH, meshname=name, material=name, **_HARMLESS)


def _turn(yaw: float, lean: float) -> list[float]:
    """First lean from upright towards x (a negative lean lifts what lies along x), then turn about the vertical."""
    a, b = (math.cos(yaw / 2), math.sin(yaw / 2)), (math.cos(lean / 2), math.sin(lean / 2))
    return [a[0] * b[0], -a[1] * b[1], a[0] * b[1], a[1] * b[0]]


def _paint(spec: mujoco.MjSpec, name: str, grey: np.ndarray) -> None:
    t = spec.add_texture(name=name, type=mujoco.mjtTexture.mjTEXTURE_2D, width=grey.shape[1], height=grey.shape[0], nchannel=3)
    t.data = np.repeat(grey[:, :, None], 3, 2).tobytes()
    paint = spec.add_material(name=name, reflectance=0, specular=0, shininess=0)
    paint.textures[mujoco.mjtTextureRole.mjTEXROLE_RGB] = name


def _mesh(spec: mujoco.MjSpec, name: str, points: np.ndarray, faces: np.ndarray, uv: np.ndarray | None = None) -> None:
    """Counted as a thin shell: none of them has an inside, and nothing here is moved by its weight."""
    m = spec.add_mesh(name=name, uservert=points.astype(float).ravel().tolist(), userface=faces.astype(int).ravel().tolist())
    m.inertia = mujoco.mjtMeshInertia.mjMESH_INERTIA_SHELL
    if uv is not None:
        m.usertexcoord = uv.astype(float).ravel().tolist()
        m.userfacetexcoord = faces.astype(int).ravel().tolist()
