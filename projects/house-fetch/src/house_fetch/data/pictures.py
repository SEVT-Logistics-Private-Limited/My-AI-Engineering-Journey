"""Pictures for a recorded dataset, drawn from its exact replay: what the wrist and base cameras saw at every frame."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ..camera import Camera
from ..kit import Kit
from . import schema
from .dataset import REPLAY_PATH, VIDEO_PATH, read_rows, where, write_info, write_rows
from .recorder import load, replay

CAMERAS = {"observation.images.wrist": "wrist", "observation.images.base": "base"}
STATS_EVERY = 10


def add(root: str | Path, kit: Kit | None = None) -> int:
    """Draw every episode's pictures and add them to the dataset. Returns how many were drawn. Stops at a replay that differs."""
    import imageio_ffmpeg

    root, kit, drawn = Path(root), kit or Kit(), 0
    info = json.loads((root / "meta" / "info.json").read_text())
    stats = read_rows(root / "meta" / "episodes_stats.jsonl")
    h, w, _ = schema.IMAGE_SHAPE
    cameras = {key: Camera(kit.robot, name, (w, h)) for key, name in CAMERAS.items()}
    for i in range(info["total_episodes"]):
        videos, seen = {}, {key: [] for key in cameras}
        for key in cameras:
            path = root / where(VIDEO_PATH, i, video_key=key)
            path.parent.mkdir(parents=True, exist_ok=True)
            videos[key] = imageio_ffmpeg.write_frames(str(path), (w, h), fps=schema.FPS, codec="libx264", pix_fmt_out="yuv420p",
                                                      macro_block_size=1, output_params=["-crf", "18", "-g", "2"], ffmpeg_log_level="error")
            videos[key].send(None)

        def look(frame: int, videos: dict = videos, seen: dict = seen) -> None:
            for key, camera in cameras.items():
                shot = camera.take().rgb
                videos[key].send(np.ascontiguousarray(shot))
                if frame % STATS_EVERY == 0:
                    seen[key].append(shot)

        ep = load(root / where(REPLAY_PATH, i))
        differs = replay(kit.world, ep, look)
        for v in videos.values():
            v.close()
        if differs is not None:
            raise schema.SchemaError(f"episode {i} does not replay exactly from frame {differs}: same machine and MuJoCo version?")
        stats[i]["stats"] |= {key: _numbers(np.array(shots)) for key, shots in seen.items()}
        drawn += len(ep) * len(cameras)
    for c in cameras.values():
        c.close()
    write_rows(root / "meta" / "episodes_stats.jsonl", stats)
    write_info(root, info["total_episodes"], info["total_frames"], info["total_tasks"], videos=True)
    return drawn


def _numbers(x: np.ndarray) -> dict[str, list]:
    """Per colour, from 0 to 1, in LeRobot's (3, 1, 1) shape."""
    x = x / 255.0
    rows = {"min": x.min((0, 1, 2)), "max": x.max((0, 1, 2)), "mean": x.mean((0, 1, 2)), "std": x.std((0, 1, 2))}
    return {k: v.reshape(3, 1, 1).tolist() for k, v in rows.items()} | {"count": [len(x)]}


