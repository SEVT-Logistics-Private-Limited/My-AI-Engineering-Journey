"""Export trained SAC actors to small numpy files, for the live demo's "Watch the AI".

The server image has no PyTorch (it would add hundreds of MB and slow the cold start).
The live demo evaluates each policy's actor with numpy instead (``pickplace.agent.MlpActor``),
from the weights this script copies out of a Stable-Baselines3 checkpoint. Only the
deterministic action is needed: tanh of the actor's mean, the action
``SAC.predict(obs, deterministic=True)`` returns. tests/test_agent.py checks the two agree.

    python scripts/export_policy.py                                 # both committed policies -> models/*.npz
    python scripts/export_policy.py models/x.zip --out models/x.npz
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import numpy as np

from pickplace.agent import FORMAT

PROJECT = Path(__file__).resolve().parents[1]
DEFAULT = ("models/sac_picklift.zip", "models/sac_place_skill.zip")


def actor_arrays(model_path: Path) -> dict[str, np.ndarray]:
    """The actor's weights and action bounds, as the arrays ``MlpActor.load`` reads."""
    import torch.nn as nn
    from stable_baselines3 import SAC
    from stable_baselines3.common.torch_layers import FlattenExtractor

    model = SAC.load(model_path, device="cpu")
    actor = model.policy.actor
    # Only what MlpActor evaluates: the raw observation, Linear/ReLU hidden layers, a Gaussian mean.
    layers = list(actor.latent_pi)
    if actor.use_sde or not isinstance(actor.features_extractor, FlattenExtractor) or len(layers) % 2 \
            or not all(isinstance(m, nn.Linear) for m in layers[0::2]) \
            or not all(isinstance(m, nn.ReLU) for m in layers[1::2]):
        raise SystemExit(f"{model_path}: not a plain MLP actor (flat observation, Linear/ReLU layers, no gSDE)")
    linear = layers[0::2]
    out: dict[str, np.ndarray] = {
        "format": np.array(FORMAT),
        "hidden_layers": np.array(len(linear)),
        "action_low": model.action_space.low.astype(np.float32),
        "action_high": model.action_space.high.astype(np.float32),
        "source": np.array(model_path.name),
        "source_sha256": np.array(hashlib.sha256(model_path.read_bytes()).hexdigest()),
    }
    for i, lin in enumerate(linear):
        out[f"w{i}"] = lin.weight.detach().cpu().numpy().astype(np.float32)
        out[f"b{i}"] = lin.bias.detach().cpu().numpy().astype(np.float32)
    out["mu_w"] = actor.mu.weight.detach().cpu().numpy().astype(np.float32)
    out["mu_b"] = actor.mu.bias.detach().cpu().numpy().astype(np.float32)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", default=list(DEFAULT), help="Stable-Baselines3 SAC checkpoints (.zip)")
    parser.add_argument("--out", default=None, help="output .npz (one model only; default: next to the model)")
    args = parser.parse_args()
    if args.out and len(args.models) != 1:
        parser.error("--out needs exactly one model")
    for name in args.models:
        src = Path(name) if Path(name).is_absolute() else PROJECT / name
        if not src.is_file():
            raise SystemExit(f"model not found: {src}")
        dst = Path(args.out) if args.out else src.with_suffix(".npz")
        arrays = actor_arrays(src)
        np.savez_compressed(dst, **arrays)
        n = int(arrays["hidden_layers"])
        dims = [arrays["w0"].shape[1], *(arrays[f"w{i}"].shape[0] for i in range(n)), arrays["mu_w"].shape[0]]
        shown = dst.resolve().relative_to(PROJECT) if dst.resolve().is_relative_to(PROJECT) else dst
        print(f"{src.name} -> {shown} ({dst.stat().st_size / 1024:.0f} KB; layers {' -> '.join(map(str, dims))})")


if __name__ == "__main__":
    main()
