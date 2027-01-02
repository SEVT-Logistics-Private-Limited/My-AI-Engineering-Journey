"""Checks a whole field: is every plant where it belongs, can the robot drive every lane, can every label be read?

    python scripts/verify_field.py                             # 5 rows of 20 plants
    python scripts/verify_field.py --rows 20 --plants 50       # the full field

Measures the finished model, not the numbers it was built from. Ends with 1 if anything is wrong.
"""

from __future__ import annotations

import argparse
import itertools
import math
import os
import sys
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

os.environ.setdefault("MUJOCO_GL", "egl")

import mujoco  # noqa: E402
import numpy as np  # noqa: E402
from house_fetch import limits  # noqa: E402
from house_fetch.robot import Robot  # noqa: E402

from farm_robot import labels  # noqa: E402
from farm_robot.camera import FieldCamera, pixels  # noqa: E402
from farm_robot.field import Field, Plant  # noqa: E402
from farm_robot.world import FieldWorld  # noqa: E402

ROOM_M = 0.03                           # the plan: at least this much free ground between the robot and the leaves on each side
CAMERA = (0.57, 0.95, math.radians(30))  # the low photo of the plan: this far from the stem, this high, looking down this much
AROUND_M = 0.03                         # a label is looked for where it must be, with this much around it
SOLID = ("stem", "stake", "arm", "bar", "label")


class Shapes:
    """Where the shapes of a plant really are."""

    def __init__(self, world: FieldWorld):
        self.m, self.d = world.model, world.data
        self.by_name = {self.m.geom(i).name: i for i in range(self.m.ngeom)}

    def points(self, g: int) -> np.ndarray:
        """The corners of a mesh, or of the box around another shape."""
        m = self.m
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            k = m.geom_dataid[g]
            local = m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k] + m.mesh_vertnum[k]]
        else:
            middle, half = m.geom_aabb[g][:3], m.geom_aabb[g][3:]
            local = middle + half * np.array(list(itertools.product((-1, 1), repeat=3)))
        return local @ self.d.geom_xmat[g].reshape(3, 3).T + self.d.geom_xpos[g]

    def of(self, kind: str, code: str) -> list[int]:
        if f"{kind}_{code}" in self.by_name:
            return [self.by_name[f"{kind}_{code}"]]
        return [self.by_name[n] for n in (f"{kind}_{code}_{i}" for i in range(12)) if n in self.by_name]

    def gap(self, a: int, b: int) -> float:
        return mujoco.mj_geomDistance(self.m, self.d, a, b, 1.0, None)


def problems(world: FieldWorld) -> Iterator[tuple[str, int, list[str]]]:
    """Name of the check, how many things were checked, and everything that is wrong."""
    f, s = world.field, Shapes(world)
    stems = {p.code: s.d.geom_xpos[s.by_name[f"stem_{p.code}"]] for p in f.plants}

    bad = [] if len(stems) == f.rows * f.per_row else [f"{len(stems)} plants instead of {f.rows * f.per_row}"]
    a, b = f.row_spacing, f.plant_spacing
    for p in f.plants:
        for r, n, want in ((p.row, p.no + 1, (b, 0)), (p.row + 1, p.no, (0, -a))):
            q = next((q for q in (f"POP{f.population}-R{r}-P{n}",) if q in stems), None)
            if q and not np.allclose((stems[q] - stems[p.code])[:2], want, atol=1e-4):
                bad.append(f"{q} is not {want} from {p.code}")
    yield "plants and their distances", len(stems), bad

    bad = []
    for p in f.plants:
        t = world.truth[p.code]
        top = max(s.points(g)[:, 2].max() for k in ("stem", "leaf", "pod") for g in s.of(k, p.code))
        if abs(top - t.height) > 1e-4 or abs(s.points(s.of("stem", p.code)[0])[:, 2].max() - t.height) > 1e-4:
            bad.append(f"{p.code} is {top:.3f} m high instead of {t.height:.3f}")
        if len(s.of("pod", p.code)) != t.pods:
            bad.append(f"{p.code} has {len(s.of('pod', p.code))} pods instead of {t.pods}")
    yield "height and pods as the true scores say", len(stems), bad

    bad, half = [], limits.BASE_HALF_M + ROOM_M
    for p in f.plants:
        y = np.concatenate([s.points(g)[:, 1] for k in ("leaf", "pod") for g in s.of(k, p.code)])
        for lane in {p.row, max(p.row - 1, 1)}:
            room = np.abs(y - f.lane_y(lane)).min()
            if room < half - 1e-6:
                bad.append(f"{p.code} leaves {room:.3f} m of lane {lane} free instead of {half:.3f}")
    yield f"{100 * ROOM_M:.0f} cm between robot and leaves", len(stems), bad

    bad, poses = [], [(p.x, f.lane_y(p.row), h) for p in f.plants for h in (0.0, math.pi)]
    for x, y, heading in poses:
        world.data.qpos[world.base_q] = x, y, heading
        mujoco.mj_forward(world.model, world.data)
        if touching := world.forbidden():
            bad.append(f"the robot at {x:.2f}, {y:.2f} touches: {world.describe(touching)}")
    world.reset()
    yield "the robot fits beside every plant, arm folded, both ways", len(poses), bad

    bad, boxes = [], {}
    for p in f.plants:
        points = np.concatenate([s.points(g) for k in SOLID for g in s.of(k, p.code)])
        boxes[p.code] = points[:, :2].min(0), points[:, :2].max(0)
        pods = s.of("pod", p.code)
        for g, h in [*itertools.combinations(pods, 2), *itertools.product(pods, [s.of(k, p.code)[0] for k in SOLID[1:]])]:
            if s.gap(g, h) <= 0:
                bad.append(f"{world.describe((g, h))} overlap")
    half = world.house.marker_size * 2 / 3
    boxes |= {f"floor marker {i}": (np.array([k.x - half, k.y - half]), np.array([k.x + half, k.y + half]))
              for i, k in enumerate(f.markers)}
    names, low, high = list(boxes), np.array([b[0] for b in boxes.values()]), np.array([b[1] for b in boxes.values()])
    for i, n in enumerate(names):
        for j in np.flatnonzero(((low[i] < high[i + 1:]) & (low[i + 1:] < high[i])).all(1)):
            bad.append(f"{n} and {names[i + 1 + j]} overlap")
    yield "nothing overlaps: plants, pods, stakes, labels, floor markers", len(names), bad


