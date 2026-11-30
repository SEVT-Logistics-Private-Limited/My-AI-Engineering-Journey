"""Export the Franka Panda's visual meshes for the browser's 3D view: web/models/panda.glb.

    python scripts/export_web_model.py

The page draws the robot itself (web/viewer3d.js) from the link poses the server
streams, so it needs the same meshes the simulation uses. This reads PyBullet's
franka_panda model (URDF, OBJ meshes, MTL materials and texture atlas) and writes
one binary glTF:

* a node per URDF link, named after it, holding one mesh per material, with the
  URDF visual origin baked in: the page only sets each link node's world pose;
* four PBR materials instead of the texture atlas, which only paints the dark
  grey side panels onto white plastic: white, grey, dark (joint rings) and an
  accent colour;
* 16-bit positions and 8-bit normals (KHR_mesh_quantization, which three.js
  reads natively, so the page needs no decoder and the CSP needs no wasm).

Only numpy and Pillow (already installed with matplotlib). The model is
Apache-2.0 (franka_panda/LICENSE.txt in pybullet_data); a copy goes next to the
GLB.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "web" / "models"

# Colours in sRGB (glTF wants linear; converted on write). Roughness/metalness by eye against
# Franka's matte white shell, grey side panels and black joint rings.
MATERIALS = {
    "white": {"color": (0.93, 0.94, 0.95), "roughness": 0.42, "metallic": 0.0},
    "grey": {"color": (0.40, 0.41, 0.43), "roughness": 0.55, "metallic": 0.0},
    "dark": {"color": (0.13, 0.135, 0.145), "roughness": 0.6, "metallic": 0.0},
    "accent": {"color": (0.04, 0.54, 0.78), "roughness": 0.35, "metallic": 0.0, "emissive": 0.25},
}

GLB_MAGIC, GLB_VERSION = 0x46546C67, 2
CHUNK_JSON, CHUNK_BIN = 0x4E4F534A, 0x004E4942
BYTE, SHORT, USHORT, UINT, FLOAT = 5120, 5122, 5123, 5125, 5126
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def classify(rgb: np.ndarray) -> str:
    """One of MATERIALS for an sRGB colour in [0, 1]."""
    r, g, b = rgb
    if max(rgb) - min(rgb) > 0.25:
        return "accent"
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "white" if lum >= 0.7 else "grey" if lum >= 0.33 else "dark"


# ------------------------------------------------------------------- reading
@dataclass
class Obj:
    v: np.ndarray
    vt: np.ndarray
    faces: list[tuple[tuple[int, int, int], ...]] = field(default_factory=list)   # corners: (v, vt, vn), -1 if absent
    face_mtl: list[str] = field(default_factory=list)
    mtl: dict[str, dict] = field(default_factory=dict)


def read_mtl(path: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    cur = None
    for line in path.read_text().splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "newmtl":
            cur = out.setdefault(" ".join(parts[1:]), {"Kd": (1.0, 1.0, 1.0), "map": None})
        elif cur is not None and parts[0] == "Kd":
            cur["Kd"] = tuple(float(x) for x in parts[1:4])
        elif cur is not None and parts[0] == "map_Kd":
            cur["map"] = path.parent / parts[-1]
    return out


def read_obj(path: Path) -> Obj:
    v, vt, faces, face_mtl, mtl = [], [], [], [], {}
    current = ""
    for line in path.read_text().splitlines():
        parts = line.split()
        if not parts:
            continue
        tag = parts[0]
        if tag == "v":
            v.append([float(x) for x in parts[1:4]])
        elif tag == "vt":
            vt.append([float(x) for x in parts[1:3]])
        elif tag == "mtllib":
            lib = path.parent / " ".join(parts[1:])
            if lib.exists():
                mtl.update(read_mtl(lib))
        elif tag == "usemtl":
            current = " ".join(parts[1:])
        elif tag == "f":
            corners = []
            for c in parts[1:]:
                idx = (c.split("/") + ["", ""])[:3]
                corners.append(tuple(int(i) - 1 if i else -1 for i in idx))
            for k in range(1, len(corners) - 1):            # fan-triangulate polygons
                faces.append((corners[0], corners[k], corners[k + 1]))
                face_mtl.append(current)
    return Obj(np.array(v, float), np.array(vt, float).reshape(-1, 2), faces, face_mtl, mtl)


def face_colours(obj: Obj) -> list[str]:
    """Material class per face: the texture at the face's centre where there is one, else Kd."""
    images: dict[Path, np.ndarray] = {}
    out = []
    for face, name in zip(obj.faces, obj.face_mtl):
        m = obj.mtl.get(name, {"Kd": (1.0, 1.0, 1.0), "map": None})
        rgb = np.array(m["Kd"], float)
        if m["map"] is not None and all(c[1] >= 0 for c in face):
            img = images.get(m["map"])
            if img is None:
                img = images[m["map"]] = np.asarray(Image.open(m["map"]).convert("RGB"), float) / 255
            u, w = obj.vt[[c[1] for c in face]].mean(axis=0)
            h, wd = img.shape[:2]
            px = int(np.clip(round((u % 1.0) * (wd - 1)), 0, wd - 1))
            py = int(np.clip(round((1 - (w % 1.0)) * (h - 1)), 0, h - 1))
            rgb = rgb * img[py, px]
        out.append(classify(rgb))
    return out


