"""Human teleoperation: control names in, the policies' 4-D action out.

Keyboard, touch and gamepad all send the same control names (``forward``,
``toggle_gripper``, ...); this module is the one tested place that turns them
into ``[dx, dy, dz, gripper]``. Nothing here is tied to pick-and-place: the
remote server only talks to ``ControllableSim``, and ``PickPlaceSim`` /
``PickLiftSim`` adapt the Gymnasium environments to it.

Directions follow the operator's camera (``OperatorView``): forward moves into
the screen, left moves screen-left, up is +z. With ``view_yaw=0`` they are the
robot's own frame: forward is away from the base (+x), left is +y.
"""

from __future__ import annotations

import functools
import importlib.util
import math
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from .config import Config, TeleopConfig
from .task import GOAL_RGBA

CONTROLS = ("forward", "back", "left", "right", "up", "down")
EVENTS = ("toggle_gripper", "reset", "pause", "speed")

_DIRECTIONS = {
    "forward": (1.0, 0.0, 0.0), "back": (-1.0, 0.0, 0.0),
    "left": (0.0, 1.0, 0.0), "right": (0.0, -1.0, 0.0),
    "up": (0.0, 0.0, 1.0), "down": (0.0, 0.0, -1.0),
}


@dataclass(frozen=True)
class Event:
    name: str
    value: int | None = None


@dataclass(frozen=True)
class Command:
    """One poll of an input source: the controls held right now, and new one-shot events."""

    held: frozenset[str] = frozenset()
    events: tuple[Event, ...] = ()


@dataclass
class TeleopState:
    gripper_closed: bool = False
    speed: int = 1           # index into TeleopConfig.speeds
    paused: bool = False


def to_action(held: Iterable[str], state: TeleopState, speeds: list[float], view_yaw: float = 0.0) -> np.ndarray:
    """Held controls -> ``[dx, dy, dz, gripper]`` in the env's action range [-1, 1].

    Opposite controls cancel. Diagonals are normalised, so holding forward and
    left moves no faster than forward alone. ``view_yaw`` (radians) is the
    heading of the operator's camera on the table: horizontal directions turn
    with it, so forward always moves into the screen. The gripper is a latch
    held in ``state``, so letting go of every key never drops the cube.
    """
    v = np.zeros(3)
    for name in held:
        if name not in _DIRECTIONS:
            raise ValueError(f"unknown control {name!r}")
        v += _DIRECTIONS[name]
    norm = float(np.linalg.norm(v))
    if norm > 1.0:
        v /= norm
    c, s = math.cos(view_yaw), math.sin(view_yaw)
    v[0], v[1] = c * v[0] - s * v[1], s * v[0] + c * v[1]
    return np.r_[v * speeds[state.speed], 1.0 if state.gripper_closed else -1.0]


VIEW_NEAR, VIEW_FAR = 0.05, 5.0      # the operator camera's clip planes (m), for the server's frames and the 3D view
# Robot links with a mesh, in the order the 3D view's poses arrive (web/models/panda.glb has a node per link).
VISUAL_LINKS = ("panda_link0", "panda_link1", "panda_link2", "panda_link3", "panda_link4", "panda_link5",
                "panda_link6", "panda_link7", "panda_hand", "panda_leftfinger", "panda_rightfinger")


@dataclass(frozen=True)
class OperatorView:
    """The remote operator's camera (``teleop.view_*`` in the config).

    Separate from the presentation camera used for videos: it faces the robot
    across the table, where the arm can't hide the cube or the goal, and the
    controls follow it.
    """

    eye: tuple[float, float, float]
    target: tuple[float, float, float]
    fov_deg: float

    @classmethod
    def from_config(cls, cfg: TeleopConfig) -> OperatorView:
        return cls(tuple(cfg.view_eye), tuple(cfg.view_target), float(cfg.view_fov_deg))

    @property
    def yaw(self) -> float:
        """Heading of the view on the table, in radians from the robot's +x axis."""
        return math.atan2(self.target[1] - self.eye[1], self.target[0] - self.eye[0])

    def render(self, client: int, width: int, height: int) -> np.ndarray:
        import pybullet as p

        view = p.computeViewMatrix(self.eye, self.target, [0, 0, 1])
        proj = p.computeProjectionMatrixFOV(self.fov_deg, width / height, VIEW_NEAR, VIEW_FAR)
        _, _, rgba, _, _ = p.getCameraImage(width, height, view, proj, renderer=p.ER_TINY_RENDERER,
                                            flags=p.ER_NO_SEGMENTATION_MASK, physicsClientId=client)
        return np.reshape(rgba, (height, width, 4))[..., :3].astype(np.uint8)


