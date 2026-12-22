"""Reference rule planner for Plan Spec v3 (draft). plan(request) -> (http_status, body). No dependencies except jsonschema.

It is the executable meaning of PLAN_SPEC_V3.md section 4. The robot side uses it as the fallback planner; the planner
side may use it as the starting point of its own service.
"""
import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).parent
REQUEST = Draft202012Validator(json.loads((HERE / "request_schema_v3.json").read_text()))
VERSION, CONFIDENCE = "3", 0.95
OBJECTS = ["RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK", "ANY_BLOCK"]
ROOMS = ["KITCHEN", "BEDROOM_1", "BEDROOM_2"]

OTHER_COLOURS = r"yellow|orange|purple|violet|pink|white|black|brown|grey|gray|gold|silver"
OTHER_THINGS = (r"ball|cup|mug|bottle|glass|plate|bowl|spoon|fork|knife|book|phone|remote|toy|key|keys|pen|bag|shoe|shoes|"
                r"towel|box|chair|table lamp|lamp|laptop|tea|coffee|water|food")
UNKNOWN_ROOMS = (r"bath ?rooms?|toilet|washroom|balcony|utility|garage|dining room|study room|store ?room|passage|corridor|terrace|"
                 r"garden|office|pooja room|guest room|bedroom (?:no |number )?(?:[03-9]|[1-9]\d+|three|four|five)|third bedroom")
NAMES = [("KITCHEN", r"kitchen"),
         ("BEDROOM_1", r"bedroom (?:no |number )?(?:1|one)|first bedroom|master bedroom|main bedroom"),
         ("BEDROOM_2", r"bedroom (?:no |number )?(?:2|two)|second bedroom"),
         ("HALL", r"hall|living room|drop table|home")]


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def read(text):
    """The (object, room) an instruction asks for, or Refused. Never guesses."""
    t = " ".join(re.sub(r"[^a-z0-9' ]+", " ", re.sub(r"[-_]", " ", text.lower())).split())
    t = t.replace("bed room", "bedroom")
    if re.search(r"\b(?:don't|dont|do not|not|never|except|without)\b", t):
        raise Refused("INVALID_REQUEST", "Instructions with 'not' or 'except' are not supported.")
    # 1. the object
    if re.search(r"\b(?:blocks|cubes|items|everything|all|both|two|three)\b", re.sub(r"bedroom (?:no |number )?two", "", t)):
        raise Refused("INVALID_REQUEST", "One block per command.")
    colours = set(re.findall(r"\b(red|blue|green)(?= (?:block|cube)\b)", t))
    if re.search(rf"\b(?:{OTHER_COLOURS}) (?:block|cube)\b", t) or re.search(rf"\b(?:{OTHER_THINGS})\b", t):
        raise Refused("UNSUPPORTED_OBJECT", "Only the red, blue and green blocks can be fetched.")
    if len(colours) > 1:
        raise Refused("INVALID_REQUEST", "Two different blocks are named; one block per command.")
    if colours:
        obj = colours.pop().upper() + "_BLOCK"
    elif re.search(r"\b(?:block|cube|item|object|it)\b", t):
        obj = "ANY_BLOCK"
    else:
        raise Refused("UNSUPPORTED_OBJECT", "No supported object is named.")
    # 2. the rooms
    if re.search(rf"\b(?:{UNKNOWN_ROOMS})\b", t):
        raise Refused("INVALID_LOCATION", "That room is not one the robot can fetch from.")
    for name, words in NAMES:
        t = re.sub(rf"\b(?:{words})\b", f"@{name}@", t)
    vague = bool(re.search(r"\bbedroom\b", t))
    sources, elsewhere = [], False
    for m in re.finditer(r"@(\w+)@", t):
        room, before = m.group(1), t[:m.start()]
        go = re.search(r"\b(?:go|drive|head|move|walk|run)(?: over)? (?:to|into) (?:the )?$", before)
        to = re.search(r"\b(?:to|into|onto|towards?) (?:the )?$", before) and not go
        put = re.search(r"\b(?:put|place|drop|leave|keep|set)\b(?:(?!\b(?:pick|get|fetch|bring|take|grab|collect|from)\b).)*"
                        r"\b(?:in|on|at|inside) (?:the )?$", before)
        if room == "HALL":
            if re.search(r"\bfrom (?:the )?$", before):
                raise Refused("PLAN_NOT_POSSIBLE", "The robot fetches from other rooms, not from the hall.")
        elif to or put:
            elsewhere = True
        elif room not in sources:
            sources.append(room)
    if elsewhere:
        raise Refused("PLAN_NOT_POSSIBLE", "The robot can only bring a block to the drop table in the hall.")
    if vague:
        raise Refused("INVALID_REQUEST", "Which bedroom: bedroom 1 or bedroom 2?")
    if len(sources) > 1:
        raise Refused("INVALID_REQUEST", "Two rooms are named; one room per command.")
    if not sources:
        raise Refused("INVALID_REQUEST", "No room is named.")
    return obj, sources[0]


def check_scene(obj, room, scene):
    if scene["robot_at"] != "HALL":
        raise Refused("PLAN_NOT_POSSIBLE", "The robot is not at home.")
    if scene["holding"] is not None:
        raise Refused("PLAN_NOT_POSSIBLE", "The robot is already holding something.")
    if scene["free_drop_slots"] < 1:
        raise Refused("PLAN_NOT_POSSIBLE", "The drop table is full.")
    if obj in scene["delivered"]:
        raise Refused("PLAN_NOT_POSSIBLE", "That block is already on the drop table.")
    if not next(r["reachable"] for r in scene["rooms"] if r["name"] == room):
        raise Refused("PLAN_NOT_POSSIBLE", "That room cannot be reached.")


def steps(obj, room):
    return [{"action": "GO_TO", "location": room}, {"action": "FIND", "object": obj}, {"action": "PICK", "object": obj},
            {"action": "GO_TO", "location": "HALL"}, {"action": "PLACE", "location": "DROP_TABLE"}, {"action": "END"}]


def plan(request):
    try:
        if not REQUEST.is_valid(request):
            raise Refused("INVALID_REQUEST", "The request does not follow the v3 request schema.")
        if not request["instruction"].strip():
            raise Refused("INVALID_REQUEST", "The instruction is empty.")
        obj, room = read(request["instruction"])
        check_scene(obj, room, request["scene"])
    except Refused as e:
        return 422, {"spec_version": VERSION, "error": {"code": e.code, "message": e.message}}
    return 200, {"spec_version": VERSION, "steps": steps(obj, room), "confidence": CONFIDENCE}