def unread(world: FieldWorld, plants: Sequence[Plant]) -> list[str]:
    """The labels that do not read right in the low photo."""
    bad, f, (away, high_up, down) = [], world.field, CAMERA
    camera, label = FieldCamera(Robot(world)), f.settings["label"]
    size = label["code"] * (1 + 2 * label["rim_modules"] / labels.MODULES) / 2 + AROUND_M
    for p in plants:
        shot = camera.take_from((p.x, p.y - away, high_up), (p.x, p.y, high_up - away * math.tan(down)))
        y, z = p.y - label["out"], label["height"]
        corner = pixels(shot, np.array([(p.x + i * size, y, z + j * size) for i in (-1, 1) for j in (-1, 1)]))
        (u0, v0), (u1, v1) = np.maximum(corner.min(0), 0).astype(int), np.maximum(corner.max(0), 0).astype(int)
        code = labels.read(shot.rgb[v0:v1, u0:u1])
        if code != p.code:
            bad.append(f"the label of {p.code} reads {code}")
    camera.close()
    return bad


def build(rows: int, per_row: int, seed: int) -> FieldWorld:
    world = FieldWorld(Field.load(rows=rows, plants_per_row=per_row), seed)
    world.reset()
    return world


def unread_part(job: tuple[int, int, int, int, int]) -> list[str]:
    """One process' share of the labels."""
    *field, part, parts = job
    world = build(*field)
    return unread(world, world.field.plants[part::parts])


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--rows", type=int, default=5)
    a.add_argument("--plants", type=int, default=20, help="in each row")
    a.add_argument("--seed", type=int, default=10000)
    args, start = a.parse_args(), time.perf_counter()
    size = args.rows, args.plants, args.seed
    world = build(*size)
    print(f"{args.rows} x {args.plants} plants, seed {args.seed}: {world.model.ngeom} shapes, built in {time.perf_counter() - start:.1f} s")
    parts = min(os.cpu_count() or 1, math.ceil(len(world.field.plants) / 50))
    os.environ["LP_NUM_THREADS"] = "1"                          # one core for each process, also for drawing
    with ProcessPoolExecutor(parts, get_context("spawn")) as pool:
        jobs = pool.map(unread_part, [(*size, i, parts) for i in range(parts)])
        found = [*problems(world)]
        found.append(("every label reads right in the low photo", len(world.field.plants), [line for part in jobs for line in part]))
    wrong = 0
    for name, n, bad in found:
        print(f"{'ok  ' if not bad else 'BAD '} {n:5d}  {name}")
        for line in bad[:10]:
            print(f"            {line}")
        wrong += len(bad)
    print(f"{wrong} problems, {time.perf_counter() - start:.0f} s")
    return min(wrong, 1)


if __name__ == "__main__":
    sys.exit(main())
