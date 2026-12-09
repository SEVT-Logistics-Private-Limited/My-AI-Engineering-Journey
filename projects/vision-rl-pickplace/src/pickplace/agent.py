"""The trained policies, without PyTorch: what drives the live demo's "Watch the AI".

``MlpActor`` evaluates one SAC actor exported by ``scripts/export_policy.py``: Linear/ReLU
hidden layers, then tanh of the Gaussian mean, rescaled to the action bounds. That is the
action ``SAC.predict(obs, deterministic=True)`` returns, to float precision
(tests/test_agent.py compares them). A forward pass takes about 15 microseconds.

``LearnedPickPlace`` chains the two learned skills exactly as
``scripts/evaluate.py --controller learned`` does: the pick-and-lift policy acts on its
10-value observation until the cube is lifted, then the place-skill policy acts on all 17.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

FORMAT = 1          # of the .npz files scripts/export_policy.py writes


class MlpActor:
    """The deterministic action of an exported SAC actor."""

    def __init__(self, layers: list[tuple[np.ndarray, np.ndarray]], mu: tuple[np.ndarray, np.ndarray],
                 low: np.ndarray, high: np.ndarray, name: str = ""):
        dims = [w.shape for w, _ in layers] + [mu[0].shape]
        if any(b.shape != (w.shape[0],) for w, b in [*layers, mu]) \
                or any(nxt[1] != cur[0] for cur, nxt in zip(dims, dims[1:])):
            raise ValueError(f"inconsistent layer shapes: {dims}")
        if low.shape != (mu[0].shape[0],) or high.shape != low.shape or not np.all(low < high):
            raise ValueError("action bounds must match the action size, with low < high")
        # float64: the result doesn't depend on how a BLAS build sums in float32.
        self.layers = [(w.astype(np.float64), b.astype(np.float64)) for w, b in layers]
        self.mu = (mu[0].astype(np.float64), mu[1].astype(np.float64))
        self.low, self.high = low.astype(np.float64), high.astype(np.float64)
        self.obs_dim = int(dims[0][1])
        self.act_dim = int(mu[0].shape[0])
        self.name = name

    @classmethod
    def load(cls, path: str | Path) -> MlpActor:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"policy not found: {path} (export one with scripts/export_policy.py)")
        with np.load(path, allow_pickle=False) as z:
            if int(z["format"]) != FORMAT:
                raise ValueError(f"{path}: format {int(z['format'])}, expected {FORMAT}")
            n = int(z["hidden_layers"])
            layers = [(z[f"w{i}"], z[f"b{i}"]) for i in range(n)]
            return cls(layers, (z["mu_w"], z["mu_b"]), z["action_low"], z["action_high"], name=path.name)

    def __call__(self, obs: np.ndarray) -> np.ndarray:
        h = np.asarray(obs, dtype=np.float64)
        if h.shape != (self.obs_dim,):
            raise ValueError(f"{self.name or 'policy'}: observation must have shape ({self.obs_dim},), got {h.shape}")
        for w, b in self.layers:
            h = np.maximum(w @ h + b, 0.0)
        a = np.tanh(self.mu[0] @ h + self.mu[1])
        return (self.low + 0.5 * (a + 1.0) * (self.high - self.low)).astype(np.float32)


class LearnedPickPlace:
    """Learned pick, then learned place, handed over when the cube is lifted.

    ``place=None`` is the pick-and-lift task: the pick policy acts until the env ends the
    episode. With a place policy the pick gets ``pick_steps`` actions (``rl.max_episode_steps``
    in the evaluation); a cube still not lifted after them is the outcome the evaluation
    records as ``pick_failed`` (``gave_up``).
    """

    def __init__(self, pick: MlpActor, place: MlpActor | None = None, pick_steps: int | None = None):
        if place is not None and place.obs_dim < pick.obs_dim:
            raise ValueError("the place policy's observation must extend the pick policy's")
        if pick_steps is not None and pick_steps < 1:
            raise ValueError("pick_steps must be positive")
        self.pick, self.place, self.pick_steps = pick, place, pick_steps
        self.reset()

    def reset(self) -> None:
        self.phase = "pick"
        self.steps = 0

    def gave_up(self, info: dict) -> bool:
        """Whether the pick used up its actions without lifting the cube."""
        return (self.place is not None and self.phase == "pick" and self.pick_steps is not None
                and self.steps >= self.pick_steps and not info.get("lifted"))

    def observe(self, obs: np.ndarray, info: dict) -> None:
        """What the env returned for the last action (``place_recovery.SupervisedPilot`` needs it; the policies
        alone act on the next ``act``'s arguments)."""

    def ends_episode(self, terminated: bool, truncated: bool, info: dict) -> bool:
        """Whether the episode is over after a step: the env's own end, including its time limit."""
        return terminated or truncated

    def act(self, obs: np.ndarray, info: dict) -> np.ndarray:
        """The next action, from the env's observation and info (``info["lifted"]`` hands over)."""
        if self.gave_up(info):
            raise RuntimeError("the pick gave up: start a new episode")
        if self.phase == "pick" and self.place is not None and info.get("lifted"):
            self.phase = "place"
        self.steps += 1
        if self.phase == "pick":
            return self.pick(np.asarray(obs)[: self.pick.obs_dim])
        return self.place(obs)


__all__ = ["FORMAT", "LearnedPickPlace", "MlpActor"]
