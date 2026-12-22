"""Export the TidyBot's visual shapes for the browser: ``web/models/tidybot.glb``.

    python scripts/export_robot_model.py

The page draws the robot itself from the poses the server streams, so it needs the shapes the simulation uses. This reads
them from the compiled MuJoCo model, which means the frames match by construction, and writes one binary glTF:

* a node per moving part (``house_fetch.web.scene.moving_parts``), with everything fixed to that part baked in;
* 16-bit positions and 8-bit normals (KHR_mesh_quantization, read by three.js without a decoder).

The normals and the file writer are adapted from ``projects/vision-rl-pickplace/scripts/export_web_model.py`` at a2a03a3.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
from pathlib import Path

import mujoco
import numpy as np

from house_fetch.house import PROJECT
from house_fetch.web.scene import MODEL, moving_parts, part_of
from house_fetch.world import World

# sRGB colours of the finishes, by the brightness of the model's own material.
FINISHES = {
    "shell": {"color": (0.90, 0.91, 0.92), "roughness": 0.38, "metallic": 0.0},
    "metal": {"color": (0.62, 0.64, 0.66), "roughness": 0.42, "metallic": 0.35},
    "grey": {"color": (0.36, 0.38, 0.40), "roughness": 0.55, "metallic": 0.0},
    "dark": {"color": (0.11, 0.115, 0.125), "roughness": 0.6, "metallic": 0.0},
}
CREASE_DEG = 35.0                       # faces meeting at a sharper angle keep a hard edge
BYTE, SHORT, USHORT, UINT = 5120, 5122, 5123, 5125
VERTICES, INDICES = 34962, 34963


def finish_of(rgba: np.ndarray) -> str:
    v = float(rgba[:3].mean())
    return "shell" if v > 0.7 else "metal" if v > 0.55 else "grey" if v > 0.25 else "dark"


def creased(v: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Weld equal corners, then one normal per group of faces that meet at less than ``CREASE_DEG``."""
    keys, inv = np.unique(np.round(v, 6), axis=0, return_inverse=True)
    f = inv.ravel()[faces]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    fn = np.cross(keys[f[:, 1]] - keys[f[:, 0]], keys[f[:, 2]] - keys[f[:, 0]])
    area = np.linalg.norm(fn, axis=1)
    f, fn, area = f[area > 1e-14], fn[area > 1e-14], area[area > 1e-14]
    unit, cos_t = fn / area[:, None], math.cos(math.radians(CREASE_DEG))
    order = np.argsort(f.ravel(), kind="stable")
    corner, face = f.ravel()[order], order // 3
    starts = np.concatenate([[0], np.flatnonzero(np.diff(corner)) + 1, [len(corner)]])
    tris, pos, normals = np.empty(f.size, np.int64), [], []
    for s, e in zip(starts[:-1], starts[1:], strict=True):
        groups: list[list] = []                              # [first unit normal, summed normal, output vertex]
        for j in range(s, e):
            for g in groups:
                if unit[face[j]] @ g[0] >= cos_t:
                    g[1] = g[1] + fn[face[j]]
                    tris[order[j]] = g[2]
                    break
            else:
                groups.append([unit[face[j]], fn[face[j]], len(pos)])
                tris[order[j]] = len(pos)
                pos.append(keys[corner[s]])
                normals.append(fn[face[j]])
        for g in groups:
            normals[g[2]] = g[1]
    n = np.array(normals)
    return np.array(pos), n / np.linalg.norm(n, axis=1, keepdims=True), tris.reshape(-1, 3)


