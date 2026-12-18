"""Write and check datasets in the LeRobot v2.1 layout (Stage 2.1).

    root/
      meta/info.json              format, fps, features, path templates, totals
      meta/tasks.jsonl            {"task_index", "task"}
      meta/episodes.jsonl         {"episode_index", "tasks", "length", EPISODE_FIELDS..., "details"}
      meta/episodes_stats.jsonl   per-episode min / max / mean / std / count of every feature
      data/chunk-000/episode_000000.parquet
      videos/chunk-000/observation.images.wrist/episode_000000.mp4      (H.264, yuv420p)
      replay/chunk-000/episode_000000.jsonl.gz                          (our exact command log; not LeRobot)

``validate`` reads a dataset back and checks it against the schema: every column, shape and dtype, contiguous
frame and global indices, timestamps = frame_index / fps, video frame counts and sizes, and the totals. It is
the acceptance check for every dataset we write; it does not need the ``lerobot`` package.

Every ``episodes.jsonl`` row has the same flat fields (``EPISODE_FIELDS``); anything else an episode's metadata
carries (attempts, operator reports, the fault injection, ...) goes into ``details`` as one JSON string. LeRobot's
v2.1 -> v3.0 converter turns these rows into one Arrow table and needs one schema for all of them: rows with
different fields made it fail on datasets that mix expert and takeover episodes (F14). ``replay/`` is ours: the
converter does not carry it, so keep the v2.1 dataset as the master copy.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from . import schema
from .recorder import Episode
from .tap import save_log

EPISODE_FIELDS = {"seed": int, "start_station": str, "instruction": str, "source": str, "outcome": str,
                  "interventions": int, "final_state_sha256": str}
EPISODE_KEYS = ("episode_index", "tasks", "length", *EPISODE_FIELDS, "details")


def episode_row(idx: int, task: str, length: int, meta: dict[str, Any]) -> dict[str, Any]:
    """One ``episodes.jsonl`` row: the same flat fields for every episode, the rest as JSON in ``details``."""
    row: dict[str, Any] = {"episode_index": idx, "tasks": [task], "length": length}
    for k, t in EPISODE_FIELDS.items():
        v = meta.get(k)
        if v is not None and not isinstance(v, t):
            raise schema.SchemaError(f"episode metadata {k!r} is {type(v).__name__}, expected {t.__name__}")
        row[k] = v
    rest = {k: v for k, v in meta.items() if k not in EPISODE_FIELDS}
    row["details"] = json.dumps(rest, sort_keys=True, allow_nan=False, default=str)
    return row


DATA_PATH = "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet"
VIDEO_PATH = "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4"
REPLAY_PATH = "replay/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.jsonl.gz"
NUMERIC = ("observation.state", "action", "action.joint_targets", "is_intervention", "is_pre_roll",
           "failure_stage", "next.done", "timestamp", "frame_index", "episode_index", "index", "task_index")


def _pa():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - environment problem, reported plainly
        raise RuntimeError("writing datasets needs pyarrow: pip install -e .[data]") from exc
    return pa, pq


def _stats(x: np.ndarray) -> dict[str, list]:
    x = np.asarray(x, np.float64)
    if x.ndim == 1:
        x = x[:, None]
    return {"min": x.min(0).tolist(), "max": x.max(0).tolist(), "mean": x.mean(0).tolist(),
            "std": x.std(0).tolist(), "count": [int(len(x))]}


def _image_stats(frames: np.ndarray) -> dict[str, list]:
    """Per-channel stats on [0, 1], LeRobot's (3, 1, 1) layout, from at most 100 evenly spaced frames."""
    idx = np.linspace(0, len(frames) - 1, min(100, len(frames))).astype(int)
    x = frames[idx].astype(np.float64) / 255.0
    ch = lambda a: [[[float(v)]] for v in a]
    return {"min": ch(x.min((0, 1, 2))), "max": ch(x.max((0, 1, 2))), "mean": ch(x.mean((0, 1, 2))),
            "std": ch(x.std((0, 1, 2))), "count": [int(len(idx))]}


def _write_video(path: Path, frames: np.ndarray, fps: int) -> None:
    import imageio_ffmpeg

    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames.shape[1:3]
    gen = imageio_ffmpeg.write_frames(str(path), (w, h), fps=fps, codec="libx264", pix_fmt_out="yuv420p",
                                      macro_block_size=1, output_params=["-crf", "18", "-g", "2"],
                                      ffmpeg_log_level="error")
    gen.send(None)
    for f in frames:
        gen.send(np.ascontiguousarray(f))
    gen.close()


