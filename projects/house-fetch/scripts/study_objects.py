"""R34, a study and not a gate: what would it take to fetch other things than 4 cm blocks?

    python scripts/study_objects.py [--runs 20 --first 30000]

Three everyday objects of the YCB set, as plain shapes with the set's published sizes and weights (its scanned models are
not used): foam brick 061, tomato soup can 005, tennis ball 056. Each lies at a random allowed spot on a table. Asked in turn:

    found today    the robot's block finder sees a whole block
    outlined       a finder without colour works: everything that rises above the table, from the depth picture
    lifted         gripped across its narrow side with the same arm motions, lifted 12 cm, held for 2 s, touching only the hand
    folded         still in the hand, and nowhere else, when the arm is folded for driving
    put back       unfolded, lowered to where it was and let go: within 2 cm, the same way up

The robot's own code is not changed by any of this.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import Counter

import cv2
import mujoco
import numpy as np

from house_fetch import base, find, motion, world
from house_fetch.arm import TUCK, Hand
from house_fetch.failures import Stop, Trouble
from house_fetch.kit import Kit, from_map
from house_fetch.perception import detect
from house_fetch.robot import run, wait
from house_fetch.world import random_spot

G = mujoco.mjtGeom
# shape, half sizes (m), weight (kg), colour. Sizes and weights: Calli et al., "The YCB Object and Model Set" (2015).
THINGS = {
    "foam brick": (G.mjGEOM_BOX, (0.025, 0.0375, 0.025), 0.028, (0.60, 0.15, 0.12)),
    "tomato soup can": (G.mjGEOM_CYLINDER, (0.033, 0.0505, 0), 0.349, (0.75, 0.12, 0.10)),
    "tennis ball": (G.mjGEOM_SPHERE, (0.03235, 0, 0), 0.058, (0.78, 0.90, 0.20)),
}
STAND_IN = "RED_BLOCK"                  # the body that gets the new shape
LET_GO_M = 0.008                        # a heavy thing sinks a little between the fingers
WIDEST_M = 0.080                        # the fingers open 85 mm
QUESTIONS = ("found today", "outlined", "lifted", "folded", "put back")


def kit_with(thing: str) -> Kit:
    shape, size, weight, colour = THINGS[thing]
    made = world.build_spec

    def build(house):
        spec = made(house)
        g = spec.geom(f"{STAND_IN}_box")
        g.type, g.size, g.mass, g.rgba = shape, size, weight, [*colour, 1]
        return spec
    world.build_spec = build
    try:
        return Kit()
    finally:
        world.build_spec = made


def height(thing: str) -> float:
    shape, size, *_ = THINGS[thing]
    return 2 * (size[1] if shape == G.mjGEOM_CYLINDER else size[2] if shape == G.mjGEOM_BOX else size[0])


def outline(kit: Kit, surface) -> tuple[float, float, float, float, float] | None:
    """Without colour: x, y, turn, narrow side and top of whatever rises above the surface."""
    shot = kit.camera.take()
    rows, cols = np.mgrid[0:shot.depth.shape[0], 0:shot.depth.shape[1]].reshape(2, -1)
    p = shot.points(rows, cols)
    x0, y0, x1, y1 = surface.box                                     # (higher up are the robot's own fingers)
    inside = (p[:, 0] > x0) & (p[:, 0] < x1) & (p[:, 1] > y0) & (p[:, 1] < y1)
    p = p[inside & (p[:, 2] > surface.height + 0.008) & (p[:, 2] < surface.height + 0.15)]
    if len(p) < 60:
        return None
    top = float(np.percentile(p[:, 2], 99))
    upper = p[p[:, 2] > surface.height + 0.55 * (top - surface.height)]        # the near side of a tall thing leans the outline
    (cx, cy), (a, b), angle = cv2.minAreaRect(upper[:, :2].astype(np.float32) * 1000)
    if a > b:                                                       # the fingers close along the hand's own sideways axis
        a, b, angle = b, a, angle + 90
    return cx / 1000, cy / 1000, math.radians(angle), a / 1000, top


def trial(kit: Kit, thing: str, seed: int, table: str, said: dict[str, bool]) -> None:
    """Asks the questions in turn and notes every yes in ``said``."""
    s, r, w = kit.house.surfaces[table], kit.robot, kit.world
    w.reset(seed, arm=TUCK, start=(*s.approach, s.heading))
    r.reset()
    x, y, yaw = random_spot(np.random.default_rng(seed), s)
    w.place_blocks([])                                              # the other blocks wait outside
    i = w.block_q[STAND_IN]
    w.data.qpos[i:i + 7] = x, y, s.height + height(thing) / 2 + 0.001, math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)
    mujoco.mj_forward(w.model, w.data)
    # Look from straight above, standing square to it (where to look first is not the question here).
    _, left = find.to_robot(s, x, y)
    room = find.side_room(kit.house, s)
    run(r, base.straight(r, *find.stand(s, min(max(left, room[0]), room[1]))))
    ahead, side = from_map(r.pose, x, y)
    run(r, motion.reach(kit, find.look_hand(s, ahead, ahead, side)))
    run(r, wait(0.6))
    at = w.block_pose(STAND_IN)[0].copy()                           # a ball may have rolled a little
    said["found today"] = any(b.whole for b in detect(kit.camera.take(), s.height))
    seen = outline(kit, s)
    if seen is None:
        return
    sx, sy, turn, narrow, top = seen
    said["outlined"] = math.hypot(sx - at[0], sy - at[1]) < 0.01 and abs(top - s.height - height(thing)) < 0.01 and narrow < WIDEST_M
    if not said["outlined"]:
        return
    gx, gy = from_map(r.pose, sx, sy)
    low = max(top - 0.03, s.height + s.grip_height)                  # 3 cm below its top, never closer to the table than for a block
    round_thing = THINGS[thing][0] != G.mjGEOM_BOX
    hand = Hand(gx, gy, low, 0.0 if round_thing else fold_half(turn - r.pose[2]), s.tilt)
    run(r, motion.line(kit, hand.back(0.12)))
    run(r, motion.fingers(kit, closed=False))
    run(r, motion.line(kit, hand, 0.10))
    run(r, motion.fingers(kit, closed=True))
    run(r, motion.line(kit, hand.up(0.12), 0.15))
    run(r, wait(2.0))
    lifted = w.block_pose(STAND_IN)[0][2] - at[2]
    said["lifted"] = lifted > 0.10 and w.block_touching(STAND_IN) == {"hand"}
    if not said["lifted"]:
        return
    run(r, motion.tuck(kit))
    run(r, wait(0.5))
    said["folded"] = w.block_touching(STAND_IN) == {"hand"}
    run(r, motion.reach(kit, hand.up(0.12)))
    run(r, motion.line(kit, hand.up(LET_GO_M), 0.08))
    run(r, motion.fingers(kit, closed=False))
    run(r, motion.line(kit, hand.up(LET_GO_M).back(0.14), 0.15))
    now, rot = w.block_pose(STAND_IN)
    said["put back"] = math.hypot(now[0] - at[0], now[1] - at[1]) < 0.02 and abs(now[2] - at[2]) < 0.005 and (
        THINGS[thing][0] == G.mjGEOM_SPHERE or rot[2, 2] > 0.99)


def fold_half(a: float) -> float:
    """A box is the same after half a turn."""
    return (a + math.pi / 2) % math.pi - math.pi / 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--first", type=int, default=30000)
    a = ap.parse_args()
    print(f"{'object':<17}{'table':<20}" + "".join(f"{q:>13}" for q in QUESTIONS))
    for thing in THINGS:
        kit = kit_with(thing)
        for table in ("kitchen_low_table", "study_table"):
            count, why = Counter(), Counter()
            for seed in range(a.first, a.first + a.runs):
                said: dict[str, bool] = {}
                try:
                    trial(kit, thing, seed, table, said)
                except (Stop, Trouble) as e:
                    why[f"{type(e).__name__}: {e}"] += 1
                count.update(q for q, yes in said.items() if yes)
            print(f"{thing:<17}{table:<20}" + "".join(f"{f'{count[q]}/{a.runs}':>13}" for q in QUESTIONS), flush=True)
            for text, n in why.most_common(3):
                print(f"    {n} x {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
