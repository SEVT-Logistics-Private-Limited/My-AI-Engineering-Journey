"""Reference rule planner for Plan Spec v3. plan(request) -> (http_status, body). No dependencies except jsonschema.

It is the executable meaning of PLAN_SPEC_V3.md section 4. The robot side uses it as the fallback planner; the planner
side may use it as the starting point of its own service.
"""
import json
import re
import unicodedata
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).parent
REQUEST = Draft202012Validator(json.loads((HERE / "request_schema_v3.json").read_text()))
VERSION, CONFIDENCE = "3", 0.95
OBJECTS = ["RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK", "ANY_BLOCK"]
ROOMS = ["KITCHEN", "BEDROOM_1", "BEDROOM_2"]

# Words, as in section 4. Text is compared after ``normalise``.
COLOURS = ("red", "blue", "green")
OTHER_COLOURS = set("yellow orange purple violet pink white black brown grey gray gold golden silver crimson scarlet maroon navy cyan teal "
                    "turquoise beige magenta lilac".split())
OTHER_THINGS = (r"ball|cup|mug|bottle|glass|plate|bowl|spoon|fork|knife|book|phone|remote|toy|key|keys|pen|bag|shoe|shoes|"
                r"towel|box|chair|table lamp|lamp|laptop|tea|coffee|water|food|charger|photo|picture")
NUMBERS = "zero two three four five six seven eight nine ten"
UNKNOWN_ROOMS = (r"bath ?rooms?|toilet|washroom|balcony|utility|garage|dining room|study room|store ?room|passage|corridor|terrace|"
                 r"garden|office|pooja room|guest room|"
                 r"bedroom (?:no |number )?(?:[03-9]|[1-9]\d+|zero|three|four|five|six|seven|eight|nine|ten)|(?:third|fourth|fifth) bedroom")
NAMES = [("KITCHEN", r"kitchen"),
         ("BEDROOM_1", r"bedroom (?:no |number )?(?:1|one)|first bedroom|master bedroom|main bedroom"),
         ("BEDROOM_2", r"bedroom (?:no |number )?(?:2|two)|second bedroom"),
         ("HALL", r"hall|living room|drop table|home")]

NOT = r"\w+n't|don t|dont|cant|wont|shouldnt|cannot|not|no|never|none|neither|nor|except|without|instead|(?:other|rather) than|apart from|anything but"
MANY = (r"blocks|cubes|items|objects|ones|everything|all|both|couple|pair|several|few|many|bedrooms|" + NUMBERS.replace(" ", "|") +
        r"|0|0\d+|[2-9]|[1-9]\d+")
QUESTION = r"is|are|was|were|am|did|do|does|has|have|had|where|what|who|why|when|which|how|whats|wheres"
OTHER_ACTIONS = (r"stop|cancel|abort|wait|pause|quit|forget|ignore|undo|clean|wash|wipe|sweep|paint|throw|push|kick|hit|smash|break|destroy|burn|cut|"
                 r"count|hide|open|close|shut|lock|turn|switch|cook|eat|build|stack|if|unless|until|after|before|later|tomorrow|tonight")

# What may stand between a verb and its block, and what a sentence without a verb may contain ("the red block from the kitchen please").
DETERMINERS = set("the a an that this any some my our your its one 1 whatever".split())
DESCRIPTIONS = set("small little tiny big large wooden wood plastic coloured colored colour color nice single other another next last remaining same "
                   "only just dark light bright".split())
FETCH = set("bring bringing fetch fetching get getting collect collecting grab grabbing take taking pick picking carry carrying deliver retrieve "
            "find need want".split())
WITH_A_WORD = {"give": {"me", "us"}, "pass": {"me", "us"}, "hand": {"me", "us"}, "return": {"with", "from"}, "come": {"with"}}
POLITE = re.compile(r"(?:i'd|would) (?:really )?like$|(?:can|could|may) (?:i|we) have$")
PUT = set("put place drop set move send transfer".split())             # a fetch only with "from" or with the hall as the goal
BETWEEN = set("me us to from in at on with up out down back over please now quickly for the s".split())
SMALL_WORDS = (DETERMINERS | DESCRIPTIONS | BETWEEN | FETCH | PUT | set(WITH_A_WORD) | set(COLOURS) | set(
    "and then of go drive head walk run hey hi hello ok okay robot thanks thank you can could would will may like have we i i'd it here there s is are right away "
    "straight fast quick soon asap when as possible block cube item object bedroom number find inside into onto towards toward table".split()))
