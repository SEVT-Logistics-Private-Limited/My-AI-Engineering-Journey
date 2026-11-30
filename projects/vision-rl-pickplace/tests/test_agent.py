"""The live demo's AI: numpy copies of the trained SAC actors, and the learned pick -> place chain."""

import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from pickplace.agent import FORMAT, LearnedPickPlace, MlpActor

PROJECT = Path(__file__).resolve().parents[1]
MODELS = PROJECT / "models"
POLICIES = {"sac_picklift": 10, "sac_place_skill": 17}       # name -> observation size


def random_obs(n: int, dim: int, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-0.5, 0.8, size=(n, dim)).astype(np.float32)


@pytest.mark.parametrize("name,obs_dim", POLICIES.items())
def test_committed_policies_load_and_act_in_bounds(name, obs_dim):
    actor = MlpActor.load(MODELS / f"{name}.npz")
    assert (actor.obs_dim, actor.act_dim) == (obs_dim, 4)
    actions = np.stack([actor(o) for o in random_obs(200, obs_dim)])
    assert actions.dtype == np.float32 and np.all(np.abs(actions) <= 1.0)
    assert np.array_equal(actor(random_obs(1, obs_dim)[0]), actor(random_obs(1, obs_dim)[0]))   # deterministic
    with pytest.raises(ValueError, match="shape"):
        actor(np.zeros(obs_dim + 1))


@pytest.mark.parametrize("name,obs_dim", POLICIES.items())
def test_matches_stable_baselines3(name, obs_dim):
    sb3 = pytest.importorskip("stable_baselines3")
    model = sb3.SAC.load(MODELS / f"{name}.zip", device="cpu")
    actor = MlpActor.load(MODELS / f"{name}.npz")
    obs = random_obs(1000, obs_dim, seed=1)
    expected, _ = model.predict(obs, deterministic=True)
    assert np.abs(np.stack([actor(o) for o in obs]) - expected).max() < 1e-4


def test_export_reproduces_the_committed_files_from_the_checkpoints(tmp_path):
    pytest.importorskip("stable_baselines3")
    for name in POLICIES:
        out = tmp_path / f"{name}.npz"
        subprocess.run([sys.executable, str(PROJECT / "scripts" / "export_policy.py"), f"models/{name}.zip",
                        "--out", str(out)], check=True, capture_output=True, timeout=300)
        with np.load(out) as fresh, np.load(MODELS / f"{name}.npz") as committed:
            assert sorted(fresh.files) == sorted(committed.files)
            for key in fresh.files:
                assert np.array_equal(fresh[key], committed[key]), key


@pytest.mark.parametrize("name", POLICIES)
def test_policy_files_come_from_the_committed_checkpoints(name):
    with np.load(MODELS / f"{name}.npz") as z:
        assert int(z["format"]) == FORMAT
        assert str(z["source_sha256"]) == hashlib.sha256((MODELS / f"{name}.zip").read_bytes()).hexdigest()


def test_bad_policy_files_are_refused(tmp_path):
    with pytest.raises(FileNotFoundError):
        MlpActor.load(tmp_path / "missing.npz")
    with np.load(MODELS / "sac_picklift.npz") as z:
        arrays = {k: z[k] for k in z.files}
    np.savez(tmp_path / "future.npz", **{**arrays, "format": np.array(FORMAT + 1)})
    with pytest.raises(ValueError, match="format"):
        MlpActor.load(tmp_path / "future.npz")
    np.savez(tmp_path / "broken.npz", **{**arrays, "w1": arrays["w1"][:, :100]})
    with pytest.raises(ValueError, match="shapes"):
        MlpActor.load(tmp_path / "broken.npz")


class Recorder:
    """A stand-in actor that remembers what it saw."""

    def __init__(self, obs_dim: int, action: float):
        self.obs_dim, self.action, self.seen = obs_dim, action, []

    def __call__(self, obs):
        self.seen.append(np.asarray(obs))
        return np.full(4, self.action, np.float32)


def test_chain_hands_over_once_the_cube_is_lifted():
    pick, place = Recorder(10, -0.5), Recorder(17, 0.5)
    agent = LearnedPickPlace(pick, place, pick_steps=100)
    obs = np.arange(17, dtype=np.float32)
    assert agent.act(obs, {"lifted": False})[0] == -0.5 and agent.phase == "pick"
    assert pick.seen[-1].shape == (10,)                       # exactly its training observation
    assert agent.act(obs, {"lifted": True})[0] == 0.5 and agent.phase == "place"
    assert place.seen[-1].shape == (17,)
    assert agent.act(obs, {"lifted": False})[0] == 0.5        # no hand-back, as in the evaluation
    agent.reset()
    assert (agent.phase, agent.steps) == ("pick", 0)


def test_chain_gives_up_like_the_evaluation():
    agent = LearnedPickPlace(Recorder(10, 0.0), Recorder(17, 0.0), pick_steps=3)
    for _ in range(3):
        agent.act(np.zeros(17), {"lifted": False})
    assert not agent.gave_up({"lifted": True})                # lifted on the last pick action: goes on to place
    assert agent.gave_up({"lifted": False})
    with pytest.raises(RuntimeError):
        agent.act(np.zeros(17), {"lifted": False})
    lift_only = LearnedPickPlace(Recorder(10, 0.0))           # pick-and-lift: the env's time limit ends it
    for _ in range(5):
        lift_only.act(np.zeros(10), {"lifted": True})
    assert lift_only.phase == "pick" and not lift_only.gave_up({"lifted": False})


def test_learned_chain_places_the_cube(cfg):
    from pickplace.env_place import PickPlaceEnv

    agent = LearnedPickPlace(MlpActor.load(MODELS / "sac_picklift.npz"), MlpActor.load(MODELS / "sac_place_skill.npz"),
                             pick_steps=cfg.rl.max_episode_steps)
    env = PickPlaceEnv(cfg, obs_source="ground_truth", drop_height=cfg.place.rl.skill.drop_height)
    try:
        for seed in (10000, 10001):                           # development seeds: the test set stays untouched
            obs, info = env.reset(seed=seed)
            agent.reset()
            done = False
            while not done and not agent.gave_up(info):
                obs, _, terminated, truncated, info = env.step(agent.act(obs, info))
                done = terminated or truncated
            assert info["outcome"] == "success" and agent.phase == "place", (seed, info["outcome"])
    finally:
        env.close()
