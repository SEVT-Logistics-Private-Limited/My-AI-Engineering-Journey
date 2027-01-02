"""What every plant is really like. Only the simulated field and the tests may know this, never the robot.

Everything about a plant comes from the seed of the field, its generation, its row and its number. So the same seed gives the same
field again, whatever number Farmora gives to the population (docs/design.md, D5).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .field import Field, Plant

LOCI = 12                               # genes per trait, each with 0, 1 or 2 good copies
TRAITS = ("vigour", "pods_per_plant", "yvmv_resistance")
SPOT = 0.7                              # how much the spot it grows on matters, in points
GENES, GROWTH, LOOKS = 0, 7, 11         # one stream of random numbers for each, so that one never changes another


@dataclass(frozen=True)
class Truth:
    genes: np.ndarray                   # (traits, LOCI)
    scores: dict[str, int]              # 1 to 9
    height: float                       # metres

    @property
    def pods(self) -> int:
        return self.scores["pods_per_plant"]


def draw(seed: int, generation: int, plant: Plant, stream: int) -> np.random.Generator:
    return np.random.default_rng([seed, generation, plant.row, plant.no, stream])


def genes(rng: np.random.Generator, parent: np.ndarray | None = None) -> np.ndarray:
    """F2: every gene is a random draw. Later: the plant is a selfed child of its parent."""
    if parent is None:
        return rng.binomial(2, 0.5, (len(TRAITS), LOCI))
    return rng.binomial(1, parent / 2) + rng.binomial(1, parent / 2)        # one copy from each of its own two sets


def true_scores(rng: np.random.Generator, g: np.ndarray) -> dict[str, int]:
    """1 to 9 for each trait: mostly the genes, partly the spot it grows on."""
    value = 1 + 8 * g.sum(1) / (2 * LOCI) + rng.normal(0, SPOT, len(TRAITS))
    return dict(zip(TRAITS, np.clip(np.rint(value), 1, 9).astype(int).tolist(), strict=True))


def grow(field: Field, seed: int) -> dict[str, Truth]:
    """The truth about every plant, by its code."""
    s, out = field.settings["plant"], {}
    for p in field.plants:
        g = genes(draw(seed, field.generation, p, GENES))
        scores = true_scores(draw(seed, field.generation, p, GROWTH), g)
        out[p.code] = Truth(g, scores, s["height_lowest"] + s["height_per_point"] * (scores["vigour"] - 1))
    return out
