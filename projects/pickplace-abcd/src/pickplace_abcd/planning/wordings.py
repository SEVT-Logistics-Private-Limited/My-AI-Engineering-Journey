"""Phase 9 test sentences: held-out wordings for the 12 moves, and refusals, drawn from the agreed phrase grammar.

``moves(key)`` gives ``PER_PAIR`` (100) different sentences for each of the 12 ordered pairs (start a, destination
b): 1,200 in all. ``refusals(key)`` gives ``PER_REFUSAL`` sentences in each of six refusal categories, each with
the start station and the v2 error code the planner must answer.

**Held out.** The grammar (the ways to name a station, in Plan Spec v2.1's "Reading the instruction") is public:
both sides build to it. The sentences are not fixed in advance: they are drawn from the grammar with a random
generator seeded by ``key``. For the gate the key is the planner side's frozen release commit, so no sentence can
be known, or tuned on, before that release is frozen; anyone can regenerate the same set from the key, and
``digest`` fingerprints it. Sentences in ``exclude`` (the planner side's own development cases) are never drawn.

**In grammar.** Every sentence is checked against the robot's rule reading (``rules.parse_instruction``, the same
phrase rules the planner side adopts): a move must read as destination b (with "from a", if said), a refusal must
give its error code. A draw that does not is a bug in this module, so it raises instead of being skipped.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from itertools import permutations

from .rules import Refused, parse_instruction
from .spec import STATIONS

PER_PAIR = 100
PER_REFUSAL = 24        # per category: 6 for each start station
MAX_TRIES = 200         # draws per sentence before giving up (the grammar has far more sentences than needed)

LETTER = {s: s[-1] for s in STATIONS}
CORNER = {"STATION_A": ("front", "left"), "STATION_B": ("back", "left"), "STATION_C": ("back", "right"),
          "STATION_D": ("front", "right")}
COLOURS = {"STATION_A": ("green",), "STATION_B": ("blue",), "STATION_C": ("purple", "violet"),
           "STATION_D": ("yellow",)}
PLACE_NOUNS = ("station", "zone", "area", "spot", "pad", "corner", "side", "place")
TO_WORDS = ("to", "into", "onto", "to", "over to", "towards", "toward")
AT_WORDS = ("in", "on", "at", "into", "onto")
OBJECTS = ("the block", "the red block", "the cube", "the red cube", "the brick", "it", "RED_BLOCK_01",
           "the red brick")
MOVE_VERBS = ("move", "take", "carry", "bring", "shift", "transfer", "slide", "send")
PUT_VERBS = ("put", "place", "set", "drop", "leave", "lay")
OPENERS = ("", "", "", "please ", "could you ", "can you ", "now ", "robot, ", "OK, ", "go and ", "I want you to ",
           "would you ")
CLOSERS = ("", "", "", " please", " now", ".", "?", " for me", ", thanks", " carefully", " next")


@dataclass(frozen=True)
class Sentence:
    instruction: str
    start: str                   # where the block is when the sentence is given
    expect: str                  # a station (the destination) or a v2 error code
    category: str                # "move" or a refusal category
    naming: str                  # how the destination is named (letter, station, name, corner, colour) or "-"


# ------------------------------------------------------------------ naming a station
def name_station(rng: random.Random, s: str) -> tuple[str, str]:
    """(a way to name station s, which way). The letter alone follows a preposition, so callers add one."""
    kind = rng.choice(("letter", "station", "name", "corner", "colour"))
    if kind == "letter":
        return LETTER[s], kind
    if kind == "station":
        return rng.choice(("station ", "Station ")) + rng.choice((LETTER[s], LETTER[s].lower())), kind
    if kind == "name":
        return s, kind
    if kind == "corner":
        fb, lr = CORNER[s]
        if fb == "back" and rng.random() < 0.25:
            fb = "rear"
        joint = rng.choice((" ", "-"))
        return "the " + fb + joint + lr + rng.choice(("", "", " corner", " station", " side", " spot")), kind
    return "the " + rng.choice(COLOURS[s]) + " " + rng.choice(PLACE_NOUNS), kind


def _to(rng: random.Random, put: bool) -> str:
    return rng.choice(AT_WORDS if put else TO_WORDS)


def _move(rng: random.Random, a: str, b: str) -> tuple[str, str]:
    dest, naming = name_station(rng, b)
    obj = rng.choice(OBJECTS)
    source = ""
    if rng.random() < 0.3:
        src, _ = name_station(rng, a)
        source = f" {rng.choice(('from', 'off'))} {src}"
    shape = rng.randrange(4)
    if shape == 0:
        core = f"{rng.choice(MOVE_VERBS)} {obj}{source} {_to(rng, False)} {dest}"
    elif shape == 1:
        core = f"{rng.choice(PUT_VERBS)} {obj}{source} {_to(rng, True)} {dest}"
    elif shape == 2:
        pick = "pick it up" if obj == "it" else f"pick up {obj}"
        core = f"{pick}{source} and {rng.choice(PUT_VERBS)} it {_to(rng, True)} {dest}"
    else:
        core = f"get {obj}{source} {_to(rng, False)} {dest}"
    opener, closer = rng.choice(OPENERS), rng.choice(CLOSERS)
    if opener.strip() == closer.strip():            # not "now ... now"
        closer = ""
    text = opener + core + closer
    return text[0].upper() + text[1:] if rng.random() < 0.5 else text, naming


# ------------------------------------------------------------------ refusals
def _refusal(rng: random.Random, category: str, a: str) -> tuple[str, str]:
    others = [s for s in STATIONS if s != a]
    obj = rng.choice(OBJECTS)
    verb = rng.choice(MOVE_VERBS)
    if category == "wrong_from":             # "from X" where the block is not
        x, b = rng.sample(others, 2)
        src, _ = name_station(rng, x)
        dest, _ = name_station(rng, b)
        return f"{verb} {obj} from {src} {_to(rng, False)} {dest}", "PLAN_NOT_POSSIBLE"
    if category == "already_there":         # the destination is where the block is
        dest, _ = name_station(rng, a)
        return f"{verb} {obj} {_to(rng, False)} {dest}", "PLAN_NOT_POSSIBLE"
    if category == "two_destinations":      # an upper-case second letter after and / or / then
        b, c = rng.sample(others, 2)
        dest, _ = name_station(rng, b)
        return (f"{verb} {obj} {_to(rng, False)} {dest} {rng.choice(('and', 'or', 'then'))} {LETTER[c]}",
                "INVALID_REQUEST")
    if category == "no_destination":
        return rng.choice((f"{verb} {obj}", f"{verb} {obj} over there", f"{verb} {obj} somewhere else",
                           f"{verb} {obj} a little", f"pick up {obj}" if obj != "it" else "pick it up", f"{verb} {obj} to the other station",
                           f"{verb} {obj} back", f"{verb} {obj} to the middle")), "INVALID_REQUEST"
    if category == "unknown_station":
        bad = rng.choice("EFGHXYZ")
        where = rng.choice((f"station {bad}", f"station {bad.lower()}", f"STATION_{bad}"))
        return f"{verb} {obj} {_to(rng, False)} {where}", "INVALID_STATION"
    if category == "other_object":
        thing = rng.choice(("the ball", "the blue block", "the green cube", "the yellow brick", "the cup",
                            "the bottle", "the cylinder", "the box", "the purple block", "the sphere"))
        dest, _ = name_station(rng, rng.choice(others))
        return f"{verb} {thing} {_to(rng, False)} {dest}", "UNSUPPORTED_OBJECT"
    raise ValueError(f"unknown refusal category {category!r}")


REFUSAL_CATEGORIES = ("wrong_from", "already_there", "two_destinations", "no_destination", "unknown_station",
                      "other_object")


# ------------------------------------------------------------------ the sets
def _rng(key: str, part: str) -> random.Random:
    if not key:
        raise ValueError("a key is needed (for the gate: the planner side's frozen release commit)")
    return random.Random(int.from_bytes(hashlib.sha256(f"{key}/{part}".encode()).digest()[:8], "big"))


def _read(text: str) -> str:
    try:
        return parse_instruction(text).destination
    except Refused as exc:
        return exc.code


def moves(key: str, exclude: Iterable[str] = ()) -> list[Sentence]:
    """``PER_PAIR`` different sentences for each of the 12 (a, b) pairs, in pair order."""
    skip = {t.strip().lower() for t in exclude}
    out: list[Sentence] = []
    for a, b in permutations(STATIONS, 2):
        rng, seen = _rng(key, f"move/{a}/{b}"), set()
        for _ in range(PER_PAIR):
            for _ in range(MAX_TRIES):
                text, naming = _move(rng, a, b)
                if text.lower() not in seen and text.lower() not in skip:
                    break
            else:
                raise RuntimeError(f"could not draw {PER_PAIR} different sentences for {a}>{b}")
            parsed = parse_instruction(text)          # raises Refused if the grammar does not read it
            if parsed.destination != b or parsed.source not in (None, a):
                raise AssertionError(f"{text!r} reads as {parsed}, not {b} (from {a})")
            seen.add(text.lower())
            out.append(Sentence(text, a, b, "move", naming))
    return out


def refusals(key: str, exclude: Iterable[str] = ()) -> list[Sentence]:
    """``PER_REFUSAL`` sentences per refusal category (start stations in turn), each with its v2 error code."""
    skip = {t.strip().lower() for t in exclude}
    out: list[Sentence] = []
    for cat in REFUSAL_CATEGORIES:
        rng, seen = _rng(key, f"refuse/{cat}"), set()
        for k in range(PER_REFUSAL):
            a = STATIONS[k % len(STATIONS)]
            for _ in range(MAX_TRIES):
                text, code = _refusal(rng, cat, a)
                if (text.lower(), a) not in seen and text.lower() not in skip:
                    break
            else:
                raise RuntimeError(f"could not draw {PER_REFUSAL} different {cat} sentences")
            # The reading alone gives the code for all but wrong_from and already_there, which need the scene.
            reading = _read(text)
            ok = reading == code if cat not in ("wrong_from", "already_there") else (
                reading == a if cat == "already_there" else parse_instruction(text).source not in (None, a))
            if not ok:
                raise AssertionError(f"{cat} sentence {text!r} (block at {a}) reads as {reading}")
            seen.add((text.lower(), a))
            out.append(Sentence(text, a, code, cat, "-"))
    return out


def digest(sentences: Iterable[Sentence]) -> str:
    """SHA-256 of the set, so a report names exactly the sentences it ran."""
    blob = "\n".join(json.dumps(asdict(s), sort_keys=True) for s in sentences)
    return hashlib.sha256(blob.encode()).hexdigest()


__all__ = ["PER_PAIR", "PER_REFUSAL", "REFUSAL_CATEGORIES", "Sentence", "digest", "moves", "name_station",
           "refusals"]
