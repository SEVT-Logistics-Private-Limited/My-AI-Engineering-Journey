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


def test_the_page_paces_the_3d_view_for_held_keys():
    """Slow devices: the view drops at once to a picture it draws smoothly, and is shown only once it does.

    Without it a device with no GPU drew 300 ms frames, and held keys (every 100 ms) reached the server up to
    570 ms apart, past the arm's 300 ms dead-man (scripts/slow_view_check.js measures it in a browser).
    """
    viewer = (WEB / "viewer3d.js").read_text()
    assert '{ pace = false } = {}' in viewer                      # opt-in: other pages using the viewer keep their pace
    assert "export function levelFor" in viewer and "this.hooks.onSettled?.()" in viewer
    assert "FRAME_BUDGET_MS = 60" in viewer and "SETTLE_MAX_MS = 5000" in viewer   # never locks anyone out
    app = (WEB / "app.js").read_text()
    assert '"auto", { pace: true })' in app
    assert "onSettled: () => { session.viewSettled = true; renderStatus(); }" in app
    assert '!session.viewSettled ? "Getting the 3D view ready…"' in app


def test_instruction_box_is_wired_into_the_page():
    """B5: the page, its module and the protocol agree on names (the browser player covers the behaviour)."""
    html = (WEB / "index.html").read_text()
    for element in ("instruct", "instruct-form", "instruct-text", "instruct-send", "examples", "plan", "plan-steps",
                    "plan-tag", "plan-note"):
        assert f'id="{element}"' in html, element
    assert 'maxlength="200"' in html                                 # the plan spec's limit
    plan_js = (WEB / "plan.js").read_text()
    app = (WEB / "app.js").read_text()
    for message in ("plan_wait", "plan", "step", "plan_done", "plan_error"):
        assert f'"{message}"' in plan_js and f'"{message}"' in app, message
    assert 'type: "instruct"' in plan_js
    assert 'from "./plan.js"' in app and (WEB / "plan.js").is_file()
    assert "innerHTML" not in plan_js                                 # server text is only ever set as text
    assert "style=" not in html                                       # the CSP forbids inline styles
