"""Human teleoperation: control names in, the policies' 4-D action out.

Keyboard, touch and gamepad all send the same control names (``forward``,
``toggle_gripper``, ...); this module is the one tested place that turns them
into ``[dx, dy, dz, gripper]``. Nothing here is tied to pick-and-place: the
remote server only talks to ``ControllableSim``, and ``PickPlaceSim`` /
``PickLiftSim`` adapt the Gymnasium environments to it.

Directions follow the operator's camera (``OperatorView``): forward moves into
the screen, left moves screen-left, up is +z. With ``view_yaw=0`` they are the
robot's own frame: forward is away from the base (+x), left is +y.

The trained policies can drive the same session instead ("Watch the AI", see
``TeleopSession``): the person watching takes the wheel back by moving or gripping.
"""

from __future__ import annotations

import functools
import importlib.util
import logging
import math
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from .agent import LearnedPickPlace, MlpActor
from .config import AutopilotConfig, Config, TeleopConfig, project_path
from .planning.executor import PlanExecutor, Sight
from .task import GOAL_RGBA
from .zones import zones_from_config

logger = logging.getLogger(__name__)

CONTROLS = ("forward", "back", "left", "right", "up", "down")
EVENTS = ("toggle_gripper", "reset", "pause", "speed", "autopilot")
# While the AI drives, these (or any held movement control) hand the wheel back to the person.
TAKEOVER_EVENTS = frozenset({"toggle_gripper", "autopilot"})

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
        self._obs: np.ndarray | None = None
        self._info: dict[str, Any] = {}
        self._links: tuple[list[float], list[int]] | None = None   # base link pose, link indices (see poses)
        self._pilot_obs_source = "ground_truth"                   # what the AI sees the cube with (make_pilot)

    @property
    def renderer(self) -> str:
        return "egl" if self._egl is not None else "tiny"

    def reset(self, seed: int | None = None, target_zone: str | None = None) -> dict[str, Any]:
        if target_zone is not None and not hasattr(self.env, "target_zone"):
            raise ValueError("this task has no zones")
        options = None if target_zone is None else {"target_zone": target_zone}
        self._obs, self._info = self.env.reset(seed=seed, options=options)  # rebuilds the world, so the EGL plugin sees it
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
        self._obs, _, terminated, truncated, self._info = self.env.step(action)
        return StepResult(self._obs, terminated, truncated, self._info)

    # -------------------------------------------- the AI at the wheel (TeleopSession's autopilot)
    @property
    def obs(self) -> np.ndarray | None:
        """The newest observation, what a policy acts on."""
        return self._obs

    @property
    def info(self) -> dict[str, Any]:
        return self._info

    @property
    def substeps(self) -> int:
        """Physics steps per control step."""
        return self.env.cfg.sim.control_substeps

    @property
    def camera_frames(self) -> int:
        """Pictures the AI's camera has taken (it takes one per control step when it uses the camera)."""
        return self.env.camera_frames

    def begin_step(self, action: np.ndarray) -> None:
        """``step`` in pieces, for slow motion: ``begin_step``, ``advance`` until ``substeps``, ``end_step``."""
        self.env.begin_step(action)

    def advance(self, substeps: int) -> None:
        self.env.scene.step(substeps)

    def end_step(self) -> StepResult:
        self._obs, _, terminated, truncated, self._info = self.env.end_step()
        return StepResult(self._obs, terminated, truncated, self._info)

    def set_driver(self, ai: bool) -> None:
        """Settings for who drives: the AI sees the cube as configured (``autopilot.obs_source``);
        a person's session skips the camera."""
        self.env.set_obs_source(self._pilot_obs_source if ai else "ground_truth")

    def perception(self) -> dict[str, Any] | None:
        """Where the AI believes the cube is (its centre, ``estimate``) and how it knows (``cube``):
        ``seen`` by the camera, ``in_hand`` (held: it moves with the gripper), or ``hidden`` (the arm
        blocks the view: the last estimate holds). ``None`` unless the cube's position comes from the camera."""
        env = self.env
        if env.obs_source != "perception":
            return None
        est = env.estimator
        cube = "in_hand" if est.attached else ("seen" if est.frames_since_detection == 0 else "hidden")
        return {"estimate": _mm(env.object_estimate), "cube": cube}

    def camera_view(self) -> tuple[int, np.ndarray, dict[str, Any]] | None:
        """The AI's newest camera frame, as its detector saw it: ``(frame number, rgb, overlay)``.

        The overlay is in the frame's pixels: ``box``, the corners of the detected cube's
        minimum-area rectangle (None if nothing was detected), and ``estimate_px``, the
        estimated top face's centre, with ``perception()``'s fields. ``None`` unless the
        cube's position comes from the camera.
        """
        import cv2

        from .perception import world_to_pixel   # lazy: keeps PyBullet out of the web server's process

        env, frame = self.env, self.env.last_frame
        seen = self.perception()
        if seen is None or frame is None:
            return None
        K, T = env.camera.intrinsics, env.camera.T_world_cam
        box = None
        det = env.last_detection
        if det is not None:
            contours, _ = cv2.findContours(det.mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                corners = cv2.boxPoints(cv2.minAreaRect(max(contours, key=cv2.contourArea)))
                box = [[round(float(u), 1), round(float(v), 1)] for u, v in corners]
        px = world_to_pixel(env.object_estimate + np.array([0.0, 0.0, env.cfg.object.size / 2]), K, T)
        overlay = {"size": [K.width, K.height], "box": box,
                   "estimate_px": None if px is None else [round(px[0], 1), round(px[1], 1)], **seen}
        return env.camera_frames, frame.rgb, overlay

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

        # People watch the operator view: a person's session never needs the camera (see set_driver).
        super().__init__(PickPlaceEnv(cfg, obs_source="ground_truth", zones=True), cfg)
        self._max_release = cfg.place.max_release_height
        self._objects = tuple(cfg.scene.objects)

    def locate(self, name: str, source: str = "camera"):
        """Where the named object is, for the planner's grounding (``planning/ground.py``): the camera's
        estimate and whether the newest frame sees the cube, or the simulator's own position (``source="truth"``,
        or whenever the cube's position doesn't come from the camera). ``None`` for a name not in the scene."""
        from .planning.ground import Located

        if name not in self._objects:
            return None
        seen = self.perception() if source == "camera" else None
        if seen is None:
            return Located(self.env.scene.object_state().position.copy(), True, "truth")
        return Located(np.array(seen["estimate"], float), seen["cube"] in ("seen", "in_hand"), "camera")
    def make_pilot(self, cfg: AutopilotConfig) -> LearnedPickPlace:
        """The fully learned controller of ``evaluate.py --controller learned``; with ``rl.place_recovery``, with
        both supervisors (``place_recovery.SupervisedPilot``), as ``--pick-recovery --place-recovery`` runs it."""
        self._pilot_obs_source = cfg.obs_source
        pick, place = MlpActor.load(project_path(cfg.pick_policy)), MlpActor.load(project_path(cfg.place_policy))
        rl = self.env.cfg
        if rl.rl.place_recovery:
            from .place_recovery import SupervisedPilot

            return SupervisedPilot(self.env, pick, place, rl.rl.max_episode_steps, rl.place.rl.max_episode_steps)
        return LearnedPickPlace(pick, place, pick_steps=rl.rl.max_episode_steps)

    def set_driver(self, ai: bool) -> None:
        super().set_driver(ai)
        # The AI keeps its evaluated rule: a release between 2 and 5 cm up fails the success rule
        # without ending the episode. A person's release above 2 cm ends it, so the page can say why.
        self.env.set_drop_height(self.env.cfg.place.rl.skill.drop_height if ai else None)

    def status(self) -> dict[str, Any]:
        return {"lifted": bool(self._info.get("lifted", False)),
                "dist_to_goal": round(float(self._info.get("distance_to_goal", 0.0)), 4),
                "limit_hit": self.env.at_workspace_limit,
                "outcome": self._info.get("outcome"),
                "goal": None if self.env.target_zone is not None else _mm(self._info.get("goal")),
                "zone": self._info.get("zone"),
                **self._positions(self._max_release, lifted=bool(self._info.get("lifted", False)))}


class PickLiftSim(_EnvSim):
    """``PickLiftEnv`` behind ``ControllableSim``: pick the cube up and lift it 5 cm."""

    def __init__(self, cfg: Config):
        from .env import PickLiftEnv

        super().__init__(PickLiftEnv(cfg, obs_source="ground_truth"), cfg)
        self._success_lift = cfg.task.success_lift

    def make_pilot(self, cfg: AutopilotConfig) -> LearnedPickPlace:
        """The pick-and-lift policy alone; the env's time limit ends its episodes."""
        self._pilot_obs_source = cfg.obs_source
        return LearnedPickPlace(MlpActor.load(project_path(cfg.pick_policy)))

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
        "zones": [z.describe() for z in zones_from_config(cfg).values()] if task == "place" else [],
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


@dataclass
class _PlanRun:
    """A plan being executed: its state machine, the object it looks for, and whether the env's last step ended the episode."""

    executor: PlanExecutor
    obj: str
    ended: bool = False


class TeleopSession:
    """One person driving one simulator, one control tick at a time; or the AI, for them to watch.

    The env's time limit does not apply to humans: only success or a terminal
    failure ends an episode, and a new one starts ``auto_reset_s`` later (or on
    a ``reset`` event).

    With ``autopilot`` the trained policies can drive instead ("Watch the AI",
    ``sim.make_pilot``): from the start (``autopilot.on_start``) or after an
    ``autopilot`` event, each AI episode starting fresh, under the evaluation's
    rules and time limit. Each of its control steps is spread over
    ``autopilot.ticks_per_step`` ticks: slow motion, with exactly the same physics.
    Moving or gripping hands the wheel back at once, mid-episode, with the gripper
    as the AI left it (that press only takes over); ``reset``, ``pause`` and
    ``speed`` don't take over. After an AI episode the next one follows by itself,
    and after ``autopilot.resume_after_s`` without anyone pressing anything (the
    page's heartbeats don't count) the AI drives again: whoever opens the page
    next sees it at work.

    With ``config`` (and the AI's policies) the session can also run a *plan*
    (``start_plan``, from an instruction such as "place the block in the green zone"):
    a fresh episode whose goal is the named zone, driven by ``planning.executor`` with the
    same two learned skills, one control step per tick. The AI's rules and slow motion
    apply, but the env's time limit does not: the executor has its own per-step limits.
    A key press or touch cancels the plan and hands the controls over, as it does for the
    AI. Progress leaves as messages (``take_plan_events``): ``step``, ``plan_done``, ``plan_error``.
    """

    def __init__(self, sim: ControllableSim, inp: InputSource, cfg: TeleopConfig, period_s: float,
                 seed: int | None = None, autopilot: AutopilotConfig | None = None, config: Config | None = None):
        if period_s <= 0:
            raise ValueError("period_s must be positive")
        self.sim, self.inp, self.cfg, self.period_s = sim, inp, cfg, period_s
        self.config = config
        self.plan: _PlanRun | None = None
        self._plan_out: list[dict[str, Any]] = []
        self.state = TeleopState(speed=cfg.default_speed)
        self._rng = np.random.default_rng(seed)
        self._auto_reset_ticks = int(round(cfg.auto_reset_s / period_s))
        self.pilot: LearnedPickPlace | None = sim.make_pilot(autopilot) if autopilot is not None else None
        self.time_scale = autopilot.time_scale if autopilot is not None else 1.0
        self._ticks_per_step = autopilot.ticks_per_step if autopilot is not None else 1
        self.ai = bool(self.pilot is not None and autopilot.on_start)
        self.ai_stats = {"episodes": 0, "successes": 0}
        resume = autopilot.resume_after_s if autopilot is not None else 0
        self._resume_ticks = int(round(resume / period_s)) if resume > 0 else None
        self._idle_ticks = 0                     # ticks without a held control or an event, while people drive
        self._chunks: list[int] = []             # physics steps still to run of the AI's current control step
        if self.pilot is not None:
            sim.set_driver(self.ai)
        self.episode = 0
        self.reset()

    def reset(self, target_zone: str | None = None) -> None:
        self._chunks = []
        if self.plan is not None:
            self._cancel_plan("The scene was reset, so I stopped the plan.")
            self.ai = False
            self.sim.set_driver(False)
        seed = int(self._rng.integers(2**31 - 1))
        if target_zone is None:
            self.sim.reset(seed=seed)
        else:
            self.sim.reset(seed=seed, target_zone=target_zone)
        if self.pilot is not None:
            self.pilot.reset()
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
        if cmd.held or cmd.events:
            self._idle_ticks = 0
        elif not self.ai and self.pilot is not None and self._resume_ticks is not None:
            self._idle_ticks += 1
            if self._idle_ticks >= self._resume_ticks:   # nobody at the controls: the AI shows how it's done
                self._start_ai()
                return TickResult(False, self._telemetry())
        if self.ai and (cmd.held or any(ev.name in TAKEOVER_EVENTS for ev in cmd.events)):
            res = self._hand_back()
            rest = Command(events=tuple(ev for ev in cmd.events if ev.name not in TAKEOVER_EVENTS))
            return TickResult(False, self._telemetry()) if self._apply(rest) else res
        if self._apply(cmd):                      # a reset event starts a new episode at once
            return TickResult(False, self._telemetry())
        if self.ended:
            self._ended_ticks += 1
            if self._ended_ticks >= self._auto_reset_ticks:
                self.reset()
            return TickResult(False, self._telemetry())
        if self.state.paused:
            return TickResult(False, self._telemetry())
        if self.plan is not None:
            return self._plan_tick()
        if self.ai:
            return self._ai_tick()
        res = self.sim.step(to_action(cmd.held, self.state, self.cfg.speeds, self.sim.view_yaw))
        self.steps += 1
        episode_end = None
        if res.terminated:                        # time-limit truncation is ignored on purpose
            episode_end = self._end(_outcome_of(res.info))
        return TickResult(True, self._telemetry(), episode_end)

    # ------------------------------------------------------------------ the AI
    def _ai_tick(self) -> TickResult:
        if not self._chunks:                      # a new control step: the policy acts on the newest observation
            info = self.sim.info
            if self.pilot.gave_up(info):
                return TickResult(False, self._telemetry(), self._end("pick_failed"))
            action = self.pilot.act(self.sim.obs, info)
            self.state.gripper_closed = bool(action[3] > 0)     # so a person taking over keeps the AI's grip
            self.sim.begin_step(action)
            self._chunks = [self.sim.substeps // self._ticks_per_step] * self._ticks_per_step
        self.sim.advance(self._chunks.pop())
        episode_end = None if self._chunks else self._ai_step_done(self.sim.end_step())
        return TickResult(True, self._telemetry(), episode_end)

    def _ai_step_done(self, res: StepResult) -> dict[str, Any] | None:
        self.steps += 1
        if hasattr(self.pilot, "observe"):        # a supervised pilot follows each step (place_recovery)
            self.pilot.observe(res.obs, res.info)
            over = self.pilot.ends_episode(res.terminated, res.truncated, res.info)
        else:
            over = res.terminated or res.truncated
        if over:                                  # as in the evaluation, time limit included
            if getattr(self.pilot, "finished", False) and self.pilot.gave_up(res.info):
                return self._end("pick_failed")
            notes = self.pilot.episode.notes() if getattr(self.pilot, "episode", None) else []
            for note in notes:                    # the supervisors stepped in: say so, never silently
                logger.info("AI episode %d: %s", self.episode, note)
            return self._end(_outcome_of(res.info, res.truncated))
        return None

    def _start_ai(self) -> None:
        """The AI takes the wheel, with a fresh episode: it starts every episode itself."""
        self.ai = True
        self._idle_ticks = 0
        self.sim.set_driver(True)
        self.reset()

    def _hand_back(self) -> TickResult:
        """A person takes the wheel: the AI's control step in flight completes first, so the env
        only ever switches drivers between control steps. The person drives from the next tick."""
        episode_end = None
        if self._chunks:
            self.sim.advance(sum(self._chunks))
            self._chunks = []
            if self.plan is None:
                episode_end = self._ai_step_done(self.sim.end_step())
            else:
                self.sim.end_step()               # a plan has no time limit of the env's: its executor owns them
                self.steps += 1
        if self.plan is not None:
            self._cancel_plan("You took the controls, so I stopped the plan.")
        self.ai = False
        self.sim.set_driver(False)
        return TickResult(True, self._telemetry(), episode_end)

    # ------------------------------------------------------------------ plans
    def start_plan(self, steps: list[Any], zone: str) -> str | None:
        """Run a validated plan whose PLACE names ``zone``. A fresh episode starts at once (the cube
        somewhere new, the arm free) and the AI's skills drive it. Returns a message for the person if
        plans can't run here (no skills loaded, no zones), else None; progress arrives as events."""
        if self.pilot is None or self.config is None or not hasattr(self.sim, "locate"):
            return "Instructions aren't available: the robot's skills are not loaded."
        if self.pilot.place is None:
            return "Instructions aren't available: the robot has no place skill."
        cfg = self.config
        if self.plan is not None:                       # a new instruction replaces the one still running
            self._cancel_plan("A new instruction replaced this plan.")
        self.ai = True
        self.sim.set_driver(True)                       # the AI's view of the cube: the camera
        self.reset(target_zone=zone)
        self._idle_ticks = 0
        self.plan = _PlanRun(
            PlanExecutor(steps, self.pilot.pick, self.pilot.place, cfg.planning.executor, self.period_s,
                         cfg.task.success_lift, cfg.object.size),
            next(s.object for s in steps if s.action == "FIND"))
        self._flush_plan_events()
        return None

    def take_plan_events(self) -> list[dict[str, Any]]:
        """Messages for the browser since the last call: ``step``, ``plan_done``, ``plan_error``."""
        out, self._plan_out = self._plan_out, []
        return out

    def _flush_plan_events(self) -> None:
        for ev in self.plan.executor.drain():
            self._plan_out.append({"type": "step", "index": ev.index, "status": ev.status, "detail": ev.detail})

    def _sight(self) -> Sight:
        """Does the camera (or, with ``planning.grounding: truth``, the simulator) put the object somewhere reachable?"""
        from .planning.ground import GroundingError, ground_object

        try:
            ground_object(self.plan.obj, self.sim, self.config, self.config.planning.grounding)
        except GroundingError as exc:
            return Sight(False, exc.message, fatal=exc.code in ("unreachable", "unknown_object"))
        return Sight(True)

    def _plan_tick(self) -> TickResult:
        run = self.plan
        ex = run.executor
        if not self._chunks:                      # a new control step: the executor acts on the newest observation
            action = ex.act(self.sim.obs, self.sim.info, self._sight() if ex.wants_sight else Sight(True), run.ended)
            self._flush_plan_events()
            if ex.finished:
                return self._finish_plan()
            self.pilot.phase = ex.phase           # the page's "AI" readout: picking or placing
            self.state.gripper_closed = bool(action[3] > 0)
            self.sim.begin_step(action)
            self._chunks = [self.sim.substeps // self._ticks_per_step] * self._ticks_per_step
        self.sim.advance(self._chunks.pop())
        if not self._chunks:
            run.ended = self.sim.end_step().terminated      # the env's time limit is ignored on purpose
            self.steps += 1
        return TickResult(True, self._telemetry())

    def _finish_plan(self) -> TickResult:
        ex = self.plan.executor
        seconds = round(ex.elapsed_steps * self.period_s, 2)
        if ex.status == "done":
            self._plan_out.append({"type": "plan_done", "success": True, "seconds": seconds})
            outcome = "success"
        else:
            self._plan_out.append({"type": "plan_error", "message": ex.failure.message, "step": ex.failure.index,
                                   "stage": ex.failure.stage})
            outcome = "plan_failed"
        end = self._end(outcome, driver="plan", stage=ex.failure.stage if ex.failure else None)
        self.plan, self.ai = None, False
        self.sim.set_driver(False)
        return TickResult(True, self._telemetry(), end)

    def _cancel_plan(self, message: str) -> None:
        self.plan.executor.cancel()
        self._plan_out.append({"type": "plan_error", "message": message, "step": self.plan.executor.index})
        self.plan = None

    def _end(self, outcome: str, driver: str | None = None, stage: str | None = None) -> dict[str, Any]:
        self._ended_ticks = 0
        self._outcome = outcome
        driver = driver or ("ai" if self.ai else "human")
        end = {"outcome": outcome.upper(), "seconds": round(self.steps * self.period_s, 2),
               "episode": self.episode, "driver": driver}
        if driver != "human" and outcome != "success":     # which stage failed (pickplace.failures)
            end["stage"] = stage or _stage_of(outcome, self.sim.info)
        if driver == "ai":
            self.ai_stats["episodes"] += 1
            self.ai_stats["successes"] += int(outcome == "success")
            end["ai"] = dict(self.ai_stats)      # the page shows the tally with the result
        return end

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
            elif ev.name == "autopilot":
                if self.pilot is not None and not self.ai:
                    self._start_ai()
                    return True
            elif ev.name not in EVENTS:
                raise ValueError(f"unknown event {ev.name!r}")
        return False

    def _telemetry(self) -> dict[str, Any]:
        st = self.sim.status()                      # task-specific fields (positions, height, ...) pass through
        ai = None
        if self.pilot is not None:
            seen = (self.sim.perception() if self.ai else None) or {"estimate": None, "cube": None}
            ai = {"phase": self.pilot.phase, "time_scale": self.time_scale, **self.ai_stats, **seen}
        return {**st, "gripper": "closed" if self.state.gripper_closed else "open",
                "speed": self.state.speed + 1, "paused": self.state.paused,
                "step": self.steps, "episode": self.episode, "ended": self.ended,
                "lifted": st.get("lifted", False), "dist_to_goal": st.get("dist_to_goal"),
                # A warning for a person pushing at the workspace's edge. An ended episode has nothing to push: a
                # finished place (planned, or the AI's) rests on the floor bound while the result is on screen.
                "limit_hit": bool(st.get("limit_hit", False)) and not self.ended, "outcome": self._outcome,
                "driver": "ai" if self.ai else "human", "ai": ai,
                "plan_step": None if self.plan is None else self.plan.executor.index}


def _stage_of(outcome: str, info: dict[str, Any]) -> str:
    """The failed stage of an AI episode. A time limit or an ended episode without an outcome name failed in
    the grasp if the cube was never lifted, else in the place."""
    from .failures import stage_of_outcome

    try:
        stage = stage_of_outcome(outcome)
    except KeyError:
        stage = None
    return stage or ("place" if info.get("lifted") else "grasp")


def _outcome_of(info: dict[str, Any], truncated: bool = False) -> str:
    if info.get("outcome"):
        return str(info["outcome"])
    if info.get("is_success"):
        return "success"
    return "timeout" if truncated else "ended"


__all__ = [
    "CONTROLS", "EVENTS", "TAKEOVER_EVENTS", "Command", "ControllableSim", "Event", "InputSource", "OperatorView", "PickLiftSim",
    "PickPlaceSim", "egl_available", "enable_egl", "resolve_renderer", "scene_description",
    "ScriptedInput", "StepResult", "TeleopSession", "TeleopState", "TickResult", "VISUAL_LINKS", "make_sim",
    "to_action",
]
