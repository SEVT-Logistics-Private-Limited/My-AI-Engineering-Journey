"""Gymnasium environment for learning pick-and-lift with the Panda.

Observation (10,), all in metres in the robot base frame:
    [ee_xyz(3), gripper_width(1), object_xyz(3), object_xyz - ee_xyz(3)]

Action (4,) in [-1, 1]:
    [dx, dy, dz, gripper]  - dx..dz scaled by ``rl.action_scale``;
                             gripper > 0 closes, <= 0 opens.

Cartesian deltas + IK keep the action space low-dimensional and the policy
independent of the arm's joint configuration; learning joint-space control
from scratch is far less sample-efficient.

Reward (dense, staged):
    - step_penalty                             always (see below)
    - distance_weight * ||ee - object||        always (reach)
    + grasp_bonus                              while both fingers touch the object
    + lift_weight * clip(lift, 0, task.success_lift) while grasped (lift)
    + success_bonus                            once, and the episode terminates

The step penalty is larger than the best possible shaped reward per step.
Without it the first training run reward-hacked: hovering with the cube held
just below the success height collected grasp/lift bonuses forever, worth
more (discounted) than the one-time success bonus.

``obs_source`` chooses where object_xyz comes from:
    ground_truth  simulator state (fast; used for training)
    perception    camera + detector + state estimator (slow; tests robustness to estimation error)
"""

from __future__ import annotations

from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from .camera import RGBDCamera, RGBDFrame, render_presentation
from .config import Config, load_config
from .kinematics import PandaController
from .perception import ColorObjectDetector, Detection, ObjectStateEstimator, projected_cube_area
from .sim import Scene
from .utils import wrap_to_quarter_turn

OBS_DIM = 10


