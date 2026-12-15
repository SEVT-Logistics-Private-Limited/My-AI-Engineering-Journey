"""The rule planner: exact phrases to a Plan Spec v2 request, and the v2 planning rules.

Two parts, used together offline and as the fallback when the planner service is down or slow:

* ``parse_instruction``: the robot's own reading of a typed instruction. Exact phrases only (``"move the block
  from A to C"``, ``"put it at station d"``, ``"to the back-left station"``, ``"to the blue station"``): a station
  is named by its letter, its ``STATION_X`` name, its corner or its colour. Anything it cannot read is refused,
  never guessed. The v2 request's ``destination_station`` is filled from it (the planner treats that field as
  authoritative). In an instruction-only request (Phase 9, v2.1: no ``destination_station``) the planner reads
  the instruction instead, and ``plan`` does the same with this reading, as the planner side's reference does.
* ``plan``: the planning rules of Plan Spec v2 (sections 5-9), checked in the same order as the planner side's
  reference implementation, so both give the same answer (and the same error code) for every shared case.
  ``tests/test_planning_rules.py`` holds the two to the 60 shared cases.

Neither part touches the robot: both are pure functions of their input.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .spec import (
    MIN_CONFIDENCE,
    OBJECT_TYPE,
    SPEC_VERSION,
    STATIONS,
    ContractError,
    check_request,
)

CONFIDENCE = 1.0          # a rule either matches exactly or refuses; it has no uncertainty to report
assert CONFIDENCE >= MIN_CONFIDENCE

# How a person may name a station: letter, name, corner (seen from the robot facing the front) and colour.
CORNERS = {("front", "left"): "STATION_A", ("back", "left"): "STATION_B", ("back", "right"): "STATION_C",
           ("front", "right"): "STATION_D", ("rear", "left"): "STATION_B", ("rear", "right"): "STATION_C"}
COLOURS = {"green": "STATION_A", "blue": "STATION_B", "purple": "STATION_C", "violet": "STATION_C",
           "yellow": "STATION_D"}
OBJECT_NOUNS = frozenset({"block", "cube", "brick", "red_block", "it"})
OTHER_OBJECTS = frozenset({"ball", "sphere", "cylinder", "box", "bottle", "cup", "blue_block",
                           "green_block", "yellow_block", "purple_block"})
STATION_NOUNS = frozenset({"station", "zone", "area", "spot", "pad", "corner", "side", "place"})
TO_WORDS = frozenset({"to", "into", "onto", "at", "in", "on", "toward", "towards"})
FROM_WORDS = frozenset({"from", "off"})
LIST_WORDS = frozenset({"and", "or", "then"})      # "to A and B": a second station (an upper-case letter only)
MAX_INSTRUCTION_CHARS = 1000          # the request schema's limit

_TOKEN = re.compile(r"[A-Za-z]+(?:_[A-Za-z0-9]+)*|[0-9]+")


class Refused(Exception):
    """The instruction or request cannot be planned: ``code`` is one of the four v2 error codes."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


@dataclass(frozen=True)
class Parsed:
    destination: str
    source: str | None = None          # "from X": checked against where the cameras see the block


def _station_at(words: list[str], i: int, capitals: frozenset[int] = frozenset()) -> tuple[str | None, int]:
    """The station named at ``words[i]`` (and how many words it takes), or (None, 0). ``capitals``: the indices
    of words written as one upper-case letter (so "and A" is a station, "and a" is not)."""
    w = words[i]
    nxt = words[i + 1] if i + 1 < len(words) else ""
    if re.fullmatch(r"station_[a-z]", w):
        name = w.upper()
        if name not in STATIONS:
            raise Refused("INVALID_STATION", f"there is no {name}; the stations are A, B, C and D")
        return name, 1
    if w == "station" and re.fullmatch(r"[a-z]", nxt):
        name = f"STATION_{nxt.upper()}"
        if name not in STATIONS:
            raise Refused("INVALID_STATION", f"there is no station {nxt.upper()}; the stations are A, B, C and D")
        return name, 2
    if (w, nxt) in CORNERS:
        return CORNERS[(w, nxt)], 2
    if w in COLOURS and nxt in STATION_NOUNS:
        return COLOURS[w], 2
    if re.fullmatch(r"[a-d]", w) and (i == 0 or words[i - 1] in TO_WORDS | FROM_WORDS | {"the"}
                                      or (i in capitals and words[i - 1] in LIST_WORDS)):
        if w == "a" and i > 0 and words[i - 1] == "the":
            return None, 0
        return f"STATION_{w.upper()}", 1
    return None, 0


