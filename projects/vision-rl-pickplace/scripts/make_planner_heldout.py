"""Build the held-out planner set: 300 requests with the plan or refusal each one must get (zero-failure plan, step 5).

    python scripts/make_planner_heldout.py            # (re)write plan_cases.jsonl and instructions_200.jsonl
    python scripts/make_planner_heldout.py --check    # exit 1 if the checked-in file differs from what this builds

The 35 shared cases (``plan_spec_v1``) are too few to bound a planner's error rate: 0 failures in 300 bounds it
below 1% (rule of three), 0 in 35 only below 9%. This set uses the same case format, so
``scripts/run_plan_fixtures.py --cases tests/fixtures/plan_heldout_v1/plan_cases.jsonl`` runs it against any planner.

It is built from a fixed seed (70000; not a cube-position seed) and frozen: nothing here is tuned on it. Its wordings are drawn from
phrase lists wider than the instruction generator's (``evaluate_instructions.build_instructions``) and never
repeat a shared case or one of those instructions word for word. Only colour words the spec already accepts are
used (green, blue, purple, violet, emerald, lilac), so every expected answer follows from PLAN_SPEC.md alone;
the trained planner's training data is not visible from this repository, so an overlap in wording cannot be
ruled out and is not claimed.

    plan         200  the block into one zone: 3 zones, the full location list in any order or a subset holding it
                      (tiers: wording 140, synonym 30 (violet / emerald / lilac), subset 30)
    cannot_plan   50  understood, but names what is not in the scene: a zone left out of the list, a zone colour
                      that does not exist, a block of another colour
    unsupported   50  not a pick-and-place request at all

``fake`` marks the cases the built-in rule planner answers as expected (computed, not hand-set).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate_instructions import build_instructions

from pickplace.planning.fake_planner import FakePlanner
from pickplace.planning.spec import PlannerRejected, PlanRequest

SEED = 70000
OUT = ROOT / "tests" / "fixtures" / "plan_heldout_v1" / "plan_cases.jsonl"
# The 200 instructions of evaluate_instructions.py as cases too, so the planner alone can be checked on them with
# run_plan_fixtures.py, which needs only httpx and jsonschema (e.g. in the planner's Colab, no simulator).
INSTRUCTIONS_OUT = OUT.with_name("instructions_200.jsonl")
SHARED = ROOT / "tests" / "fixtures" / "plan_spec_v1" / "plan_cases.jsonl"
ZONES = ["GREEN_ZONE", "BLUE_ZONE", "PURPLE_ZONE"]
COLOUR = {"GREEN_ZONE": "green", "BLUE_ZONE": "blue", "PURPLE_ZONE": "purple"}
SYNONYM = {"GREEN_ZONE": ["emerald"], "BLUE_ZONE": [], "PURPLE_ZONE": ["violet", "lilac"]}

VERBS = ["place", "put", "move", "drop", "set", "carry", "bring", "take", "relocate", "shift", "transfer",
         "deposit", "slide", "position", "lower", "pop"]
THINGS = ["the block", "the red block", "the cube", "the red cube", "the red box", "the red brick",
          "that red block", "the little red cube"]
WHERES = ["in the {c} zone", "into the {c} zone", "inside the {c} area", "on the {c} pad", "onto the {c} square",
          "over to the {c} spot", "in the {c} region", "on the {c} patch", "to the {c} target", "in the {c} corner",
          "into the {c} space", "onto the {c} pad"]
PREFIXES = ["", "", "please ", "could you ", "go ahead and ", "now ", "okay, ", "robot, ", "I'd like you to "]
SUFFIXES = ["", "", "", " please", ", thanks", "!", " now", "."]
TWO_STEP = ["pick up {t} and {v} it {w}", "grab {t} and leave it {w}", "lift {t}, then {v} it {w}"]
TWO_STEP_VERBS = ["put", "set", "drop", "place"]

ABSENT_ZONE_COLOURS = ["red", "orange", "yellow", "pink", "black", "white", "grey", "brown"]
OTHER_BLOCK_COLOURS = ["blue", "green", "yellow", "orange", "purple", "white"]
UNSUPPORTED = [
    "brew some coffee", "tell me a joke", "what time is it", "turn on the lights", "order a pizza", "play some music",
    "what is the capital of France", "how are you today", "open the window", "sing happy birthday",
    "write me a poem", "set an alarm for seven", "call my mother", "what's two plus two", "dance for me",
    "wave hello", "translate hello into Telugu", "close the door", "book a taxi to the airport",
    "how far away is the moon", "read me the news", "switch off the fan", "remind me to buy milk",
    "who won the match yesterday", "recommend a movie", "water the plants", "feed the cat", "make a sandwich",
    "send an email to my boss", "what's the weather like tomorrow", "count to ten", "tell me a story",
    "turn up the volume", "what is your name", "lock the front door", "start the washing machine",
    "how many legs does a spider have", "explain quantum physics", "find my phone", "charge the laptop",
    "go to sleep", "shut down the computer", "print this page", "take a photo of me", "clean the kitchen",
    "fold the laundry", "what day is it", "spell robot backwards", "give me a high five", "say something nice",
]


def _phrase(rng: random.Random, colour: str) -> str:
    if rng.random() < 0.12:
        core = rng.choice(TWO_STEP).format(t=rng.choice(THINGS), v=rng.choice(TWO_STEP_VERBS),
                                           w=rng.choice(WHERES).format(c=colour))
    else:
        core = f"{rng.choice(VERBS)} {rng.choice(THINGS)} {rng.choice(WHERES).format(c=colour)}"
    text = f"{rng.choice(PREFIXES)}{core}{rng.choice(SUFFIXES)}"
    roll = rng.random()
    if roll < 0.08:
        text = text.upper()
    elif roll < 0.2:
        text = text[0].upper() + text[1:]
    return text


def _plan(zone: str) -> list[dict]:
    return [{"action": "FIND", "object": "RED_BLOCK"}, {"action": "PICK", "object": "RED_BLOCK"},
            {"action": "PLACE", "location": zone}, {"action": "END"}]


def _shuffled(rng: random.Random, names: list[str]) -> list[str]:
    names = list(names)
    rng.shuffle(names)
    return names


def build(seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    shared = [json.loads(line) for line in SHARED.read_text().splitlines() if line.strip()]
    seen = {(c.get("request") or {}).get("instruction", "").lower() for c in shared}
    seen |= {it["text"].lower() for it in build_instructions(500)}
    cases: list[dict] = []

    def add(tier: str, instruction: str, locations: list[str], expect: dict) -> bool:
        if instruction.lower() in seen:
            return False
        seen.add(instruction.lower())
        request = {"spec_version": "1", "instruction": instruction, "objects": ["RED_BLOCK"], "locations": locations}
        cases.append({"id": f"heldout-{len(cases) + 1:03d}", "tier": tier, "fake": False, "request": request,
                      "expect": expect})
        return True

    for tier, count in (("wording", 140), ("synonym", 30), ("subset", 30)):
        made = 0
        while made < count:
            zone = ZONES[made % 3] if tier != "synonym" else rng.choice(["GREEN_ZONE", "PURPLE_ZONE"])
            colour = rng.choice(SYNONYM[zone]) if tier == "synonym" else COLOUR[zone]
            if tier == "subset":
                others = [z for z in ZONES if z != zone]
                locations = _shuffled(rng, [zone] + rng.sample(others, rng.choice([0, 1])))
            else:
                locations = _shuffled(rng, ZONES)
            made += add(tier, _phrase(rng, colour), locations, {"steps": _plan(zone)})

    made = 0
    while made < 50:
        kind = made % 3
        if kind == 0:                                       # a real zone, left out of this scene's list
            zone = rng.choice(ZONES)
            locations = _shuffled(rng, rng.sample([z for z in ZONES if z != zone], rng.choice([1, 2])))
            text = _phrase(rng, COLOUR[zone])
        elif kind == 1:                                     # a zone colour that does not exist
            locations = _shuffled(rng, ZONES)
            text = _phrase(rng, rng.choice(ABSENT_ZONE_COLOURS))
        else:                                               # a block of another colour
            locations = _shuffled(rng, ZONES)
            zone = rng.choice(ZONES)
            block = rng.choice([c for c in OTHER_BLOCK_COLOURS if c != COLOUR[zone]])
            text = (f"{rng.choice(PREFIXES)}{rng.choice(VERBS)} the {block} {rng.choice(['block', 'cube'])} "
                    f"{rng.choice(WHERES).format(c=COLOUR[zone])}")
        made += add("cannot_plan", text, locations, {"error": "cannot_plan"})

    for text in UNSUPPORTED:
        add("unsupported", text, _shuffled(rng, ZONES), {"error": "unsupported"})

    planner = FakePlanner()
    for case in cases:
        try:
            got = {"steps": [s.model_dump(mode="json", exclude_none=True)
                             for s in planner.plan(PlanRequest.model_validate(case["request"])).steps]}
        except PlannerRejected as exc:
            got = {"error": exc.code}
        case["fake"] = got == case["expect"]
    return cases


def build_instruction_cases(n: int = 200) -> list[dict]:
    """``evaluate_instructions.build_instructions(n)`` as plan cases: each must be planned into its zone."""
    return [{"id": f"instruction-{it['id']:03d}", "tier": "instruction", "fake": True,
             "request": {"spec_version": "1", "instruction": it["text"], "objects": ["RED_BLOCK"],
                         "locations": list(ZONES)},
             "expect": {"steps": _plan(it["zone"])}} for it in build_instructions(n)]


def render(cases: list[dict]) -> str:
    return "".join(json.dumps(c, separators=(", ", ": ")) + "\n" for c in cases)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if the checked-in file is not what this builds")
    args = ap.parse_args()
    files = {OUT: render(build()), INSTRUCTIONS_OUT: render(build_instruction_cases())}
    if args.check:
        stale = [path.name for path, text in files.items() if not path.exists() or path.read_text() != text]
        print(f"differs from what this script builds: {stale}" if stale else "plan_heldout_v1 is up to date")
        sys.exit(1 if stale else 0)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for path, text in files.items():
        path.write_text(text)
    print(f"wrote 200 instructions to {INSTRUCTIONS_OUT.relative_to(ROOT)}")
    cases = build()
    tiers: dict[str, list[int]] = {}
    for c in cases:
        tiers.setdefault(c["tier"], [0, 0])
        tiers[c["tier"]][0] += 1
        tiers[c["tier"]][1] += c["fake"]
    print(f"wrote {len(cases)} cases to {OUT.relative_to(ROOT)}")
    for tier, (n, fake) in tiers.items():
        print(f"  {tier:<12} {n:3d}  (rule planner answers {fake} as expected)")


if __name__ == "__main__":
    main()
