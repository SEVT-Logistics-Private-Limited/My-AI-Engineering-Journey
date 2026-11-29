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

import math
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from .config import Config, TeleopConfig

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


@dataclass(frozen=True)
class OperatorView:
    """The remote operator's camera (``teleop.view_*`` in the config).

    Separate from the presentation camera used for videos: it sits behind the
    robot's shoulder so the controls can follow it intuitively.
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
        proj = p.computeProjectionMatrixFOV(self.fov_deg, width / height, 0.05, 5.0)
        _, _, rgba, _, _ = p.getCameraImage(width, height, view, proj, renderer=p.ER_TINY_RENDERER,
                                            physicsClientId=client)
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

    def reset(self, seed: int | None = None) -> dict[str, Any]: ...
    def step(self, action: np.ndarray) -> StepResult: ...
    def render_frame(self, width: int, height: int) -> np.ndarray: ...
    def status(self) -> dict[str, Any]: ...      # task-specific HUD fields
    def close(self) -> None: ...


class PickPlaceSim:
    """``PickPlaceEnv`` behind ``ControllableSim``: pick the cube up, set it down on the goal."""

    def __init__(self, cfg: Config):
        from .env_place import PickPlaceEnv  # lazy: keeps this module light for tests of the core

        self.env = PickPlaceEnv(cfg)
        self.view = OperatorView.from_config(cfg.teleop)
        self.view_yaw = self.view.yaw
        self._info: dict[str, Any] = {}

    def reset(self, seed: int | None = None) -> dict[str, Any]:
        _, self._info = self.env.reset(seed=seed)
        return self._info

    def step(self, action: np.ndarray) -> StepResult:
        obs, _, terminated, truncated, self._info = self.env.step(action)
        return StepResult(obs, terminated, truncated, self._info)

    def render_frame(self, width: int, height: int) -> np.ndarray:
        return self.view.render(self.env.scene.client, width, height)

    def status(self) -> dict[str, Any]:
        return {"lifted": bool(self._info.get("lifted", False)),
                "dist_to_goal": round(float(self._info.get("distance_to_goal", 0.0)), 4),
                "limit_hit": self.env.at_workspace_limit,
                "outcome": self._info.get("outcome")}

    def close(self) -> None:
        self.env.close()


class PickLiftSim:
    """``PickLiftEnv`` behind ``ControllableSim``: pick the cube up and lift it 5 cm."""

    def __init__(self, cfg: Config):
        from .env import PickLiftEnv

        self.env = PickLiftEnv(cfg)
        self.view = OperatorView.from_config(cfg.teleop)
        self.view_yaw = self.view.yaw
        self._success_lift = cfg.task.success_lift
        self._info: dict[str, Any] = {}

    def reset(self, seed: int | None = None) -> dict[str, Any]:
        _, self._info = self.env.reset(seed=seed)
        return self._info

    def step(self, action: np.ndarray) -> StepResult:
        obs, _, terminated, truncated, self._info = self.env.step(action)
        return StepResult(obs, terminated, truncated, self._info)

    def render_frame(self, width: int, height: int) -> np.ndarray:
        return self.view.render(self.env.scene.client, width, height)

    def status(self) -> dict[str, Any]:
        return {"lifted": bool(self._info.get("grasped") and self._info.get("lift", 0.0) >= self._success_lift),
                "dist_to_goal": None,
                "limit_hit": self.env.at_workspace_limit,
                "outcome": "success" if self._info.get("is_success") else None}

    def close(self) -> None:
        self.env.close()


SIMS: dict[str, Callable[[Config], ControllableSim]] = {"place": PickPlaceSim, "lift": PickLiftSim}


def make_sim(task: str, cfg: Config) -> ControllableSim:
    if task not in SIMS:
        raise ValueError(f"unknown task {task!r}; use one of {sorted(SIMS)}")
    return SIMS[task](cfg)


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
        st = self.sim.status()
        return {"gripper": "closed" if self.state.gripper_closed else "open",
                "speed": self.state.speed + 1, "paused": self.state.paused,
                "step": self.steps, "episode": self.episode, "ended": self.ended,
                "lifted": st.get("lifted", False), "dist_to_goal": st.get("dist_to_goal"),
                "limit_hit": st.get("limit_hit", False), "outcome": self._outcome}


__all__ = [
    "CONTROLS", "EVENTS", "Command", "ControllableSim", "Event", "InputSource", "OperatorView", "PickLiftSim",
    "PickPlaceSim",
    "ScriptedInput", "StepResult", "TeleopSession", "TeleopState", "TickResult", "make_sim", "to_action",
]