def rpy_matrix(rpy: list[float]) -> np.ndarray:
    r, p, y = rpy
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


def urdf_visuals(urdf: Path) -> list[tuple[str, Path, np.ndarray, np.ndarray]]:
    """(link name, mesh path, rotation, translation) for every link with a mesh visual."""
    out = []
    for link in ET.parse(urdf).getroot().findall("link"):
        for vis in link.findall("visual"):
            mesh = vis.find("geometry/mesh")
            if mesh is None:
                continue
            origin = vis.find("origin")
            xyz = [float(x) for x in (origin.get("xyz", "0 0 0") if origin is not None else "0 0 0").split()]
            rpy = [float(x) for x in (origin.get("rpy", "0 0 0") if origin is not None else "0 0 0").split()]
            path = urdf.parent / mesh.get("filename").replace("package://", "")
            out.append((link.get("name"), path, rpy_matrix(rpy), np.array(xyz)))
    return out


# ------------------------------------------------------------------ building
CREASE_DEG = 35.0      # faces meeting at a sharper angle keep a hard edge; gentler ones shade smoothly


def creased(v: np.ndarray, faces: np.ndarray, angle_deg: float = CREASE_DEG) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Weld coincident positions, then give each corner the area-weighted normal of the faces around
    its vertex that bend less than ``angle_deg`` from it: smooth curves, sharp edges, few vertices.

    The OBJ normals can't be used as they are: some meshes store a separate flat normal per
    triangle, which turns 12k positions into 60k vertices.
    """
    keys, inv = np.unique(np.round(v, 6), axis=0, return_inverse=True)
    f = inv.ravel()[faces]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    fn = np.cross(keys[f[:, 1]] - keys[f[:, 0]], keys[f[:, 2]] - keys[f[:, 0]])
    area = np.linalg.norm(fn, axis=1)
    f, fn, area = f[area > 1e-14], fn[area > 1e-14], area[area > 1e-14]
    unit = fn / area[:, None]
    cos_t = math.cos(math.radians(angle_deg))
    corner_v = f.ravel()
    order = np.argsort(corner_v, kind="stable")
    cv, cf = corner_v[order], order // 3
    starts = np.concatenate([[0], np.flatnonzero(np.diff(cv)) + 1])
    ends = np.concatenate([starts[1:], [len(cv)]])
    tris = np.empty(len(corner_v), np.int64)
    pos: list[np.ndarray] = []
    nrm: list[np.ndarray] = []
    for s, e in zip(starts, ends):
        clusters: list[list] = []                      # [seed unit normal, summed normal, output vertex]
        for j in range(s, e):
            face = cf[j]
            for cl in clusters:
                if unit[face] @ cl[0] >= cos_t:
                    cl[1] = cl[1] + fn[face]
                    tris[order[j]] = cl[2]
                    break
            else:
                clusters.append([unit[face], fn[face], len(pos)])
                tris[order[j]] = len(pos)
                pos.append(keys[cv[s]])
                nrm.append(fn[face])
        for cl in clusters:
            nrm[cl[2]] = cl[1]
    n = np.array(nrm)
    return np.array(pos), n / np.linalg.norm(n, axis=1, keepdims=True), tris.reshape(-1, 3)


def primitives(obj: Obj, rot: np.ndarray, trans: np.ndarray) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Per material: (positions N×3, normals N×3, triangle indices M×3) in the link frame."""
    classes = np.array(face_colours(obj))
    corners = np.array([[c[0] for c in face] for face in obj.faces])
    out = {}
    for name in MATERIALS:
        if not (classes == name).any():
            continue
        p, n, tris = creased(obj.v, corners[classes == name])
        out[name] = (p @ rot.T + trans, n @ rot.T, tris)
    return out


