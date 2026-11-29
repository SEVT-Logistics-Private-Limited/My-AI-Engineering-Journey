"""Measure what a browser stream costs per tick: physics step, render, JPEG encode.

    python scripts/bench_stream.py                         # operator view, both renderers, 3 sizes
    python scripts/bench_stream.py --renderers tiny --sizes 480x360 --ticks 200

The remote server steps the simulation at 24 Hz (one control step = 10 physics
steps) and renders the operator's camera for the browser. A frame may take
70% of its period to render (``RENDER_BUDGET`` in remote/worker.py, which
shrinks frames that take longer): about 29 ms at 24 fps, 58 ms at 12 fps.
"egl" is PyBullet's OpenGL plugin (Mesa's CPU rasterizer without a GPU);
"tiny" is its built-in software renderer.
"""

from __future__ import annotations

import argparse
import dataclasses
import statistics
import time

import cv2
import numpy as np

from pickplace.config import load_config
from pickplace.teleop import PickPlaceSim

RENDER_BUDGET = 0.7


def encode_jpeg(rgb: np.ndarray, quality: int) -> bytes:
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return buf.tobytes()


def percentile(values: list[float], q: float) -> float:
    return float(np.percentile(values, q))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--ticks", type=int, default=120)
    parser.add_argument("--quality", type=int, default=70)
    parser.add_argument("--sizes", default="480x360,400x300,320x240")
    parser.add_argument("--renderers", default="tiny,egl")
    args = parser.parse_args()

    base = load_config(args.config)
    period_ms = 1000 * base.sim.time_step * base.sim.control_substeps
    print(f"control period: {period_ms:.1f} ms ({1000 / period_ms:.0f} Hz); a frame may render for "
          f"{RENDER_BUDGET * period_ms:.0f} ms at 24 fps, {RENDER_BUDGET * 2 * period_ms:.0f} ms at 12 fps")
    for renderer in args.renderers.split(","):
        cfg = base.replace(teleop=dataclasses.replace(base.teleop, renderer=renderer))
        try:
            sim = PickPlaceSim(cfg)
            sim.reset(seed=0)
        except RuntimeError as exc:
            print(f"{renderer}: not available here ({exc})")
            continue
        rng = np.random.default_rng(0)
        for size in args.sizes.split(","):
            w, h = (int(v) for v in size.lower().split("x"))
            sim.reset(seed=0)
            step_ms, render_ms, encode_ms, sizes = [], [], [], []
            for _ in range(args.ticks):
                action = np.r_[rng.uniform(-1, 1, 3), -1.0]          # wander, gripper open: arm in view
                t0 = time.perf_counter()
                sim.step(action)
                t1 = time.perf_counter()
                frame = sim.render_frame(w, h)
                t2 = time.perf_counter()
                jpg = encode_jpeg(frame, args.quality)
                t3 = time.perf_counter()
                step_ms.append(1000 * (t1 - t0))
                render_ms.append(1000 * (t2 - t1))
                encode_ms.append(1000 * (t3 - t2))
                sizes.append(len(jpg))
            render = statistics.median(render_ms[5:])                 # skip warm-up frames
            fps = 24 if render <= RENDER_BUDGET * period_ms else 12 if render <= RENDER_BUDGET * 2 * period_ms else 8
            print(f"{sim.renderer:4s} {w}x{h} q{args.quality}: step {statistics.median(step_ms):.1f} ms · "
                  f"render {render:.1f} ms (p95 {percentile(render_ms[5:], 95):.1f}) · "
                  f"encode {statistics.median(encode_ms):.1f} ms · frame {statistics.median(sizes) / 1024:.1f} KB"
                  f" · streams at {fps} fps → {statistics.median(sizes) * fps / 1e6:.2f} MB/s per viewer")
        sim.close()


if __name__ == "__main__":
    main()
