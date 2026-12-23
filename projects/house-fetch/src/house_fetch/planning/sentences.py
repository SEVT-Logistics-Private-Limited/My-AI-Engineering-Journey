"""Held-out sentences for the joint gates J2 and J3, drawn from the agreed grammar with a key.

``fetches(key)``: 100 sentences for each of the 12 pairs (4 object names x 3 rooms). ``refusals(key)``: 24 for each of
six kinds. The key is the planner's frozen release commit, so nobody can have tuned on them; anyone can draw the same
set again from the key, and ``digest`` fingerprints it. The expected answer comes from how a sentence is built, never
from running a planner. The idea is from ``pickplace_abcd/planning/wordings.py`` at a2a03a3.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass

from .spec import SPEC

PER_PAIR, PER_KIND = 100, 24
OBJECTS = ("RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK", "ANY_BLOCK")
ROOMS = ("KITCHEN", "BEDROOM_1", "BEDROOM_2")
MAX_LENGTH = 200

ROOM_WORDS = {
    "KITCHEN": ("the kitchen", "the kitchen", "the kitchen", "KITCHEN", "the Kitchen"),
    "BEDROOM_1": ("bedroom 1", "bedroom one", "bedroom no 1", "bedroom number 1", "bedroom number one", "BEDROOM_1", "bedroom-1",
                  "the first bedroom", "the master bedroom", "the main bedroom", "Bedroom 1"),
    "BEDROOM_2": ("bedroom 2", "bedroom two", "bedroom no 2", "bedroom number 2", "bedroom number two", "BEDROOM_2", "bedroom-2",
                  "the second bedroom", "Bedroom 2"),
}
GET = ("bring", "fetch", "get", "collect", "grab", "take", "pick up", "pick")
GO = ("go to", "drive to", "move to", "head to", "walk to", "go over to", "run to")
HOME = ("the hall", "the living room", "the drop table")
OPEN = ("", "", "", "please ", "now ", "robot, ", "OK, ", "hey robot, ")
OPEN_VERB = (*OPEN, "could you ", "can you ", "I want you to ", "would you ")        # only before a verb
CLOSE = ("", "", "", " please", " now", ".", "?", "!", " for me", ", thanks", " quickly", " when you can")


@dataclass(frozen=True)
class Sentence:
    instruction: str
    kind: str                           # "fetch" or the kind of refusal
    object: str = ""
    room: str = ""
    code: str = ""                      # expected error code of a refusal


def plain(text: str) -> str:
    """For comparing sentences: case, punctuation and spacing do not matter."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def shared() -> set[str]:
    cases = (json.loads(x) for x in (SPEC / "plan_cases_v3.jsonl").read_text(encoding="utf-8").splitlines())
    return {plain(c["request"].get("instruction", "")) for c in cases}


def _object(rng: random.Random, name: str) -> str:
    noun = rng.choice(("block", "cube"))
    if name == "ANY_BLOCK":
        return rng.choice((f"the {noun}", f"a {noun}", f"that {noun}", "the item", "the object", f"this {noun}", f"whatever {noun} you find"))
    return rng.choice(("the ", "the ", "a ", "that ", "")) + name.split("_")[0].lower() + " " + noun


def _wrap(rng: random.Random, text: str) -> str:
    verb = text.startswith((*GET, *GO, "put", "carry", "find"))
    out = rng.choice(OPEN_VERB if verb else OPEN) + text + rng.choice(CLOSE)
    style = rng.random()
    return out.upper() if style < 0.06 else out[0].upper() + out[1:] if style < 0.5 else out


def _fetch(rng: random.Random, obj: str, room: str) -> str:
    o, r, get, go, home = _object(rng, obj), rng.choice(ROOM_WORDS[room]), rng.choice(GET), rng.choice(GO), rng.choice(HOME)
    carry = rng.choice(("bring it to", "take it to", "put it on" if "table" in home else "bring it to", "carry it to"))
    return rng.choice((
        f"{get} {o} from {r}", f"{get} {o} from {r}", f"{get} me {o} from {r}" if get in ("bring", "fetch", "get", "grab") else f"{get} {o} from {r}",
        f"{get} {o} in {r}", f"{get} {o} that is in {r}", f"{go} {r} and {get} {o}", f"{go} {r}, {get} {o} and come back",
        f"{go} {r}, {get} {o} and {carry} {home}", f"{get} {o} from {r} and {carry} {home}", f"from {r}, {get} {o}",
        f"{get} {o} from {r} to {home}", f"I need {o} from {r}", f"{o} from {r}", f"there is {o} in {r}, {get} it",
        f"{go} {r} and return to {home} with {o}"))


def _other_room(rng: random.Random, room: str) -> str:
    return rng.choice([r for r in ROOMS if r != room])


