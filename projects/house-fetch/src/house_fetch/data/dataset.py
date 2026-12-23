"""Write, read and check datasets in the LeRobot v2.1 layout.

Based on projects/pickplace-abcd/src/pickplace_abcd/data/writer.py at fe42440; numbers first, pictures later.

    root/meta/{info.json, tasks.jsonl, episodes.jsonl, episodes_stats.jsonl}
         data/chunk-000/episode_000000.parquet
         videos/chunk-000/observation.images.wrist/episode_000000.mp4    after ``pictures.add``
         replay/chunk-000/episode_000000.npz                              ours: what an exact replay needs

Every row of ``episodes.jsonl`` has the same fields, the rest as JSON text in ``details``: LeRobot's converter to v3.0 needs that
(ABCD failure F14). The converter does not carry ``replay/``: keep the v2.1 dataset as the master copy.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from . import schema
from .recorder import Episode, load, save

EPISODE_FIELDS = {"seed": int, "stage": int, "source": str, "outcome": str, "label": str, "interventions": int}
EPISODE_KEYS = ("episode_index", "tasks", "length", *EPISODE_FIELDS, "details")
DATA_PATH = "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet"
VIDEO_PATH = "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4"
REPLAY_PATH = "replay/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.npz"


def where(template: str, index: int, **more: str) -> str:
    return template.format(episode_chunk=index // schema.CHUNK_SIZE, episode_index=index, **more)


def _arrow() -> tuple[Any, Any]:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as e:
        raise RuntimeError("datasets need pyarrow: pip install -e .[data]") from e
    return pa, pq


def write_rows(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_info(root: Path, episodes: int, frames: int, tasks: int, videos: bool) -> None:
    info = {"codebase_version": schema.CODEBASE_VERSION, "robot_type": schema.ROBOT_TYPE, "schema_version": schema.SCHEMA_VERSION,
            "total_episodes": episodes, "total_frames": frames, "total_tasks": tasks,
            "total_videos": episodes * len(schema.VIDEO_KEYS) * videos, "total_chunks": -(-episodes // schema.CHUNK_SIZE),
            "chunks_size": schema.CHUNK_SIZE, "fps": schema.FPS, "splits": {"train": f"0:{episodes}"},
            "data_path": DATA_PATH, "video_path": VIDEO_PATH if videos else None, "features": schema.features(videos)}
    (root / "meta" / "info.json").write_text(json.dumps(info, indent=2) + "\n")


class Writer:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        if (self.root / "meta" / "info.json").exists():
            raise FileExistsError(f"{self.root} already holds a dataset")
        self.tasks: dict[str, int] = {}
        self.rows: list[dict] = []
        self.stats: list[dict] = []
        self.frames = 0

    def add(self, ep: Episode) -> int:
        """Write one episode; returns its index. The meta-information of ``ep`` must hold every one of EPISODE_FIELDS."""
        pa, pq = _arrow()
        check_columns(ep.frames, len(ep))
        i, n = len(self.rows), len(ep)
        meta = dict(ep.meta)
        row = {"episode_index": i, "tasks": [ep.task], "length": n}
        for k, t in EPISODE_FIELDS.items():
            if not isinstance(meta.get(k), t):
                raise schema.SchemaError(f"episode information {k!r} is {meta.get(k)!r}, expected {t.__name__}")
            row[k] = meta.pop(k)
        row["details"] = json.dumps(meta, sort_keys=True, allow_nan=False)
        task = self.tasks.setdefault(ep.task, len(self.tasks))
        count = np.arange(n)
        cols = ep.frames | {"timestamp": (count / schema.FPS).astype(np.float32), "frame_index": count, "index": self.frames + count,
                            "episode_index": np.full(n, i), "task_index": np.full(n, task)}
        arrays = {k: pa.FixedSizeListArray.from_arrays(pa.array(cols[k].ravel()), cols[k].shape[1]) if k in schema.VECTORS
                  else pa.array(cols[k]) for k in schema.COLUMNS}
        path = self.root / where(DATA_PATH, i)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table(arrays), path)
        save(ep, self.root / where(REPLAY_PATH, i))
        self.rows.append(row)
        self.stats.append({"episode_index": i, "stats": {k: numbers(cols[k]) for k in schema.COLUMNS}})
        self.frames += n
        return i

    def close(self) -> Path:
        meta = self.root / "meta"
        meta.mkdir(parents=True, exist_ok=True)
        write_rows(meta / "tasks.jsonl", [{"task_index": i, "task": t} for t, i in self.tasks.items()])
        write_rows(meta / "episodes.jsonl", self.rows)
        write_rows(meta / "episodes_stats.jsonl", self.stats)
        write_info(self.root, len(self.rows), self.frames, len(self.tasks), videos=False)
        return self.root


def numbers(x: np.ndarray) -> dict[str, list]:
    x = x.astype(np.float64).reshape(len(x), -1)
    return {"min": x.min(0).tolist(), "max": x.max(0).tolist(), "mean": x.mean(0).tolist(), "std": x.std(0).tolist(), "count": [len(x)]}


def check_columns(cols: dict[str, np.ndarray], n: int) -> None:
    """Every recorded column there, one row per frame, the right width, finite, and labels that make sense."""
    for k in (*schema.VECTORS, *schema.FLAGS):
        want = (n, len(schema.VECTORS[k])) if k in schema.VECTORS else (n,)
        if k not in cols or cols[k].shape != want:
            raise schema.SchemaError(f"{k}: {cols[k].shape if k in cols else 'missing'}, expected {want}")
        if not np.isfinite(cols[k]).all():
            raise schema.SchemaError(f"{k}: not finite")
    person, stage = cols["is_intervention"], cols["failure_stage"]
    if (cols["is_pre_roll"] & person).any():
        raise schema.SchemaError("a frame is both before and in a takeover")
    if (stage < 0).any() or (stage >= len(schema.FAILURE_STAGES)).any() or (stage[~person] != 0).any():
        raise schema.SchemaError("failure_stage outside a takeover, or out of range")
    if not cols["next.done"][-1] or cols["next.done"][:-1].any():
        raise schema.SchemaError("next.done must be set on the last frame only")


def read_frames(root: str | Path, index: int) -> dict[str, np.ndarray]:
    """One episode's columns, with the types they were written in."""
    table = _arrow()[1].read_table(Path(root) / where(DATA_PATH, index))
    out = {}
    for name in table.column_names:
        c = table.column(name).combine_chunks()
        out[name] = (c.flatten().to_numpy().reshape(len(c), -1) if name in schema.VECTORS else c.to_numpy(zero_copy_only=False))
    return out