# ---------------------------------------------------------------------- inputs
class InputSource(Protocol):
    def poll(self) -> Command: ...


class ScriptedInput:
    """Commands from a list or a callable (tests, demos). After a list runs out, nothing is held."""

    def __init__(self, commands: Iterable[Command] | Callable[[], Command]):
        self._next: Callable[[], Command]
        if callable(commands):
            self._next = commands
        else:
            it: Iterator[Command] = iter(commands)
            self._next = lambda: next(it, Command())

    def poll(self) -> Command:
        return self._next()


# ------------------------------------------------------------------- simulators
@dataclass
class StepResult:
    obs: np.ndarray
    terminated: bool
    truncated: bool
    info: dict[str, Any] = field(default_factory=dict)


class ControllableSim(Protocol):
    """What the remote layer needs from any simulator."""

    view_yaw: float                                # heading of the frames it renders; controls follow it
    renderer: str                                  # what draws the frames, for the logs

    def reset(self, seed: int | None = None) -> dict[str, Any]: ...
    def step(self, action: np.ndarray) -> StepResult: ...
    def render_frame(self, width: int, height: int) -> np.ndarray: ...
    def status(self) -> dict[str, Any]: ...      # task-specific HUD fields
    def close(self) -> None: ...


_EGL_PROBE = """
import importlib.util, sys
import numpy as np, pybullet as p, pybullet_data
c = p.connect(p.DIRECT)
if p.loadPlugin(importlib.util.find_spec("eglRenderer").origin, "_eglRendererPlugin", physicsClientId=c) < 0:
    sys.exit(4)
p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=c)
p.loadURDF("plane.urdf", physicsClientId=c)
view = p.computeViewMatrix([1, 1, 1], [0, 0, 0], [0, 0, 1])
proj = p.computeProjectionMatrixFOV(60, 4 / 3, 0.05, 5)
rgba = p.getCameraImage(32, 24, view, proj, physicsClientId=c)[2]
sys.exit(0 if np.asarray(rgba, dtype=float).std() > 1 else 5)
"""


@functools.lru_cache(maxsize=1)
def egl_available(timeout_s: float = 60.0) -> bool:
    """Whether PyBullet's EGL plugin loads and draws on this machine (Linux with libEGL).

    Tested in a throwaway process, once per process: when EGL can't start, the
    plugin ends the whole process (it calls ``exit``) instead of reporting an error.
    """
    if importlib.util.find_spec("eglRenderer") is None:
        return False
    try:
        probe = subprocess.run([sys.executable, "-c", _EGL_PROBE], capture_output=True, timeout=timeout_s)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def resolve_renderer(mode: str) -> str:
    """``teleop.renderer`` -> what will draw: "auto" becomes "egl" where it works, else "tiny"."""
    if mode not in ("auto", "egl", "tiny"):
        raise ValueError(f"unknown renderer {mode!r}")
    return ("egl" if egl_available() else "tiny") if mode == "auto" else mode


def enable_egl(client: int) -> int | None:
    """Load PyBullet's EGL renderer plugin; return its id, or None if it didn't load.

    With Mesa's CPU rasterizer (llvmpipe) it renders the operator view about
    twice as fast as TinyRenderer (scripts/bench_stream.py). Only bodies loaded
    after the plugin are drawn; the envs rebuild the world on every reset, so it
    must be loaded before the first ``reset``. Check ``egl_available`` first.
    """
    import pybullet as p

    spec = importlib.util.find_spec("eglRenderer")
    if spec is None or spec.origin is None:
        return None
    plugin = p.loadPlugin(spec.origin, "_eglRendererPlugin", physicsClientId=client)
    return plugin if plugin >= 0 else None


