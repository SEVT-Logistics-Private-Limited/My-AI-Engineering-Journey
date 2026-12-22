"""One word for the step at which a run stopped, and the exceptions that stop it."""

from __future__ import annotations

LABELS = ("plan", "navigation", "alignment", "perception", "grasp", "carry", "place", "limit")


class Stop(Exception):
    """A safe stop: the robot holds still and says why. ``label`` is one of ``LABELS``."""

    def __init__(self, label: str, reason: str):
        if label not in LABELS:
            raise ValueError(f"unknown label {label!r}")
        super().__init__(f"{label}: {reason}")
        self.label, self.reason = label, reason


class Trouble(Exception):
    """Something went wrong inside a movement. The skill that asked for it adds the label: see ``robot.labelled``."""


class Touched(Trouble):
    """The robot touched something it must not."""


class Lost(Trouble):
    """The block is no longer between the fingers."""


class CannotMove(Trouble):
    """No safe way for the arm to do what was asked. Raised before anything moves."""