def read_episode(root: str | Path, index: int) -> Episode:
    ep = load(Path(root) / where(REPLAY_PATH, index))
    ep.frames = read_frames(root, index)
    return ep


def validate(root: str | Path) -> dict[str, int]:
    """Read a dataset back and check all of it. Raises ``SchemaError`` with what is wrong; returns the totals."""
    root = Path(root)
    wrong: list[str] = []
    info = json.loads((root / "meta" / "info.json").read_text())
    videos = bool(info["total_videos"])
    rows, stats, tasks = (read_rows(root / "meta" / f"{n}.jsonl") for n in ("episodes", "episodes_stats", "tasks"))
    if info["features"] != schema.features(videos) or info["codebase_version"] != schema.CODEBASE_VERSION:
        wrong.append("info.json does not describe this schema")
    if not info["total_episodes"] == len(rows) == len(stats) or info["total_tasks"] != len(tasks):
        wrong.append("info.json, episodes, stats and tasks do not agree on the counts")
    total = 0
    for i, row in enumerate(rows):
        n = row["length"]
        if tuple(row) != EPISODE_KEYS or row["episode_index"] != i:
            wrong.append(f"episode {i}: fields or index of its row")
        cols = read_frames(root, i)
        try:
            check_columns(cols, n)
        except schema.SchemaError as e:
            wrong.append(f"episode {i}: {e}")
            continue
        counted = {"frame_index": np.arange(n), "index": np.arange(total, total + n), "episode_index": np.full(n, i)}
        wrong += [f"episode {i}: {k}" for k, v in counted.items() if not np.array_equal(cols[k], v)]
        if not np.allclose(cols["timestamp"], np.arange(n) / info["fps"], atol=1e-4):
            wrong.append(f"episode {i}: timestamps")
        if not (0 <= cols["task_index"][0] < len(tasks) and tasks[int(cols["task_index"][0])]["task"] == row["tasks"][0]):
            wrong.append(f"episode {i}: task")
        if len(load(root / where(REPLAY_PATH, i))) != n:
            wrong.append(f"episode {i}: the replay has another length")
        if videos:
            import imageio_ffmpeg
            for key in schema.VIDEO_KEYS:
                shown = imageio_ffmpeg.count_frames_and_secs(str(root / where(VIDEO_PATH, i, video_key=key)))[0]
                if shown != n:
                    wrong.append(f"episode {i}: {key} has {shown} pictures for {n} frames")
        total += n
    if total != info["total_frames"]:
        wrong.append(f"total_frames is {info['total_frames']}, counted {total}")
    if wrong:
        raise schema.SchemaError(f"{len(wrong)} problems: " + "; ".join(wrong[:10]))
    return {"episodes": len(rows), "frames": total, "tasks": len(tasks)}