class _EnvSim:
    """Shared adapter for the Gymnasium envs: frames come from the operator's camera.

    ``teleop.renderer``: "tiny" is PyBullet's TinyRenderer; "egl" its OpenGL
    plugin; "auto" picks EGL where ``egl_available``. A blank first picture
    falls back to TinyRenderer (or fails, if EGL was asked for explicitly).
    """

    def __init__(self, env: Any, cfg: Config):
        self.env = env
        self.view = OperatorView.from_config(cfg.teleop)
        self.view_yaw = self.view.yaw
        self._mode = resolve_renderer(cfg.teleop.renderer)
        self._egl = enable_egl(env.scene.client) if self._mode == "egl" else None
        self._requested = cfg.teleop.renderer
        if self._mode == "egl" and self._egl is None:
            raise RuntimeError("teleop.renderer is 'egl', but PyBullet's EGL plugin did not load (needs libEGL)")
        self._egl_checked = self._egl is None
        self._info: dict[str, Any] = {}
        self._links: tuple[list[float], list[int]] | None = None   # base link pose, link indices (see poses)

    @property
    def renderer(self) -> str:
        return "egl" if self._egl is not None else "tiny"

    def reset(self, seed: int | None = None) -> dict[str, Any]:
        _, self._info = self.env.reset(seed=seed)         # rebuilds the world, so the EGL plugin sees it
        if not self._egl_checked:
            self._egl_checked = True
            if self.view.render(self.env.scene.client, 64, 48).std() < 1.0:   # a blank picture: EGL can't draw here
                import pybullet as p

                p.unloadPlugin(self._egl, physicsClientId=self.env.scene.client)
                self._egl = None
                if self._requested == "egl":
                    raise RuntimeError("teleop.renderer is 'egl', but the EGL plugin renders blank frames")
        return self._info

    def step(self, action: np.ndarray) -> StepResult:
        obs, _, terminated, truncated, self._info = self.env.step(action)
        return StepResult(obs, terminated, truncated, self._info)

    def render_frame(self, width: int, height: int) -> np.ndarray:
        return self.view.render(self.env.scene.client, width, height)

    def close(self) -> None:
        self.env.close()

    def poses(self) -> dict[str, Any]:
        """World poses for the browser's 3D view, each ``[x, y, z, qx, qy, qz, qw]`` (metres; PyBullet's
        quaternion order, which is three.js's too): ``links`` in ``VISUAL_LINKS`` order, and ``cube_pose``.

        Link poses are URDF link frames, where the meshes are defined. The base is fixed and body ids
        survive every rebuild of the world (``Scene`` checks), so its pose and the link indices are
        looked up once.
        """
        import pybullet as p

        scene = self.env.scene
        c, robot = scene.client, scene.robot_id
        if self._links is None:
            by_name = {p.getJointInfo(robot, j, physicsClientId=c)[12].decode(): j
                       for j in range(p.getNumJoints(robot, physicsClientId=c))}
            com_pos, com_orn = p.getBasePositionAndOrientation(robot, physicsClientId=c)
            info = p.getDynamicsInfo(robot, -1, physicsClientId=c)           # [3], [4]: the base's inertial frame
            pos, orn = p.multiplyTransforms(com_pos, com_orn, *p.invertTransform(info[3], info[4]))
            self._links = (_pose(pos, orn), [by_name[name] for name in VISUAL_LINKS[1:]])
        base, indices = self._links
        states = p.getLinkStates(robot, indices, computeForwardKinematics=1, physicsClientId=c)
        cube_pos, cube_orn = p.getBasePositionAndOrientation(scene.object_id, physicsClientId=c)
        return {"links": [base] + [_pose(st[4], st[5]) for st in states], "cube_pose": _pose(cube_pos, cube_orn)}

    def _positions(self, max_release: float | None, lifted: bool) -> dict[str, Any]:
        """Where things are, for the HUD's height readout (and scripted players).

        ``height``: the held cube's bottom above the table, else the gripper's.
        ``release_ok``: opening the gripper now would count as setting the cube down
        (it has been lifted, as the success rule requires, and is low enough).
        """
        ee = self.env.controller.ee_position()
        cube = self.env.scene.object_state().position
        held = bool(self._info.get("grasped", False))
        cube_bottom = float(cube[2]) - self.env.cfg.object.size / 2
        return {"ee": _mm(ee), "cube": _mm(cube), "held": held,
                "height": round(cube_bottom if held else float(ee[2]), 3),
                "release_ok": bool(held and lifted and max_release is not None and cube_bottom <= max_release)}