class GlbWriter:
    def __init__(self) -> None:
        self.bin = bytearray()
        self.g: dict = {"asset": {"version": "2.0", "generator": "house-fetch export_robot_model.py"},
                        "extensionsUsed": ["KHR_mesh_quantization"], "extensionsRequired": ["KHR_mesh_quantization"],
                        "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [],
                        "bufferViews": [], "buffers": []}
        for name, m in FINISHES.items():
            linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in m["color"]]
            self.g["materials"].append({"name": name, "pbrMetallicRoughness": {
                "baseColorFactor": [*linear, 1.0], "metallicFactor": m["metallic"], "roughnessFactor": m["roughness"]}})

    def _put(self, a: np.ndarray, target: int, stride: int | None = None, **accessor) -> int:
        self.bin += b"\0" * (-len(self.bin) % 4)
        data = a.tobytes()
        view = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data), "target": target}
        self.g["bufferViews"].append(view | ({"byteStride": stride} if stride else {}))
        self.bin += data
        self.g["accessors"].append({"bufferView": len(self.g["bufferViews"]) - 1, **accessor})
        return len(self.g["accessors"]) - 1

    def add(self, part: str, shapes: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]) -> None:
        g, children = self.g, []
        for finish, (p, n, tris) in shapes.items():
            lo, hi = p.min(axis=0), p.max(axis=0)
            middle, half = (lo + hi) / 2, float(np.max(hi - lo) / 2)               # one scale for all axes keeps normals true
            q = np.zeros((len(p), 4), np.int16)
            q[:, :3] = np.clip(np.round((p - middle) / half * 32767), -32767, 32767)
            qn = np.zeros((len(n), 4), np.int8)
            qn[:, :3] = np.clip(np.round(n * 127), -127, 127)
            big = len(p) > 65535
            pos = self._put(q, VERTICES, 8, componentType=SHORT, normalized=True, count=len(q), type="VEC3",
                            min=q[:, :3].min(axis=0).tolist(), max=q[:, :3].max(axis=0).tolist())
            nrm = self._put(qn, VERTICES, 4, componentType=BYTE, normalized=True, count=len(qn), type="VEC3")
            idx = self._put(tris.astype(np.uint32 if big else np.uint16).ravel(), INDICES,
                            componentType=UINT if big else USHORT, count=int(tris.size), type="SCALAR")
            g["meshes"].append({"name": f"{part}_{finish}", "primitives": [{
                "attributes": {"POSITION": pos, "NORMAL": nrm}, "indices": idx, "material": list(FINISHES).index(finish)}]})
            g["nodes"].append({"name": f"{part}_{finish}", "mesh": len(g["meshes"]) - 1,
                               "translation": middle.round(6).tolist(), "scale": [round(half, 7)] * 3})
            children.append(len(g["nodes"]) - 1)
        g["nodes"].append({"name": part, "children": children})
        g["scenes"][0]["nodes"].append(len(g["nodes"]) - 1)

    def write(self, path: Path) -> int:
        self.bin += b"\0" * (-len(self.bin) % 4)
        self.g["buffers"] = [{"byteLength": len(self.bin)}]
        js = json.dumps(self.g, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        path.write_bytes(struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
                         + struct.pack("<II", len(self.bin), 0x004E4942) + bytes(self.bin))
        return total


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=PROJECT / "web" / MODEL)
    out = ap.parse_args().out
    w = World()
    m = w.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    parts: dict[str, dict[str, list]] = {name: {} for name, _ in moving_parts(m)}
    for g in np.nonzero(w.is_robot & (m.geom_group == 2) & (m.geom_type == mujoco.mjtGeom.mjGEOM_MESH))[0]:
        body = part_of(m, m.geom_bodyid[g])
        rot, at = d.xmat[body].reshape(3, 3), d.xpos[body]
        k = m.geom_dataid[g]
        v = m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k] + m.mesh_vertnum[k]]
        v = (v @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g] - at) @ rot
        f = m.mesh_face[m.mesh_faceadr[k]:m.mesh_faceadr[k] + m.mesh_facenum[k]]
        rgba = m.mat_rgba[m.geom_matid[g]] if m.geom_matid[g] >= 0 else m.geom_rgba[g]
        parts[m.body(body).name].setdefault(finish_of(rgba), []).append(creased(v, f))
    glb, count = GlbWriter(), 0
    for name, finishes in parts.items():
        shapes = {}
        for finish, pieces in finishes.items():
            first = np.cumsum([0, *(len(p) for p, _, _ in pieces)])
            shapes[finish] = (np.vstack([p for p, _, _ in pieces]), np.vstack([n for _, n, _ in pieces]),
                              np.vstack([t + first[i] for i, (_, _, t) in enumerate(pieces)]))
            count += len(shapes[finish][2])
        glb.add(name, shapes)
    out.parent.mkdir(parents=True, exist_ok=True)
    print(f"wrote {out}: {len(parts)} parts, {count} triangles, {glb.write(out) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
