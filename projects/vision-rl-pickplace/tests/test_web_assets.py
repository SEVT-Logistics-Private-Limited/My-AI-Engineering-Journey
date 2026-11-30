"""The browser's 3D view: its robot model, the vendored three.js, and their wiring."""

import json
import re
import struct
import subprocess
import sys
from pathlib import Path

from pickplace.teleop import VISUAL_LINKS

PROJECT = Path(__file__).resolve().parents[1]
WEB = PROJECT / "web"
IMPORT = re.compile(r"""^(?:import|export|\})[^\n]*?\bfrom\s+['"]([^'"]+)['"]""", re.M)   # import statements only


def read_glb(path: Path) -> tuple[int, dict]:
    data = path.read_bytes()
    magic, version, total = struct.unpack_from("<III", data)
    length, kind = struct.unpack_from("<II", data, 12)
    assert (magic, version, kind, total) == (0x46546C67, 2, 0x4E4F534A, len(data))   # glTF 2.0 binary
    return len(data), json.loads(data[20:20 + length])


def summary(gltf: dict) -> list[tuple[str, int, int]]:
    """(mesh name, vertices, triangles) for every mesh."""
    acc = gltf["accessors"]
    return [(m["name"], acc[m["primitives"][0]["attributes"]["POSITION"]]["count"],
             acc[m["primitives"][0]["indices"]]["count"] // 3) for m in gltf["meshes"]]


def test_robot_model_has_a_node_per_link_and_stays_small():
    size, gltf = read_glb(WEB / "models" / "panda.glb")
    assert [gltf["nodes"][i]["name"] for i in gltf["scenes"][0]["nodes"]] == list(VISUAL_LINKS)
    assert gltf["extensionsRequired"] == ["KHR_mesh_quantization"]   # read natively by three.js: no decoder, no wasm
    assert size < 2_000_000
    assert "Apache License" in (WEB / "models" / "LICENSE-franka-panda.txt").read_text()


def test_robot_model_is_reproducible_from_the_export_script(tmp_path):
    subprocess.run([sys.executable, str(PROJECT / "scripts" / "export_web_model.py"), "--out-dir", str(tmp_path)],
                   check=True, capture_output=True, timeout=300)
    _, committed = read_glb(WEB / "models" / "panda.glb")
    _, fresh = read_glb(tmp_path / "panda.glb")
    assert summary(fresh) == summary(committed)


def test_page_modules_resolve_locally():
    vendor = WEB / "vendor" / "three"
    for js in vendor.glob("*.js"):
        if js.name.endswith(".min.js"):
            continue
        for spec in IMPORT.findall(js.read_text()):
            assert spec.startswith("./") and (vendor / spec).is_file(), (js.name, spec)   # no bare "three"
    for spec in IMPORT.findall((WEB / "viewer3d.js").read_text()):
        assert (WEB / spec).is_file(), spec
    app = (WEB / "app.js").read_text()
    assert 'import("./viewer3d.js")' in app                     # three.js loads only for the 3D view
