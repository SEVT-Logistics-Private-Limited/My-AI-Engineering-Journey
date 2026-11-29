"""Measure what a browser stream costs per tick: physics step, render, JPEG encode.

    python scripts/bench_stream.py                    # 480x360 and 320x240, quality 70
    python scripts/bench_stream.py --ticks 200 --quality 60

The remote server steps the simulation at 24 Hz (one control step = 10 physics
steps) and renders and encodes a frame for the browser. A tick has about 42 ms;
render + encode under ~25 ms leaves room to stream every tick (24 fps),
otherwise stream every second tick (12 fps) with physics still at 24 Hz.
"""

from __future__ import annotations

import argparse
import statistics
import time

import cv2
import numpy as np

from pickplace.config import load_config
from pickplace.env_place import PickPlaceEnv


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
    parser.add_argument("--sizes", default="480x360,320x240")
    args = parser.parse_args()

    cfg = load_config(args.config)
    env = PickPlaceEnv(cfg)
    rng = np.random.default_rng(0)
    period_ms = 1000 * cfg.sim.time_step * cfg.sim.control_substeps
    print(f"control period: {period_ms:.1f} ms ({1000 / period_ms:.0f} Hz)")
    for size in args.sizes.split(","):
        w, h = (int(v) for v in size.lower().split("x"))
        env.reset(seed=0)
        step_ms, render_ms, encode_ms, sizes = [], [], [], []
        for _ in range(args.ticks):
            action = np.r_[rng.uniform(-1, 1, 3), -1.0]          # wander, gripper open: arm in view
            t0 = time.perf_counter()
            env.step(action)
            t1 = time.perf_counter()
            frame = env.render_frame(w, h)
            t2 = time.perf_counter()
            jpg = encode_jpeg(frame, args.quality)
            t3 = time.perf_counter()
            step_ms.append(1000 * (t1 - t0))
            render_ms.append(1000 * (t2 - t1))
            encode_ms.append(1000 * (t3 - t2))
            sizes.append(len(jpg))
        stream = [r + e for r, e in zip(render_ms, encode_ms)]
        print(f"{w}x{h} q{args.quality}: step {statistics.median(step_ms):.1f} ms · "
              f"render {statistics.median(render_ms):.1f} ms (p95 {percentile(render_ms, 95):.1f}) · "
              f"encode {statistics.median(encode_ms):.1f} ms · render+encode {statistics.median(stream):.1f} ms "
              f"(p95 {percentile(stream, 95):.1f}) · frame {statistics.median(sizes) / 1024:.1f} KB "
              f"→ {statistics.median(sizes) * 24 / 1e6:.2f} MB/s at 24 fps")
        verdict = "24 fps" if statistics.median(stream) < 25 else "12 fps (physics still 24 Hz)"
        print(f"  stream at: {verdict}")
    env.close()


if __name__ == "__main__":
    main()