class PickLiftEnv(gym.Env):
    metadata = {"render_modes": ["rgb_array"], "render_fps": 24}
    WRIST_TURN_RATE = float(np.deg2rad(10.0))   # rl.align_wrist: the most the hand turns per control step
    # rl.align_wrist, approach guard: below GUARD_HEIGHT (hand target above the floor) a turned, open hand stays
    # inside a tube of GUARD_RADIUS over the cube. The pick policy learned to sweep in sideways and come down at
    # a slant with the hand at yaw 0; turned, the leading fingertip reaches less far along that sweep and lands
    # on the cube's edge, tipping or pushing it. Outside the tube the hand may not go lower and is steered back
    # over the cube, so the guard cannot stall the approach.
    GUARD_HEIGHT = 0.06
    GUARD_RADIUS = 0.02
    ALIGN_MIN_YAW = float(np.deg2rad(5.0))      # a cube turned less than this is picked at yaw 0 (deadband)
    GUARD_MIN_YAW = ALIGN_MIN_YAW               # a hand turned less than this is treated as not turned
    # Subclasses for other tasks may model the gripper's coupled fingers (see Scene).
    _COUPLED_FINGERS = False

    def __init__(self, cfg: Config | None = None, obs_source: str | None = None,
                 render_mode: str | None = None, gui: bool = False, zones: bool = False):
        super().__init__()
        self.cfg = cfg or load_config()
        self.obs_source = obs_source or self.cfg.rl.obs_source
        if self.obs_source not in ("ground_truth", "perception"):
            raise ValueError(f"unknown obs_source {self.obs_source!r}")
        if render_mode not in (None, "rgb_array"):
            raise ValueError(f"unsupported render_mode {render_mode!r}")
        self.render_mode = render_mode

        self.scene = Scene(self.cfg, gui=gui, coupled_fingers=self._COUPLED_FINGERS, zones=zones)
        self.controller = PandaController(self.scene)
        self.camera = RGBDCamera(self.cfg.camera, self.scene.client)
        self.detector = ColorObjectDetector(self.cfg.perception)
        # A coupled (self-centring) gripper keeps a held cube on the hand's centre line.
        self.estimator = ObjectStateEstimator(
            self.cfg.object.size, self.cfg.perception.min_area_px, self.cfg.perception.min_area_ratio,
            centre_on_grasp=self._COUPLED_FINGERS, occlusion_check=self.cfg.perception.occlusion_check,
            expected_area=self._expected_blob_area,
        )

        ws = self.cfg.workspace
        self._ee_low = np.array(ws.ee_low)
        self._ee_high = np.array(ws.ee_high)
        self.action_space = spaces.Box(-1.0, 1.0, shape=(4,), dtype=np.float32)
        obs_low = np.concatenate([self._ee_low, [0.0], self._ee_low, self._ee_low - self._ee_high]) - 0.1
        obs_high = np.concatenate([self._ee_high, [0.1], self._ee_high, self._ee_high - self._ee_low]) + 0.1
        self.observation_space = spaces.Box(obs_low.astype(np.float32), obs_high.astype(np.float32), dtype=np.float32)

        self._target = np.zeros(3)
        self._wrist_yaw = 0.0                             # the hand's yaw (rl.align_wrist: the cube's, else 0)
        self._wrist_locked = False                        # set at the first grasp: the cube's yaw is not re-read after it
        self._object_z0 = 0.0
        self._steps = 0
        self._gripper_closed = False
        # Fallback if the object is never seen: centre of the spawn region, on the floor.
        self._object_prior = np.array([np.mean(ws.object_x), np.mean(ws.object_y), self.cfg.object.size / 2])
        self._object_estimate = self._object_prior.copy()
        self.last_frame: RGBDFrame | None = None          # the newest camera frame and detection (perception only)
        self.last_detection: Detection | None = None
        self.camera_frames = 0                            # frames captured so far: tells a new last_frame apart

    def set_obs_source(self, obs_source: str) -> None:
        """Switch where the observation's object position comes from.

        Switch to ``perception`` before a ``reset``: the reset primes the estimator
        with a clear view before the arm moves into the frame (the live demo resets
        when the AI takes over). Switching to ``ground_truth`` works at any time.
        """
        if obs_source not in ("ground_truth", "perception"):
            raise ValueError(f"unknown obs_source {obs_source!r}")
        self.obs_source = obs_source

    # ------------------------------------------------------------- gym API
    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        self._reset_object()
        self._reset_arm()
        return self._observe(), self._info()

    def _reset_object(self, yaw_range: list[float] | None = None) -> None:
        """Fresh world with the cube at a random spot (draws from ``np_random``)."""
        yaw_range = self.cfg.rl.object_yaw_range if yaw_range is None else yaw_range
        self.scene.reset()
        self.scene.randomize_object(self.np_random, yaw_range=yaw_range)
        self.scene.step(10)  # let the cube settle on the floor
        self._object_z0 = float(self.scene.object_state().position[2])

    def _reset_arm(self) -> None:
        """Gripper open, above a random point (draws from ``np_random``); primes perception."""
        # Start above a random point in the workspace so the policy must search.
        ws = self.cfg.workspace
        start = np.array([
            self.np_random.uniform(*ws.object_x),
            self.np_random.uniform(*ws.object_y),
            self.np_random.uniform(0.15, 0.25),
        ])
        # Perception needs a clear view before the arm moves into the frame.
        self.estimator.reset()
        self._object_estimate = self._object_prior.copy()
        self.last_frame = self.last_detection = None
        self._gripper_closed = False
        self._wrist_yaw, self._wrist_locked, self._steps = 0.0, False, 0
        if self.obs_source == "perception":
            self._update_estimate()
        self._align_wrist()
        self.controller.set_gripper(closed=False)
        self.controller.move_to(start, self._wrist_yaw, tolerance=0.01, max_steps=80)
        self._target = self.controller.ee_position()
        self._steps = 0

    def step(self, action: np.ndarray):
        self.begin_step(action)
        self.scene.step(self.cfg.sim.control_substeps)
        return self.end_step()

    def begin_step(self, action: np.ndarray) -> None:
        """First part of ``step``: validate the action and set the arm's and gripper's targets.

        ``step`` is ``begin_step``, then ``sim.control_substeps`` physics steps
        (``scene.step``), then ``end_step``. The live demo's slow motion spreads the
        physics steps over several display ticks; the result is exactly the same.
        """
        action = np.clip(np.asarray(action, dtype=np.float64), -1.0, 1.0)
        if action.shape != (4,):
            raise ValueError(f"action must have shape (4,), got {action.shape}")
        # Integrate on the commanded target, not the measured pose, so small
        # actions are not swallowed by tracking error.
        self._target = self._guarded(
            np.clip(self._target + action[:3] * self.cfg.rl.action_scale, self._ee_low, self._ee_high))
        self._gripper_closed = bool(action[3] > 0)
        self.controller.set_gripper(closed=self._gripper_closed)
        self.controller.command_pose(self._target, self._wrist_yaw)

    def end_step(self):
        """Last part of ``step``, once its physics steps have run: observe, reward, end the episode?"""
        self._steps += 1
        obs = self._observe()
        reward, success = self._reward()
        terminated = success
        truncated = self._steps >= self.cfg.rl.max_episode_steps
        return obs, reward, terminated, truncated, self._info(success)

    def render(self):
        if self.render_mode != "rgb_array":
            return None
        return self.render_frame()

    def close(self):
        self.scene.close()

    @property
    def object_estimate(self) -> np.ndarray:
        """Where perception puts the cube's centre (world frame): the policy's input under ``perception``."""
        return self._object_estimate.copy()

    @property
    def at_workspace_limit(self) -> bool:
        """Whether the commanded end-effector target sits on a workspace bound (read-only)."""
        return bool(np.any(np.isclose(self._target, self._ee_low, atol=1e-6)
                           | np.isclose(self._target, self._ee_high, atol=1e-6)))

    # ------------------------------------------------------------- helpers
    def render_frame(self, width: int = 480, height: int = 360) -> np.ndarray:
        return render_presentation(self.scene.client, width, height)

    def _expected_blob_area(self, det) -> float:
        """perception.occlusion_check expected_blob: the blob a whole cube makes where ``det`` saw it."""
        size = self.cfg.object.size
        return projected_cube_area(det.position - np.array([0.0, 0.0, size / 2]), size, det.yaw,
                                   self.camera.intrinsics, self.camera.T_world_cam)

    def _update_estimate(self) -> None:
        frame = self.camera.capture()
        det = self.detector.detect(frame.rgb, frame.depth, self.camera.intrinsics, self.camera.T_world_cam)
        self.last_frame, self.last_detection = frame, det      # what the camera saw, for the live demo's inset
        self.camera_frames += 1
        est = self.estimator.update(
            det, self.controller.ee_position(), self.controller.gripper_width(), self._gripper_closed,
        )
        if est is not None:
            self._object_estimate = est.copy()

    def _object_position(self) -> np.ndarray:
        if self.obs_source == "ground_truth":
            self._align_wrist()
            return self.scene.object_state().position
        self._update_estimate()
        self._align_wrist()
        return self._object_estimate

    @property
    def wrist_yaw(self) -> float:
        """The yaw the hand holds (radians, world frame): the cube's, with ``rl.align_wrist``, else 0."""
        return self._wrist_yaw

    def _align_wrist(self) -> None:
        """With ``rl.align_wrist``: turn the hand to the cube's yaw for the grasp, then back to 0 for the carry.

        The pick policy was trained with the cube and the hand both at yaw 0. Turning the hand by the cube's
        yaw recreates that geometry for a rotated cube (the policy acts on positions, which do not change).
        The yaw is read only while the hand is open, before it holds the cube: from a confident camera
        detection (``perception``), or the simulator (``ground_truth``). Once the held cube is lifted, the hand
        turns back to 0, the yaw the place skills were trained at: a turned open hand moving away after the
        release swept the cube off the goal while the camera's view was blocked (measured: 89% placed, vs 92%
        without alignment). The cube's own yaw does not matter once it is placed. The hand turns at most
        ``WRIST_TURN_RATE`` per control step, so a held cube is not flung.
        """
        if not self.cfg.rl.align_wrist:
            return
        holding = self.estimator.attached if self.obs_source == "perception" else self.scene.is_grasped()
        if holding:
            self._wrist_locked = True
            if self._held_cube_lifted():
                self._turn_wrist_towards(0.0)
            return
        if self._wrist_locked or self._gripper_closed:     # after the first grasp the yaw is no longer re-read
            return
        if self._steps > 0 and self._target[2] <= self.GUARD_HEIGHT:
            return      # hand low, over the cube: contact can spin it (seed 30099), so the approach's yaw holds
        if self.obs_source == "ground_truth":
            yaw = wrap_to_quarter_turn(self.scene.object_state().yaw)
        elif self.estimator.frames_since_detection == 0 and self.last_detection is not None:
            yaw = float(self.last_detection.yaw)
        else:
            return
        # Deadband: a cube within ALIGN_MIN_YAW of square is picked at yaw 0, exactly as without alignment. Even
        # a turn of 0.0002 deg changes the arm's IK solution enough to change a contact-rich pick (seed 30044).
        self._turn_wrist_towards(yaw if abs(yaw) >= self.ALIGN_MIN_YAW else 0.0)

    def release_wrist_alignment(self) -> None:
        """The cube was let go to be picked again (``pick_recovery``): read its yaw afresh on the next approach.
        Set down, it usually rests at a new yaw; keeping the old one makes every re-grasp take it across its
        diagonal (seed 20235)."""
        self._wrist_locked = False

    def _turn_wrist_towards(self, yaw: float) -> None:
        step = float(np.clip(yaw - self._wrist_yaw, -self.WRIST_TURN_RATE, self.WRIST_TURN_RATE))
        self._wrist_yaw = self._wrist_yaw + step if self._steps > 0 else yaw     # before the first step: at once

    def _guarded(self, proposed: np.ndarray) -> np.ndarray:
        """With ``rl.align_wrist``: keep a turned, open hand out of the space beside the cube (approach guard)."""
        if not self.cfg.rl.align_wrist or abs(self._wrist_yaw) < self.GUARD_MIN_YAW or self._wrist_locked:
            return proposed
        obj = self.scene.object_state().position if self.obs_source == "ground_truth" else self._object_estimate
        if proposed[2] > self.GUARD_HEIGHT:
            return proposed
        guarded = proposed.copy()
        offset = proposed[:2] - obj[:2]
        distance = float(np.linalg.norm(offset))
        if distance > self.GUARD_RADIUS:                                   # stay in the tube: nearest point of it
            edge = obj[:2] + offset * (self.GUARD_RADIUS / distance)
            step = self.cfg.rl.action_scale
            guarded[:2] = self._target[:2] + np.clip(edge - self._target[:2], -step, step)
        if float(np.linalg.norm(self._target[:2] - obj[:2])) > self.GUARD_RADIUS + 1e-6:   # not over the cube yet:
            guarded[2] = max(proposed[2], min(self._target[2], self.GUARD_HEIGHT))   # no lower than now or the line
        return np.clip(guarded, self._ee_low, self._ee_high)

    def _held_cube_lifted(self) -> bool:
        z = (self.scene.object_state().position if self.obs_source == "ground_truth" else self._object_estimate)[2]
        return float(z) - self._object_z0 >= self.cfg.task.success_lift

    def _observe(self) -> np.ndarray:
        ee = self.controller.ee_position()
        obj = self._object_position()
        width = self.controller.gripper_width()
        return np.concatenate([ee, [width], obj, obj - ee]).astype(np.float32)

    def _reward(self) -> tuple[float, bool]:
        # Reward always uses true state: it is a training signal, not an input.
        w = self.cfg.rl.reward
        ee = self.controller.ee_position()
        obj = self.scene.object_state().position
        grasped = self.scene.is_grasped()
        lift = float(obj[2] - self._object_z0)

        reward = -w.step_penalty - w.distance_weight * float(np.linalg.norm(ee - obj))
        if grasped:
            reward += w.grasp_bonus + w.lift_weight * float(np.clip(lift, 0.0, self.cfg.task.success_lift))
        success = grasped and lift >= self.cfg.task.success_lift
        if success:
            reward += w.success_bonus
        return reward, success

    def _info(self, success: bool = False) -> dict[str, Any]:
        obj = self.scene.object_state().position
        return {
            "is_success": success,
            "lift": float(obj[2] - self._object_z0),
            "grasped": self.scene.is_grasped(),
            "object_position": obj.copy(),
            "estimate_error": (
                float(np.linalg.norm(self._object_estimate - obj)) if self.obs_source == "perception" else 0.0
            ),
        }


def register() -> None:
    """Register ``PickLift-v0`` with Gymnasium (idempotent)."""
    if "PickLift-v0" not in gym.registry:
        gym.register(id="PickLift-v0", entry_point="pickplace.env:PickLiftEnv")