class GlbWriter:
    def __init__(self) -> None:
        self.bin = bytearray()
        self.gltf: dict = {"asset": {"version": "2.0", "generator": "pickplace scripts/export_web_model.py"},
                           "extensionsUsed": ["KHR_mesh_quantization"],
                           "extensionsRequired": ["KHR_mesh_quantization"],
                           "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [],
                           "accessors": [], "bufferViews": [], "buffers": []}
        self.material_index: dict[str, int] = {}
        for name, m in MATERIALS.items():
            lin = [srgb_to_linear(c) for c in m["color"]]
            mat = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": [*lin, 1.0], "metallicFactor": m["metallic"],
                                                          "roughnessFactor": m["roughness"]}}
            if m.get("emissive"):
                mat["emissiveFactor"] = [c * m["emissive"] for c in lin]
            self.material_index[name] = len(self.gltf["materials"])
            self.gltf["materials"].append(mat)

    def _view(self, data: bytes, target: int, stride: int | None = None) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        view = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data), "target": target}
        if stride:
            view["byteStride"] = stride
        self.bin += data
        self.gltf["bufferViews"].append(view)
        return len(self.gltf["bufferViews"]) - 1

    def _accessor(self, **fields) -> int:
        self.gltf["accessors"].append(fields)
        return len(self.gltf["accessors"]) - 1

    def add_link(self, link: str, prims: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]) -> None:
        children = []
        for name, (p, n, tris) in prims.items():
            lo, hi = p.min(axis=0), p.max(axis=0)
            centre, half = (lo + hi) / 2, float(np.max(hi - lo) / 2) or 1e-6   # uniform: keeps normals true
            q = np.clip(np.round((p - centre) / half * 32767), -32767, 32767).astype(np.int16)
            qpos = np.zeros((len(q), 4), np.int16)
            qpos[:, :3] = q
            qn = np.zeros((len(n), 4), np.int8)
            qn[:, :3] = np.clip(np.round(n * 127), -127, 127).astype(np.int8)
            pos_acc = self._accessor(bufferView=self._view(qpos.tobytes(), ARRAY_BUFFER, 8), componentType=SHORT,
                                     normalized=True, count=len(q), type="VEC3",
                                     min=q.min(axis=0).astype(int).tolist(), max=q.max(axis=0).astype(int).tolist())
            nrm_acc = self._accessor(bufferView=self._view(qn.tobytes(), ARRAY_BUFFER, 4), componentType=BYTE,
                                     normalized=True, count=len(qn), type="VEC3")
            big = len(q) > 65535
            idx = tris.astype(np.uint32 if big else np.uint16).ravel()
            idx_acc = self._accessor(bufferView=self._view(idx.tobytes(), ELEMENT_ARRAY_BUFFER),
                                     componentType=UINT if big else USHORT, count=int(idx.size), type="SCALAR")
            self.gltf["meshes"].append({"name": f"{link}/{name}", "primitives": [{
                "attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc}, "indices": idx_acc,
                "material": self.material_index[name]}]})
            self.gltf["nodes"].append({"name": f"{link}/{name}", "mesh": len(self.gltf["meshes"]) - 1,
                                       "translation": centre.round(6).tolist(), "scale": [round(half, 7)] * 3})
            children.append(len(self.gltf["nodes"]) - 1)
        self.gltf["nodes"].append({"name": link, "children": children})
        self.gltf["scenes"][0]["nodes"].append(len(self.gltf["nodes"]) - 1)

    def write(self, path: Path) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        self.gltf["buffers"] = [{"byteLength": len(self.bin)}]
        js = json.dumps(self.gltf, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        path.write_bytes(struct.pack("<III", GLB_MAGIC, GLB_VERSION, total)
                         + struct.pack("<II", len(js), CHUNK_JSON) + js
                         + struct.pack("<II", len(self.bin), CHUNK_BIN) + bytes(self.bin))
        return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    import pybullet_data

    urdf = Path(pybullet_data.getDataPath()) / "franka_panda" / "panda.urdf"
    writer = GlbWriter()
    for link, mesh, rot, trans in urdf_visuals(urdf):
        prims = primitives(read_obj(mesh), rot, trans)
        tris = sum(len(t) for _, _, t in prims.values())
        print(f"{link:18s} {mesh.parent.name}/{mesh.name:11s} {tris:6d} triangles  "
              + ", ".join(f"{k} {len(t)}" for k, (_, _, t) in prims.items()))
        writer.add_link(link, prims)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    size = writer.write(args.out_dir / "panda.glb")
    shutil.copyfile(urdf.parent / "LICENSE.txt", args.out_dir / "LICENSE-franka-panda.txt")
    print(f"wrote {args.out_dir / 'panda.glb'}: {size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
