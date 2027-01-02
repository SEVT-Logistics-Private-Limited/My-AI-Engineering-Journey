"""The shapes of an okra plant: one leaf with five lobes and one ridged pod. Every plant uses the same few meshes."""

from __future__ import annotations

import math

import numpy as np

Mesh = tuple[np.ndarray, np.ndarray]                            # points (n, 3), triangles (m, 3)

# One half of the edge of a leaf, from its tip backwards: direction in degrees, and how far out. Three lobes, two notches.
EDGE = ((0, 1.00), (9, 0.86), (17, 0.66), (25, 0.55), (34, 0.72), (44, 0.90), (55, 0.76), (66, 0.56), (78, 0.62), (92, 0.70), (112, 0.56),
        (140, 0.34))
STALK = 0.34                                                    # part of the reach that is stalk


def leaf(reach: float) -> Mesh:
    """Starts at the stem (0, 0, 0) and grows along x. No point is further than ``reach`` from the stem."""
    half = [(math.radians(a), r) for a, r in EDGE]
    outline = half + [(-a, r) for a, r in reversed(half[1:])]
    size = 1 - STALK
    top = [(STALK, 0.0, 0.0)] + [(STALK + size * r * math.cos(a), size * r * math.sin(a), -0.16 * r ** 2) for a, r in outline]
    n, thick = len(top), 0.006
    points = np.array(top + [(x, y, z - thick) for x, y, z in top])
    ring = [(i, i % (n - 1) + 1) for i in range(1, n)]
    faces = [(0, a, b) for a, b in ring] + [(n, n + b, n + a) for a, b in ring]
    faces += [t for a, b in ring for t in ((a, n + a, n + b), (a, n + b, b))]
    # the stalk: a thin bar with three sides
    w, k = 0.012, len(points)
    points = np.vstack([points, [(x, *c) for x in (0.0, STALK + 0.05) for c in ((-w, 0.0), (w, 0.0), (0.0, -1.7 * w))]])
    for a, b in ((0, 1), (1, 2), (2, 0)):
        faces += [(k + a, k + b, k + 3 + b), (k + a, k + 3 + b, k + 3 + a)]
    faces += [(k, k + 2, k + 1), (k + 3, k + 4, k + 5)]
    points *= reach / np.linalg.norm(points, axis=1).max()
    return points, np.array(faces)


def pod(length: float, radius: float) -> Mesh:
    """Stands on (0, 0, 0) and points up: five ridges, widest near its foot, and a thin tip."""
    sides, rings = 10, ((0.0, 0.45), (0.06, 0.9), (0.30, 1.0), (0.65, 0.72), (0.90, 0.28))
    points = [(radius * r * (1.0 if i % 2 == 0 else 0.80) * math.cos(2 * math.pi * i / sides),
               radius * r * (1.0 if i % 2 == 0 else 0.80) * math.sin(2 * math.pi * i / sides), h * length)
              for h, r in rings for i in range(sides)]
    foot, tip = len(points), len(points) + 1
    points += [(0, 0, 0), (0, 0, length)]
    faces = []
    for k in range(len(rings) - 1):
        for i in range(sides):
            a, b = k * sides + i, k * sides + (i + 1) % sides
            faces += [(a, b, b + sides), (a, b + sides, a + sides)]
    last = (len(rings) - 1) * sides
    faces += [(foot, (i + 1) % sides, i) for i in range(sides)] + [(tip, last + i, last + (i + 1) % sides) for i in range(sides)]
    return np.array(points, float), np.array(faces)