def _refusal(rng: random.Random, kind: str) -> tuple[str, str]:
    o, get = _object(rng, rng.choice(OBJECTS)), rng.choice(GET)
    room = rng.choice(ROOMS)
    r = rng.choice(ROOM_WORDS[room])
    if kind == "no room":
        return rng.choice((f"{get} {o}", f"{get} {o} and bring it to {rng.choice(HOME)}", f"I need {o}", f"{get} {o} and put it on the drop table",
                           f"find and {get} {o}", f"{get} me {o}", f"where is {o}, {get} it")), "INVALID_REQUEST"
    if kind == "which bedroom":
        b = rng.choice(("the bedroom", "bedroom", "a bedroom", "the bed room", "my bedroom"))
        return rng.choice((f"{get} {o} from {b}", f"{rng.choice(GO)} {b} and {get} {o}", f"{get} {o} in {b}",
                           f"from {b}, {get} {o}", f"{get} {o} from {b} and bring it to {rng.choice(HOME)}")), "INVALID_REQUEST"
    if kind == "two rooms or blocks":
        r2 = rng.choice(ROOM_WORDS[_other_room(rng, room)])
        c1, c2 = rng.sample(("red", "blue", "green"), 2)
        return rng.choice((f"{get} {o} from {r} and {r2}", f"{get} {o} from {r} or {r2}", f"{rng.choice(GO)} {r} and {r2} and {get} {o}",
                           f"{get} the {c1} block and the {c2} block from {r}", f"{get} all the blocks from {r}", f"{get} both cubes from {r}",
                           f"{get} two blocks from {r}", f"{get} the {c1} cube or the {c2} cube from {r}")), "INVALID_REQUEST"
    if kind == "other object or colour":
        thing = rng.choice(("the ball", "a cup", "the mug", "my phone", "the bottle", "the yellow block", "the purple cube", "an orange block",
                            "the white cube", "a book", "my keys", "the black block", "the remote", "a glass of water"))
        return rng.choice((f"{get} {thing} from {r}", f"{rng.choice(GO)} {r} and {get} {thing}", f"{get} {thing} in {r}", f"from {r}, {get} {thing}",
                           f"I need {thing} from {r}")), "UNSUPPORTED_OBJECT"
    if kind == "unknown room":
        # Not "bedroom three": the spec's rows 3 and 7 and the reference planner disagree about it (docs/failures.md, H1).
        u = rng.choice(("the bathroom", "the balcony", "the garage", "bedroom 3", "bedroom 7", "bedroom 4", "the utility", "the toilet",
                        "the dining room", "the store room", "the terrace", "the garden", "the office", "the guest room", "bedroom number 5"))
        return rng.choice((f"{get} {o} from {u}", f"{rng.choice(GO)} {u} and {get} {o}", f"{get} {o} in {u}", f"from {u}, {get} {o}",
                           f"{get} {o} from {u} and bring it to {rng.choice(HOME)}")), "INVALID_LOCATION"
    assert kind == "wrong destination", kind
    r2 = rng.choice(ROOM_WORDS[_other_room(rng, room)])
    return rng.choice((f"{get} {o} from {r} to {r2}", f"{get} {o} from {r} and take it to {r2}", f"{get} {o} from {r} and put it in {r2}",
                       f"put {o} in {r}", f"take {o} to {r}", f"{get} {o} from {r} and leave it in {r2}", f"carry {o} from {r} into {r2}")), "PLAN_NOT_POSSIBLE"


KINDS = ("no room", "which bedroom", "two rooms or blocks", "other object or colour", "unknown room", "wrong destination")


def _draw(rng: random.Random, make: Callable[[], Sentence], used: set[str], n: int) -> list[Sentence]:
    out: list[Sentence] = []
    for _ in range(400 * n):
        s = make()
        if len(s.instruction) <= MAX_LENGTH and plain(s.instruction) not in used:
            used.add(plain(s.instruction))
            out.append(s)
            if len(out) == n:
                return out
    raise ValueError("the grammar has too few new sentences for this many draws")


def fetches(key: str, per_pair: int = PER_PAIR, exclude: Iterable[str] = ()) -> list[Sentence]:
    used = shared() | {plain(x) for x in exclude}
    out = []
    for obj in OBJECTS:
        for room in ROOMS:
            rng = random.Random(f"{key}/{obj}/{room}")
            out += _draw(rng, lambda o=obj, r=room, g=rng: Sentence(_wrap(g, _fetch(g, o, r)), "fetch", o, r), used, per_pair)
    return out


def refusals(key: str, per_kind: int = PER_KIND, exclude: Iterable[str] = ()) -> list[Sentence]:
    used = shared() | {plain(x) for x in exclude}
    out = []
    for kind in KINDS:
        rng = random.Random(f"{key}/{kind}")

        def make(k: str = kind, g: random.Random = rng) -> Sentence:
            text, code = _refusal(g, k)
            return Sentence(_wrap(g, text), k, code=code)
        out += _draw(rng, make, used, per_kind)
    return out


def digest(sentences: Iterable[Sentence]) -> str:
    """A fingerprint of the set, for the gate report."""
    return hashlib.sha256(json.dumps([asdict(s) for s in sentences]).encode()).hexdigest()[:16]