def parse_instruction(text: str) -> Parsed:
    """The destination (and an optional source) an instruction names, or ``Refused``."""
    if not isinstance(text, str) or not text.strip():
        raise Refused("INVALID_REQUEST", "the instruction is empty")
    if len(text) > MAX_INSTRUCTION_CHARS:
        raise Refused("INVALID_REQUEST", f"the instruction is longer than {MAX_INSTRUCTION_CHARS} characters")
    tokens = _TOKEN.findall(text.replace("-", " "))
    words = [t.lower() for t in tokens]
    capitals = frozenset(k for k, t in enumerate(tokens) if len(t) == 1 and t.isupper())
    other = sorted(set(words) & OTHER_OBJECTS)
    if other:
        raise Refused("UNSUPPORTED_OBJECT", f"only the red block can be moved, not {other[0].replace('_', ' ')}")
    for i, w in enumerate(words):
        if w in {"blue", "green", "yellow", "purple", "violet", "orange", "black", "white"} and \
                i + 1 < len(words) and words[i + 1] in {"block", "cube", "brick"}:
            raise Refused("UNSUPPORTED_OBJECT", f"only the red block can be moved, not a {w} {words[i + 1]}")

    mentions: list[tuple[int, str]] = []
    i = 0
    while i < len(words):
        name, n = _station_at(words, i, capitals)
        if name:
            mentions.append((i, name))
            i += n
        else:
            i += 1
    if not mentions:
        raise Refused("INVALID_REQUEST", "no destination station named (say A, B, C or D)")

    def preceded_by(idx: int, group: frozenset[str]) -> bool:
        before = [w for w in words[max(0, idx - 3):idx] if w not in {"the", "station"}]
        return bool(before) and before[-1] in group

    sources = [name for idx, name in mentions if preceded_by(idx, FROM_WORDS)]
    dests = [name for idx, name in mentions if not preceded_by(idx, FROM_WORDS)]
    if len(sources) > 1 or len(set(dests)) != 1:
        raise Refused("INVALID_REQUEST", "the instruction names " + (
            "no destination" if not dests else f"{len(set(dests))} destinations" if len(set(dests)) > 1
            else f"{len(sources)} sources") + "; say e.g. 'move the block from A to C'")
    source = sources[0] if sources else None
    return Parsed(dests[0], source)


def build_request(instruction: str, scene: dict, destination: str | None, object_id: str | None = None) -> dict:
    """A v2 request, checked against the request schema before it leaves the robot. ``destination`` None: an
    instruction-only request (v2.1), the planner reads the destination from the instruction."""
    req = {"spec_version": SPEC_VERSION, "instruction": instruction, "scene": scene}
    if destination is not None:
        req["destination_station"] = destination
    if object_id is not None:
        req["object_id"] = object_id
    try:
        check_request(req)
    except ContractError as exc:
        raise Refused("INVALID_REQUEST", str(exc)) from None
    return req


