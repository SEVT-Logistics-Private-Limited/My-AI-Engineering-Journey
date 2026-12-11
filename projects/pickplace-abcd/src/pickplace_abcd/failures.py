"""Failure labels for pickplace-abcd (plan decision D6). Every run ends as success, recovered or a labelled stop."""

from __future__ import annotations

from enum import Enum


class Stage(str, Enum):
    PLAN = "plan"                # the plan is invalid, or a runtime refusal (block not at X, already at Y)
    PERCEPTION = "perception"    # the block was not seen where it should be
    TURN = "turn"                # turning to the pick station failed (contact, did not arrive)
    GRASP = "grasp"              # the pick did not end with the block held and lifted
    TRANSIT = "transit"          # the swing lost the block, or ended outside the place skill's start range
    LIMIT = "limit"              # a joint came within the safety margin of its limit
    PLACE = "place"              # the block is not at rest, upright, inside the target zone

    def __str__(self) -> str:
        return self.value