def _mm(v: Any) -> list[float] | None:
    return None if v is None else [round(float(x), 3) for x in v]


def _pose(pos: Any, orn: Any) -> list[float]:
    return [round(float(x), 4) for x in (*pos, *orn)]          # 0.1 mm, and about 0.01 degrees


class PickPlaceSim(_EnvSim):
    """``PickPlaceEnv`` behind ``ControllableSim``: pick the cube up, set it down on the goal."""

    def __init__(self, cfg: Config):
        from .env_place import PickPlaceEnv  # lazy: keeps this module light for tests of the core

        # People watch the operator view; the policy's observation is never needed.
        super().__init__(PickPlaceEnv(cfg, obs_source="ground_truth"), cfg)
        self._max_release = cfg.place.max_release_height

    def status(self) -> dict[str, Any]:
        return {"lifted": bool(self._info.get("lifted", False)),
                "dist_to_goal": round(float(self._info.get("distance_to_goal", 0.0)), 4),
                "limit_hit": self.env.at_workspace_limit,
                "outcome": self._info.get("outcome"),
                "goal": _mm(self._info.get("goal")),
                **self._positions(self._max_release, lifted=bool(self._info.get("lifted", False)))}


class PickLiftSim(_EnvSim):
    """``PickLiftEnv`` behind ``ControllableSim``: pick the cube up and lift it 5 cm."""

    def __init__(self, cfg: Config):
        from .env import PickLiftEnv

        super().__init__(PickLiftEnv(cfg, obs_source="ground_truth"), cfg)
        self._success_lift = cfg.task.success_lift

    def status(self) -> dict[str, Any]:
        return {"lifted": bool(self._info.get("grasped") and self._info.get("lift", 0.0) >= self._success_lift),
                "dist_to_goal": None,
                "limit_hit": self.env.at_workspace_limit,
                "outcome": "success" if self._info.get("is_success") else None,
                "goal": None,
                **self._positions(None, lifted=False)}


SIMS: dict[str, Callable[[Config], ControllableSim]] = {"place": PickPlaceSim, "lift": PickLiftSim}


def make_sim(task: str, cfg: Config) -> ControllableSim:
    if task not in SIMS:
        raise ValueError(f"unknown task {task!r}; use one of {sorted(SIMS)}")
    return SIMS[task](cfg)


def scene_description(cfg: Config, task: str) -> dict[str, Any]:
    """What the browser needs to draw the scene itself (web/viewer3d.js); the server sends it once per
    connection. Everything that moves arrives later, in each state (``poses``)."""
    return {
        "model": "models/panda.glb",
        "links": list(VISUAL_LINKS),
        "cube": {"size": cfg.object.size, "rgba": list(cfg.object.color_rgba)},
        "goal": {"radius": cfg.place.goal_tolerance, "rgba": list(GOAL_RGBA)} if task == "place" else None,
        "camera": {"eye": list(cfg.teleop.view_eye), "target": list(cfg.teleop.view_target),
                   "fov_deg": cfg.teleop.view_fov_deg, "near": VIEW_NEAR, "far": VIEW_FAR},
        "workspace": {"x": list(cfg.workspace.object_x), "y": list(cfg.workspace.object_y)},
        "period_s": cfg.sim.time_step * cfg.sim.control_substeps,
    }