class LeRobotWriter:
    def __init__(self, root: str | Path, fps: int = schema.FPS, robot_type: str = schema.ROBOT_TYPE):
        self.root = Path(root)
        if (self.root / "meta" / "info.json").exists():
            raise FileExistsError(f"{self.root} already holds a dataset")
        self.fps, self.robot_type = fps, robot_type
        self.tasks: dict[str, int] = {}
        self.episodes: list[dict[str, Any]] = []
        self.stats: list[dict[str, Any]] = []
        self.total_frames = 0

    def add(self, ep: Episode) -> int:
        """Write one episode; returns its index."""
        if not ep.frames:
            raise schema.SchemaError("an episode needs at least one frame")
        for f in ep.frames:
            schema.check_frame(f)
        pa, pq = _pa()
        idx, chunk = len(self.episodes), len(self.episodes) // schema.CHUNK_SIZE
        task_index = self.tasks.setdefault(ep.task, len(self.tasks))
        n = len(ep.frames)
        col = lambda k, dt: np.stack([np.asarray(f[k], dt).reshape(-1) for f in ep.frames])
        cols: dict[str, np.ndarray] = {
            "observation.state": col("observation.state", np.float32),
            "action": col("action", np.float32),
            "action.joint_targets": col("action.joint_targets", np.float32),
            "is_intervention": col("is_intervention", bool)[:, 0],
            "is_pre_roll": col("is_pre_roll", bool)[:, 0],
            "failure_stage": col("failure_stage", np.int64)[:, 0],
            "next.done": col("next.done", bool)[:, 0],
            "timestamp": (np.arange(n) / self.fps).astype(np.float32),
            "frame_index": np.arange(n, dtype=np.int64),
            "episode_index": np.full(n, idx, np.int64),
            "index": np.arange(self.total_frames, self.total_frames + n, dtype=np.int64),
            "task_index": np.full(n, task_index, np.int64),
        }
        arrays = {k: (pa.array(list(v), type=pa.list_(pa.float32())) if v.ndim == 2 else pa.array(v))
                  for k, v in cols.items()}
        path = self.root / DATA_PATH.format(episode_chunk=chunk, episode_index=idx)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table(arrays), path)
        stats = {k: _stats(v) for k, v in cols.items()}
        for key in schema.VIDEO_KEYS:
            frames = np.stack([f[key] for f in ep.frames])
            _write_video(self.root / VIDEO_PATH.format(episode_chunk=chunk, video_key=key, episode_index=idx),
                         frames, self.fps)
            stats[key] = _image_stats(frames)
        save_log(ep.log, self.root / REPLAY_PATH.format(episode_chunk=chunk, episode_index=idx))
        self.episodes.append(episode_row(idx, ep.task, n, ep.meta))
        self.stats.append({"episode_index": idx, "stats": stats})
        self.total_frames += n
        return idx

    def close(self) -> Path:
        meta = self.root / "meta"
        meta.mkdir(parents=True, exist_ok=True)
        n_ep = len(self.episodes)
        info = {
            "codebase_version": schema.CODEBASE_VERSION, "robot_type": self.robot_type,
            "total_episodes": n_ep, "total_frames": self.total_frames, "total_tasks": len(self.tasks),
            "total_videos": n_ep * len(schema.VIDEO_KEYS), "total_chunks": (n_ep - 1) // schema.CHUNK_SIZE + 1 if n_ep else 0,
            "chunks_size": schema.CHUNK_SIZE, "fps": self.fps, "splits": {"train": f"0:{n_ep}"},
            "data_path": DATA_PATH, "video_path": VIDEO_PATH, "features": schema.features(self.fps),
        }
        (meta / "info.json").write_text(json.dumps(info, indent=2) + "\n")
        write_jsonl(meta / "tasks.jsonl", [{"task_index": i, "task": t} for t, i in self.tasks.items()])
        write_jsonl(meta / "episodes.jsonl", self.episodes)
        write_jsonl(meta / "episodes_stats.jsonl", self.stats)
        return self.root


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def read_episode(root: str | Path, index: int) -> dict[str, np.ndarray]:
    """One episode's frame columns as numpy arrays (vector features as 2-D float32)."""
    _, pq = _pa()
    root = Path(root)
    table = pq.read_table(root / DATA_PATH.format(episode_chunk=index // schema.CHUNK_SIZE, episode_index=index))
    out = {}
    for name in table.column_names:
        v = table.column(name).to_pylist()
        out[name] = np.asarray(v, np.float32) if isinstance(v[0], list) else np.asarray(v)
    return out


def validate(root: str | Path) -> dict[str, Any]:
    """Check a dataset against the schema; raises SchemaError with every problem found, else returns totals."""
    import imageio_ffmpeg

    root = Path(root)
    problems: list[str] = []
    info = json.loads((root / "meta" / "info.json").read_text())
    feats = schema.features(info["fps"])
    if info["codebase_version"] != schema.CODEBASE_VERSION:
        problems.append(f"codebase_version {info['codebase_version']}")
    if info["features"] != json.loads(json.dumps(feats)):
        problems.append("info.json features differ from the schema")
    episodes = read_jsonl(root / "meta" / "episodes.jsonl")
    tasks = {t["task_index"]: t["task"] for t in read_jsonl(root / "meta" / "tasks.jsonl")}
    stats = read_jsonl(root / "meta" / "episodes_stats.jsonl")
    odd = [e.get("episode_index") for e in episodes if tuple(e) != EPISODE_KEYS]
    if odd:
        problems.append(f"episodes {odd[:5]}: fields differ from {list(EPISODE_KEYS)}")
    if len(episodes) != info["total_episodes"] or len(stats) != len(episodes):
        problems.append("episode count differs between info, episodes and stats")
    total = 0
    for ep in episodes:
        i = ep["episode_index"]
        cols = read_episode(root, i)
        n = ep["length"]
        if set(cols) != set(NUMERIC):
            problems.append(f"episode {i}: columns {sorted(set(cols) ^ set(NUMERIC))}")
            continue
        bad = [k for k in NUMERIC if len(cols[k]) != n or (cols[k].shape[1:] or (1,)) != tuple(feats[k]["shape"])]
        if bad:
            problems += [f"episode {i}: {k} has {cols[k].shape}, expected ({n}, {tuple(feats[k]['shape'])})"
                         for k in bad]
            total += len(cols["frame_index"])
            continue
        for k in ("observation.state", "action", "action.joint_targets", "timestamp"):
            if not np.all(np.isfinite(cols[k])):
                problems.append(f"episode {i}: {k} not finite")
        if not np.array_equal(cols["frame_index"], np.arange(n)):
            problems.append(f"episode {i}: frame_index not 0..{n - 1}")
        if not np.array_equal(cols["index"], np.arange(total, total + n)):
            problems.append(f"episode {i}: global index not contiguous")
        if not np.allclose(cols["timestamp"], np.arange(n) / info["fps"], atol=1e-4):
            problems.append(f"episode {i}: timestamps are not frame_index / fps")
        if np.any(cols["episode_index"] != i) or not set(np.unique(cols["task_index"])) <= set(tasks):
            problems.append(f"episode {i}: episode or task index")
        if not cols["next.done"][-1] or cols["next.done"][:-1].any():
            problems.append(f"episode {i}: next.done must be set on the last frame only")
        if np.any(cols["is_pre_roll"] & cols["is_intervention"]):
            problems.append(f"episode {i}: a frame is both pre-roll and intervention")
        fs = cols["failure_stage"]
        if np.any((fs < 0) | (fs >= len(schema.FAILURE_STAGES))) or np.any(fs[~cols["is_intervention"]] != 0):
            problems.append(f"episode {i}: failure_stage outside an intervention or out of range")
        for key in schema.VIDEO_KEYS:
            vp = root / VIDEO_PATH.format(episode_chunk=i // schema.CHUNK_SIZE, video_key=key, episode_index=i)
            if not vp.exists():
                problems.append(f"episode {i}: missing {vp.name} for {key}")
                continue
            frames, _ = imageio_ffmpeg.count_frames_and_secs(str(vp))
            if frames != n:
                problems.append(f"episode {i}: {key} has {frames} video frames, expected {n}")
        if not (root / REPLAY_PATH.format(episode_chunk=i // schema.CHUNK_SIZE, episode_index=i)).exists():
            problems.append(f"episode {i}: missing replay log")
        total += n
    if total != info["total_frames"]:
        problems.append(f"total_frames {info['total_frames']}, counted {total}")
    if problems:
        raise schema.SchemaError(f"{len(problems)} problem(s): " + "; ".join(problems[:10]))
    return {"episodes": len(episodes), "frames": total, "tasks": len(tasks)}