SHORT_FORM = SMALL_WORDS - FETCH - PUT - set(WITH_A_WORD) - set("i i'd we have like would will may can could is are s".split())
GO = r"(?:go|come|get|drive|head|move|walk|run|travel|return)(?: (?:over|back|down|up|out|straight|directly|quickly|now|right))*"


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def normalise(text):
    """Lower-case words with single spaces. A letter of another alphabet or an emoji becomes "?", so that it is never silently lost."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub("[\u2018\u2019\u02bc\u2032`\u00b4]", "'", t)                 # phones type a curly apostrophe: don\u2019t
    t = "".join(c if c in "abcdefghijklmnopqrstuvwxyz0123456789'" else "?" if c.isalpha() or unicodedata.category(c) == "So" else " "
                for c in t)
    t = re.sub(r"'s\b", " s", t)
    t = re.sub(r"\b(?:1st)\b", "first", re.sub(r"\b(?:2nd)\b", "second", t))
    t = re.sub(r"\b(red|blue|green)(block|cube)\b", r"\1 \2", t)            # redblock
    t = re.sub(r"\bbed ?room(?=\d)", "bedroom ", " ".join(t.split()))       # bedroom2
    t = t.replace("bed room", "bedroom").replace("all right", "ok")
    t = re.sub(r"\b(?:if|when|whenever|as soon as) (?:you can|possible)\b", "", t)         # manners, not conditions
    t = " ".join(re.sub(r"\b(block|cube) you find\b", r"\1", t).split())
    return re.sub(r"\b(first|second|master|main) (and|or) (the )?(?=(?:first|second|master|main) bedroom)", r"\1 bedroom \2 \3", t)


def unknown(word):
    return word not in SMALL_WORDS and not word.startswith("@")


def find_object(words):
    """(object, asked): the block that is named, and whether a verb asks for it. Colours and descriptions are never dropped."""
    colours, named, asked, used = set(), False, False, set()
    for i, w in enumerate(words):
        plain_noun = w in ("block", "cube", "item", "object")
        if not plain_noun and not (w == "one" and i and words[i - 1] in COLOURS):
            continue
        j = i - 1                                                           # back over "the small red" in "the small red block"
        while j >= 0 and (words[j] in COLOURS or words[j] in DESCRIPTIONS):
            if words[j] in COLOURS:
                colours.add(words[j])
                used.add(j)
            j -= 1
        if j >= 0 and unknown(words[j]):
            raise Refused("UNSUPPORTED_OBJECT", "Only the red, blue and green blocks can be fetched.")
        after = re.match(r"(?:(?:that|which) (?:is |s )|in |of )?(?:colou?r )?(red|blue|green)(?= (?:from|in|on|and|to|please|now)\b|$)",
                         " ".join(words[i + 1:]))
        if after:                                                           # "the block that is red"
            colours.add(after.group(1))
            used.add(words.index(after.group(1), i + 1))
        named = True
        asked = asked or governed(words, j)
    if not named and "it" in words:
        # "it" is the block only if nothing else was named: not in "find the charger and bring it"
        if any(map(unknown, words)):
            raise Refused("UNSUPPORTED_OBJECT", "No supported object is named.")
        named, asked = True, any(governed(words, i - 1) for i, w in enumerate(words) if w == "it")
    elif named:
        asked = asked or any(governed(words, i - 1) for i, w in enumerate(words) if w == "it")
    loose = {w for i, w in enumerate(words) if w in COLOURS and i not in used}
    if len(colours | loose) > 1:
        raise Refused("INVALID_REQUEST", "Two different colours are named; one block per command.")
    if not named:
        raise Refused("UNSUPPORTED_OBJECT", "No supported object is named.")
    if loose - colours:
        raise Refused("INVALID_REQUEST", "Which block: say the colour just before it, like 'the red block'.")
    return (colours.pop().upper() + "_BLOCK" if colours else "ANY_BLOCK"), asked


def governed(words, j):
    """Does a verb in front of position j ask for what follows? Walks back over "me", "from the kitchen" and the like."""
    passed = set()
    while j >= 0 and (words[j] in DETERMINERS or words[j] in BETWEEN or words[j].startswith("@")):
        passed.add(words[j])
        j -= 1
    if j < 0:
        return False
    if words[j] in WITH_A_WORD:
        return bool(passed & WITH_A_WORD[words[j]])
    if words[j] in PUT:
        return "from" in words or "@HALL@" in words
    return words[j] in FETCH or bool(POLITE.search(" ".join(words[:j + 1])))


def read(text):
    """The (object, room) an instruction asks for, or Refused. Never guesses: a sentence that is not clearly a fetch is refused."""
    t = normalise(text)
    numbered = re.compile(r"\bbedroom (?:(?:no|number) )?(?:\d+|one|" + NUMBERS.replace(" ", "|") + r")\b")
    rest = numbered.sub("bedroom", t)                                       # the number of a bedroom is not a number of blocks
    if re.search(rf"\b(?:{NOT})\b", rest):
        raise Refused("INVALID_REQUEST", "Say what to fetch, without 'not', 'no' or 'except'.")
    # 1. the object
    if re.search(rf"\b(?:{MANY})\b", rest):
        raise Refused("INVALID_REQUEST", "One block from one room per command.")
    if set(rest.split()) & OTHER_COLOURS or re.search(rf"\b(?:{OTHER_THINGS})\b", rest):
        raise Refused("UNSUPPORTED_OBJECT", "Only the red, blue and green blocks can be fetched.")
    for name, words in NAMES:
        t = re.sub(rf"\b(?:{words})\b", f"@{name}@", t)
    t = re.sub(rf"\b(?:{UNKNOWN_ROOMS})\b", "@OTHER@", t)
    words = t.split()
    if any(unknown(m.group(1)) for m in re.finditer(r"\b(?:and|or|plus|with) (?:the|a|an|my|some) (\S+)", t)):
        raise Refused("UNSUPPORTED_OBJECT", "Only the red, blue and green blocks can be fetched.")
    obj, asked = find_object(words)
    # 2. the rooms
    if "@OTHER@" in words:
        raise Refused("INVALID_LOCATION", "That room is not one the robot can fetch from.")
    sources = []
    elsewhere = any(unknown(m.group(2)) and not re.search(rf"\b(?:{GO}|next|close) $", t[:m.start()])
                    for m in re.finditer(r"\b(to|into|onto) (?:the|my|our|your|a) (\S+)", t))
    if put := re.search(r"\b(?:put|place|drop|leave|keep|set)\b(?:(?!\b(?:pick|get|fetch|bring|take|grab|collect)\b).)*$", t):
        elsewhere |= any(unknown(w) for w in re.findall(r"\b(?:on|in|inside|under) (?:the|my|our|your|a) (\S+)", put.group()))
    for m in re.finditer(r"@(\w+)@", t):
        room, before = m.group(1), t[:m.start()]
        go = re.search(rf"\b{GO} (?:to|into) (?:the )?$", before)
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
    # 3. is it a fetch at all?
    first = next((w for w in words if w not in ("hey", "hi", "hello", "ok", "okay", "robot", "please", "and", "now")), "")
    rest = words[:-1] if words[-1] in FETCH else words                      # "kitchen red block bring"
    short = all(w in SHORT_FORM or w.startswith("@") for w in rest)       # "the red block from the kitchen, please"
    if re.fullmatch(QUESTION, first) or re.search(rf"\b(?:{OTHER_ACTIONS})\b", t) or not (asked or short):
        raise Refused("INVALID_REQUEST", "The robot can only fetch a block. Say for example: bring the red block from the kitchen.")
    if "bedroom" in words:
        raise Refused("INVALID_REQUEST", "Which bedroom: 1 or 2?")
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
        raise Refused("PLAN_NOT_POSSIBLE", "The drop table is full. Press Reset.")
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
