"""Which lanes the robot drives, in which direction, and in which order it comes to the plants. Only the robot decides this order;
Farmora's own walking order may be another one (docs/design.md, D9)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .field import Field, Plant


@dataclass(frozen=True)
class Leg:
    """One lane, driven from one end to the other. ``way``: +1 along x, -1 back. ``plants`` in the order the robot passes them."""

    row: int
    way: int
    plants: tuple[Plant, ...] = ()

    @property
    def side(self) -> str:
        """On which side of the robot the plants of this lane are."""
        return "left" if self.way > 0 else "right"

    def end(self, field: Field, beyond: float, far: bool) -> float:
        """x of the point this far outside the plants, at the end where the robot goes in, or at the ``far`` one."""
        return field.length + beyond if (self.way > 0) == far else -beyond


def route(field: Field, codes: Iterable[str] | None = None) -> list[Leg]:
    """The lanes to drive for these plants (all if None), from home and back home. Rows without work are left out. The robot always
    goes in at the end where it is, drives through and does not turn between plants. If it ends at the far side, it comes back
    through its last lane."""
    wanted = {p.code for p in field.plants} if codes is None else set(codes)
    if unknown := wanted - {p.code for p in field.plants}:
        raise ValueError(f"not in this field: {', '.join(sorted(unknown))}")
    legs: list[Leg] = []
    for row in range(1, field.rows + 1):
        if plants := [p for p in field.plants if p.row == row and p.code in wanted]:
            way = -1 if len(legs) % 2 else 1
            legs.append(Leg(row, way, tuple(sorted(plants, key=lambda p: way * p.x))))
    if len(legs) % 2:
        legs.append(Leg(legs[-1].row, -1))
    return legs