# ---------------------------------------------------------------- the v2 planning rules
def _check_scene(scene: dict) -> dict[str, str]:
    """Spec section 5, in the reference implementation's order. Returns object id -> station."""
    names = []
    for st in scene["stations"]:
        if st["name"] not in STATIONS:
            raise Refused("INVALID_STATION", f"unknown station {st['name']!r}")
        if len(st["occupant_ids"]) != len(set(st["occupant_ids"])):
            raise Refused("INVALID_REQUEST", f"duplicate occupant id at {st['name']}")
        names.append(st["name"])
    if len(names) != 4 or set(names) != set(STATIONS):
        raise Refused("INVALID_REQUEST", "the scene must list each of the four stations exactly once")
    for obj in scene["objects"]:
        if obj["current_station"] not in STATIONS:
            raise Refused("INVALID_STATION", f"object {obj['id']} is at unknown station {obj['current_station']!r}")
    ids = [obj["id"] for obj in scene["objects"]]
    if len(ids) != len(set(ids)):
        raise Refused("INVALID_REQUEST", "object ids are not unique")
    where = {obj["id"]: obj["current_station"] for obj in scene["objects"]}
    listed: Counter[str] = Counter()
    for st in scene["stations"]:
        for oid in st["occupant_ids"]:
            if oid not in where:
                raise Refused("INVALID_REQUEST", f"{st['name']} lists unknown object {oid}")
            if where[oid] != st["name"]:
                raise Refused("INVALID_REQUEST", f"object {oid} is at {where[oid]} but listed at {st['name']}")
            listed[oid] += 1
    for oid in where:
        if listed[oid] != 1:
            raise Refused("INVALID_REQUEST", f"object {oid} must be listed at exactly one station")
    return where


def _select(scene: dict, object_id: str | None) -> dict:
    objects = scene["objects"]
    if object_id is not None:
        found = [o for o in objects if o["id"] == object_id]
        if len(found) != 1:
            raise Refused("PLAN_NOT_POSSIBLE", f"object {object_id} is not in the scene")
        if found[0]["type"] != OBJECT_TYPE:
            raise Refused("UNSUPPORTED_OBJECT", f"object type {found[0]['type']} is not supported")
        return found[0]
    red = [o for o in objects if o["type"] == OBJECT_TYPE]
    if not red:
        raise Refused("PLAN_NOT_POSSIBLE", "there is no red block in the scene")
    if len(red) > 1:
        raise Refused("PLAN_NOT_POSSIBLE", "there are several red blocks; the request must give object_id")
    return red[0]


def create_plan(request: dict) -> dict:
    """The v2 plan for ``request``, or ``Refused``."""
    try:
        check_request(request)
    except ContractError as exc:
        raise Refused("INVALID_REQUEST", str(exc)) from None
    scene, dest, named_source = request["scene"], request.get("destination_station"), None
    if dest is None:                    # instruction-only (v2.1): read it, before the scene (the reference's order)
        parsed = parse_instruction(request["instruction"])
        dest, named_source = parsed.destination, parsed.source
    _check_scene(scene)
    obj = _select(scene, request.get("object_id"))
    if named_source is not None and named_source != obj["current_station"]:
        raise Refused("PLAN_NOT_POSSIBLE", f"the instruction says from {named_source}, but {obj['id']} is at "
                                           f"{obj['current_station']}")
    if dest not in STATIONS:
        raise Refused("INVALID_STATION", f"unknown destination station {dest!r}")
    source = obj["current_station"]
    if source == dest:
        raise Refused("PLAN_NOT_POSSIBLE", f"the block is already at {dest}")
    stations = {s["name"]: s for s in scene["stations"]}
    if not stations[source]["reachable"]:
        raise Refused("PLAN_NOT_POSSIBLE", f"source station {source} is unreachable")
    if not stations[dest]["reachable"]:
        raise Refused("PLAN_NOT_POSSIBLE", f"destination station {dest} is unreachable")
    if stations[dest]["occupant_ids"]:
        raise Refused("PLAN_NOT_POSSIBLE", f"destination station {dest} is occupied")
    oid = obj["id"]
    return {"spec_version": SPEC_VERSION,
            "steps": [{"action": "FIND", "object": OBJECT_TYPE, "object_id": oid},
                      {"action": "PICK", "object": OBJECT_TYPE, "object_id": oid},
                      {"action": "PLACE", "station": dest},
                      {"action": "END"}],
            "confidence": CONFIDENCE}


def plan(request: dict) -> dict:
    """The planner's answer as a v2 body: a plan, or ``{"spec_version": "2", "error": {...}}``."""
    try:
        return create_plan(request)
    except Refused as exc:
        return error_body(exc.code, exc.message)


def error_body(code: str, message: str) -> dict:
    return {"spec_version": SPEC_VERSION, "error": {"code": code, "message": message}}


__all__ = ["CONFIDENCE", "Parsed", "Refused", "build_request", "create_plan", "error_body", "parse_instruction",
           "plan"]