# ---------------------------------------------------------------------- session
@dataclass
class TickResult:
    stepped: bool
    state: dict[str, Any]
    episode_end: dict[str, Any] | None = None


class TeleopSession:
    """One person driving one simulator, one control tick at a time.

    The env's time limit does not apply to humans: only success or a terminal
    failure ends an episode, and a new one starts ``auto_reset_s`` later (or on
    a ``reset`` event).
    """

    def __init__(self, sim: ControllableSim, inp: InputSource, cfg: TeleopConfig, period_s: float,
                 seed: int | None = None):
        if period_s <= 0:
            raise ValueError("period_s must be positive")
        self.sim, self.inp, self.cfg, self.period_s = sim, inp, cfg, period_s
        self.state = TeleopState(speed=cfg.default_speed)
        self._rng = np.random.default_rng(seed)
        self._auto_reset_ticks = int(round(cfg.auto_reset_s / period_s))
        self.episode = 0
        self.reset()

    def reset(self) -> None:
        self.sim.reset(seed=int(self._rng.integers(2**31 - 1)))
        self.state.gripper_closed = False
        self.state.paused = False
        self.episode += 1
        self.steps = 0
        self._ended_ticks: int | None = None     # ticks since the episode ended, or None
        self._outcome: str | None = None

    @property
    def ended(self) -> bool:
        return self._ended_ticks is not None

    def tick(self) -> TickResult:
        cmd = self.inp.poll()
        if self._apply(cmd):                      # a reset event starts a new episode at once
            return TickResult(False, self._telemetry())
        if self.ended:
            self._ended_ticks += 1
            if self._ended_ticks >= self._auto_reset_ticks:
                self.reset()
            return TickResult(False, self._telemetry())
        if self.state.paused:
            return TickResult(False, self._telemetry())
        res = self.sim.step(to_action(cmd.held, self.state, self.cfg.speeds, self.sim.view_yaw))
        self.steps += 1
        episode_end = None
        if res.terminated:                        # time-limit truncation is ignored on purpose
            self._ended_ticks = 0
            self._outcome = str(res.info.get("outcome") or ("success" if res.info.get("is_success") else "ended"))
            episode_end = {"outcome": self._outcome.upper(), "seconds": round(self.steps * self.period_s, 2),
                           "episode": self.episode}
        return TickResult(True, self._telemetry(), episode_end)

    def _apply(self, cmd: Command) -> bool:
        """Apply one-shot events; return True if the episode was reset."""
        for ev in cmd.events:
            if ev.name == "toggle_gripper":
                self.state.gripper_closed = not self.state.gripper_closed
            elif ev.name == "pause":
                self.state.paused = not self.state.paused
            elif ev.name == "speed" and ev.value is not None:
                self.state.speed = int(np.clip(ev.value, 0, len(self.cfg.speeds) - 1))
            elif ev.name == "reset":
                self.reset()
                return True
            elif ev.name not in EVENTS:
                raise ValueError(f"unknown event {ev.name!r}")
        return False

    def _telemetry(self) -> dict[str, Any]:
        st = self.sim.status()                      # task-specific fields (positions, height, ...) pass through
        return {**st, "gripper": "closed" if self.state.gripper_closed else "open",
                "speed": self.state.speed + 1, "paused": self.state.paused,
                "step": self.steps, "episode": self.episode, "ended": self.ended,
                "lifted": st.get("lifted", False), "dist_to_goal": st.get("dist_to_goal"),
                "limit_hit": st.get("limit_hit", False), "outcome": self._outcome}


__all__ = [
    "CONTROLS", "EVENTS", "Command", "ControllableSim", "Event", "InputSource", "OperatorView", "PickLiftSim",
    "PickPlaceSim", "egl_available", "enable_egl", "resolve_renderer", "scene_description",
    "ScriptedInput", "StepResult", "TeleopSession", "TeleopState", "TickResult", "VISUAL_LINKS", "make_sim",
    "to_action",
]
