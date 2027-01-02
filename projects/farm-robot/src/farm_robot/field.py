"""Where everything in the field is: plants, lanes, floor markers and the robot's start place.

The layout comes from the settings in ``config/`` or from Farmora's map. Both take the same way through ``Field.from_map``, and
``to_ground`` is the only place where Farmora's directions become the simulator's.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from house_fetch.house import Marker

CONFIG = Path(__file__).resolve().parents[2] / "config" / "field_okra_f2.yaml"
NUMBERS = 50                            # so many different floor markers exist; then they repeat
NEXT_LANE = 7                           # each lane starts this many numbers later: the same number is then never near


class BadField(ValueError):
    """The field cannot be built like this. Says everything that is wrong, not only the first thing."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Plant:
    code: str
    row: int
    no: int                             # in its row, from 1
    x: float
    y: float


def to_ground(x_m: float, y_m: float) -> tuple[float, float]:
    """From Farmora's map to the ground of the simulation. In both, x runs along the rows. In Farmora row 2 lies to the right of
    row 1, and y grows to the right; in the simulation it grows to the left."""
    return float(x_m), -float(y_m)


@dataclass(frozen=True)
class Field:
    name: str
    population: int
    generation: int
    rows: int
    per_row: int
    row_spacing: float
    plant_spacing: float
    plants: tuple[Plant, ...]           # row by row
    markers: tuple[Marker, ...]
    settings: dict[str, Any]

    @classmethod
    def load(cls, path: str | Path = CONFIG, **layout: float) -> Field:
        """The field of the settings. ``layout`` changes single numbers, for example ``rows=20``."""
        settings = yaml.safe_load(Path(path).read_text())
        settings["layout"] |= layout
        a = settings["layout"]
        plants = [{"plant_code": f"POP{a['population']}-R{r}-P{p}", "row_no": r, "plant_no": p,
                   "x_m": (p - 1) * a["plant_spacing_cm"] / 100, "y_m": (r - 1) * a["row_spacing_cm"] / 100}
                  for r in range(1, a["rows"] + 1) for p in range(1, a["plants_per_row"] + 1)]
        return cls.from_map({"population": a | {"id": a["population"], "name": settings["name"]}, "plants": plants}, settings)

    @classmethod
    def from_map(cls, answer: dict[str, Any], settings: dict[str, Any] | None = None) -> Field:
        """The field as Farmora's map describes it. Everything the map does not say comes from the settings."""
        settings = settings or yaml.safe_load(CONFIG.read_text())
        a = answer["population"]
        problems = [f"the map has no {k}" for k in ("row_spacing_cm", "plant_spacing_cm") if not a.get(k)]
        problems += [f"{p['plant_code']} has no place on the map" for p in answer["plants"] if "x_m" not in p or "y_m" not in p]
        if problems:
            raise BadField(problems)
        plants = tuple(sorted((Plant(p["plant_code"], p["row_no"], p["plant_no"], *to_ground(p["x_m"], p["y_m"]))
                               for p in answer["plants"]), key=lambda p: (p.row, p.no)))
        field = cls(a["name"], a["id"], settings["generation"], a["rows"], a["plants_per_row"], a["row_spacing_cm"] / 100,
                    a["plant_spacing_cm"] / 100, plants, (), settings)
        problems = field._problems()
        if problems:
            raise BadField(problems)
        object.__setattr__(field, "markers", field._markers())
        return field

    def _problems(self) -> list[str]:
        out = [f"{n} plants have the code {c}" for c, n in Counter(p.code for p in self.plants).items() if n > 1]
        have, want = Counter((p.row, p.no) for p in self.plants), [(r, p) for r in range(1, self.rows + 1)
                                                                   for p in range(1, self.per_row + 1)]
        out += [f"row {r}, plant {p} is missing" for r, p in want if (r, p) not in have]
        out += [f"row {r}, plant {p} is not in a field of {self.rows} x {self.per_row}" for r, p in have.keys() - set(want)]
        for p in self.plants:
            x, y = to_ground((p.no - 1) * self.plant_spacing, (p.row - 1) * self.row_spacing)
            if math.hypot(p.x - x, p.y - y) > 0.001:
                out.append(f"{p.code} is not where its row and number say")
        return out

    def _markers(self) -> tuple[Marker, ...]:
        s = self.settings["markers"]
        whole = self.length + 2 * s["before"]
        parts = math.ceil(whole / s["every"] - 1e-9)
        return tuple(Marker((i + NEXT_LANE * (lane - 1)) % NUMBERS, f"lane {lane}, marker {i + 1}", i * whole / parts - s["before"],
                            self.lane_y(lane), 0.0) for lane in range(1, self.rows + 1) for i in range(parts + 1))

    # -- questions ---------------------------------------------------------------------------------------------------

    @property
    def length(self) -> float:
        """From the first to the last plant of a row."""
        return (self.per_row - 1) * self.plant_spacing

    def lane_y(self, row: int) -> float:
        """The middle of the lane from which this row is photographed: half a row spacing beside it, towards the next row."""
        return to_ground(0, (row - 0.5) * self.row_spacing)[1]

    @property
    def home(self) -> tuple[float, float, float]:
        return -float(self.settings["home_before"]), self.lane_y(1), 0.0

    @property
    def ground(self) -> tuple[float, float, float, float]:
        """x0, y0, x1, y1: the plants and the free ground around them."""
        g = self.settings["ground"]
        return -g["ends"], -(self.rows - 1) * self.row_spacing - g["beside"], self.length + g["ends"], g["beside"]

    @property
    def room(self) -> float:
        """Free ground between the leaves on both sides of a lane."""
        return self.row_spacing - 2 * self.settings["plant"]["leaf_reach"]
