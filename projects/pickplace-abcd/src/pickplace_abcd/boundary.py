"""Equivalence test E0: the reused live code reaches the simulator only through the adapted objects.

The adapters turn every world-frame value that passes through ``scene``, ``controller`` and ``camera``. A live
module that called PyBullet directly would bypass them and see the real world frame. This scans, by parsing the
source (nothing is imported or run), every live module the station environment and the gate scripts can reach,
and reports each one that imports ``pybullet`` other than the three the adapters wrap.

One live module is reused for a few pure names only: ``teleop`` (the live web app, which also runs its own
simulator) for its input mapping, ``CONTROLS``, ``TeleopState`` and ``to_action`` (held keys -> a hand step, numpy
only), used by manual control. ``LIVE_PURE`` lists them; importing any other name from such a module is a bypass,
and the module is not followed further.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pickplace

LIVE_PACKAGE = Path(pickplace.__file__).resolve().parent
LIVE_PROJECT = LIVE_PACKAGE.parents[1]
OWN_PACKAGE = Path(__file__).resolve().parent

# The live modules behind the adapters: FramedScene wraps sim.Scene, StationController subclasses
# kinematics.PandaController, FramedCamera wraps camera.RGBDCamera (camera.render_presentation is the fixed
# showcase view for videos: it never feeds a skill).
WRAPPED = frozenset({"sim", "kinematics", "camera"})
# Where the gate scripts enter the live code besides the package: the live evaluation loops.
LIVE_SCRIPTS = (LIVE_PROJECT / "scripts" / "evaluate.py",)
# This project's own modules that may call PyBullet: the adapters themselves, and the equivalence harness (it sets
# joint states to seed the IK comparison and switches one contact off for the E2-free diagnostic; no skill or
# environment imports it), and the station world (it draws the drop zones as visual-only bodies with no collision
# shape and no mass, so they cannot touch the physics: test_world.py checks both), and the scripted joint-1 moves
# (motion.turn_to commands joint positions directly; the live controller only commands hand poses).
# motion.solve_pose also sets joint states, between a saved and a restored world, to iterate the IK for manual control.
OWN_ALLOWED = frozenset({"adapters", "equivalence", "motion", "world"})
# Live modules this project takes only pure names from (see the module docstring), and the names allowed.
LIVE_PURE = {"teleop": frozenset({"CONTROLS", "TeleopState", "to_action"})}
SIM_MODULES = frozenset({"pybullet", "pybullet_data", "pybullet_utils", "pybullet_envs"})


@dataclass(frozen=True)
class ScanResult:
    reached: tuple[str, ...]           # live modules reachable from the entry points
    bypasses: tuple[str, ...]          # reachable live modules (or scripts) that import PyBullet but are not wrapped
    own_bypasses: tuple[str, ...]      # this project's modules that import PyBullet but are not adapters

    @property
    def clean(self) -> bool:
        return not self.bypasses and not self.own_bypasses


def _imports(path: Path) -> tuple[set[str], set[str]]:
    """(live ``pickplace`` modules imported, top-level other modules imported) by one source file."""
    tree = ast.parse(path.read_text(), filename=str(path))
    live, other = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                (live.add(parts[1]) if parts[0] == "pickplace" and len(parts) > 1 else other.add(parts[0]))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level:                               # relative import inside the live package
                if mod:
                    live.add(mod.split(".")[0])
                else:
                    live.update(a.name for a in node.names)
            elif mod.split(".")[0] == "pickplace":
                rest = mod.split(".")[1:]
                if rest:
                    live.add(rest[0])
                else:
                    live.update(a.name for a in node.names)
            else:
                other.add(mod.split(".")[0])
    return live, other


def _pure_imports(path: Path) -> dict[str, set[str]]:
    """Names one source file imports from each ``LIVE_PURE`` module (``import pickplace.teleop`` counts as ``*``)."""
    out: dict[str, set[str]] = {}
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.ImportFrom) and not node.level and node.module:
            parts = node.module.split(".")
            if parts[0] == "pickplace" and len(parts) > 1 and parts[1] in LIVE_PURE:
                out.setdefault(parts[1], set()).update(a.name for a in node.names)
            elif node.module == "pickplace":
                for a in node.names:
                    if a.name in LIVE_PURE:
                        out.setdefault(a.name, set()).add("*")
        elif isinstance(node, ast.Import):
            for a in node.names:
                parts = a.name.split(".")
                if parts[0] == "pickplace" and len(parts) > 1 and parts[1] in LIVE_PURE:
                    out.setdefault(parts[1], set()).add("*")
    return out


def _live_module(name: str) -> Path | None:
    path = LIVE_PACKAGE / f"{name}.py"
    return path if path.is_file() else None


def scan() -> ScanResult:
    entry: set[str] = set()
    impure: list[str] = []
    for path in sorted(OWN_PACKAGE.glob("*.py")) + list(LIVE_SCRIPTS):
        live = _imports(path)[0]
        for mod, names in _pure_imports(path).items():
            extra = sorted(names - LIVE_PURE[mod])
            impure += [f"{path.stem}: {mod}.{n}" for n in extra]
            if not extra:
                live.discard(mod)
        entry |= live
    reached, todo = set(), sorted(entry)
    while todo:
        name = todo.pop()
        if name in reached or _live_module(name) is None:
            continue
        reached.add(name)
        todo.extend(sorted(_imports(_live_module(name))[0] - reached))
    bypasses = sorted(n for n in reached - WRAPPED if _imports(_live_module(n))[1] & SIM_MODULES)
    bypasses += [str(s.relative_to(LIVE_PROJECT)) for s in LIVE_SCRIPTS if _imports(s)[1] & SIM_MODULES]
    own = sorted(p.stem for p in OWN_PACKAGE.glob("*.py")
                 if p.stem not in OWN_ALLOWED and _imports(p)[1] & SIM_MODULES)
    return ScanResult(tuple(sorted(reached)), tuple(bypasses), tuple(own + impure))
