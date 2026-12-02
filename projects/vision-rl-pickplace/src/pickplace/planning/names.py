"""How scene names read to a person: ``RED_BLOCK`` -> "the red block"."""

from __future__ import annotations


def spoken(name: str) -> str:
    """``RED_BLOCK`` -> ``red block`` (no article: callers add "the" or "a")."""
    return name.lower().replace("_", " ")


def the(name: str) -> str:
    return f"the {spoken(name)}"


__all__ = ["spoken", "the"]
