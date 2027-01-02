"""Plan Spec v4, the part that is plain code: numbers, populations, checks and the plan. Both sides run this file unchanged.

A planner does two things. 1) prepare(): numbers and populations are taken out of the sentence. 2) A reader (rules or the model)
looks at the words that are left and names one of 53 answers. 3) build(): code turns that answer and the numbers into a plan.
So a reader never sees, and can never misread, a number.
"""
import re
import unicodedata

VERSION = "4"
TASKS = ("SURVEY_ALL", "SURVEY_UNSCORED", "SURVEY_SELECTED", "COLLECT_SELECTED", "TAG_SELECTED")
# scope: how many numbers it needs, and which of them are (first row, last row, first plant, last plant)
SCOPES = {"ALL": 0, "ROW": 1, "ROWS": 2, "TWO_ROWS": 2, "FIRST_ROWS": 1, "LAST_ROWS": 1,
          "ROW_PLANT": 2, "PLANT_ROW": 2, "ROW_PLANTS": 3, "PLANTS_ROW": 3}
READER_CODES = ("INVALID_REQUEST", "UNSUPPORTED_TASK", "UNKNOWN_TARGET")
ANSWERS = tuple(f"{t} {s}" for t in TASKS for s in SCOPES) + READER_CODES      # 5 x 10 + 3 = 53
SURE = 0.90

CROPS = {"OKRA": r"okra|bhendi|bhindi|lad(?:y|ies)'?s? fingers?", "TOMATO": r"tomato(?:es)?",
         "CHILLI": r"chill?i(?:es)?|chillies|chilly", "BRINJAL": r"brinjals?|eggplants?"}
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
ORDINALS = {w: i + 1 for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split())}


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _numbers(text):
    """Number words as digits. "first" and "last" stay words when a number follows: "the first five rows"."""
    tens = "|".join(TENS)
    ones = "|".join(ONES[1:10])
    text = re.sub(rf"\b({tens})[ -]({ones})\b", lambda m: str(TENS[m[1]] + ONES.index(m[2])), text)
    text = re.sub(rf"\b({tens})\b", lambda m: str(TENS[m[1]]), text)
    text = re.sub(rf"\b({'|'.join(ONES)})\b", lambda m: str(ONES.index(m[1])), text)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", text)
    return re.sub(rf"\b({'|'.join(ORDINALS)})\b(?! \d)", lambda m: str(ORDINALS[m[1]]), text)


def prepare(instruction, scene):
    """-> (words for the reader, numbers in order, population). Raises Refused when the population is not clear."""
    text = unicodedata.normalize("NFKC", instruction).lower().replace("\u2019", "'")
    here, found = scene["populations"], None
    by_id = {p["id"]: p for p in here}

    def pick(ids, what):
        nonlocal found
        if len(ids) != 1:
            raise Refused("UNKNOWN_TARGET", f"There is no open population called {what}.")
        if found is not None and found != ids[0]:
            raise Refused("INVALID_REQUEST", "One population at a time, please.")
        found = ids[0]

    def code(m):                                                                 # a plant's own code: POP12-R3-P10
        pick([i for i in by_id if i == int(m[1])], m[0].upper())
        return f" row {int(m[2])} plant {int(m[3])} "
    text = re.sub(r"\bpop(\d+)-r(\d+)-p(\d+)\b", code, text)

    def number(m):
        pick([i for i in by_id if i == int(m[1])], f"population {m[1]}")
        return " POP "
    text = re.sub(r"\bpop(?:ulation)?(?: (?:number|no\.?))? ?(\d+)\b", number, text)
    for p in sorted(here, key=lambda p: -len(p["name"])):                        # the whole name, longest first
        if len(p["name"]) >= 3:
            name = rf"(?<!\w){re.escape(p['name'].lower())}(?!\w)"
            if re.search(name, text):
                same = [q["id"] for q in here if q["name"].lower() == p["name"].lower()]
                if len(same) > 1:
                    raise Refused("AMBIGUOUS_TARGET", f"Two populations are called {p['name']}. Say the number.")
                pick(same, p["name"])
                text = re.sub(name, " POP ", text)
    crops = {c for c, words in CROPS.items() if re.search(rf"\b(?:{words})\b", text)}
    gens = set(re.findall(r"\bf ?-?([1-9])\b", text))
    if len(crops) > 1 or len(gens) > 1:
        raise Refused("INVALID_REQUEST", "One population at a time, please.")
    if crops or gens:
        fits = [p["id"] for p in here if (not crops or p["crop"] in crops) and (not gens or p["generation"] == f"F{[*gens][0]}")]
        if found is not None:
            fits = [i for i in fits if i == found]
        if not fits:
            raise Refused("UNKNOWN_TARGET", "No open population fits that crop or generation.")
        if len(fits) > 1:
            if scene["current_population"] not in fits:
                raise Refused("AMBIGUOUS_TARGET", "More than one population fits. Say its name or number.")
            fits = [scene["current_population"]]
        found = fits[0]
        for words in CROPS.values():
            text = re.sub(rf"\b(?:{words})\b", " POP ", text)
        text = re.sub(r"\bf ?-?[1-9]\b", " POP ", text)
    if found is None:
        found = scene["current_population"] or (here[0]["id"] if len(here) == 1 else None)
    numbers, out = [], []
    text = re.sub(r"(?<=\d) ?[-\u2013] ?(?=\d)", " to ", _numbers(text))
    text = re.sub(r"(?<!\w)-(?=\d)", " <UNK> ", text)                            # "row -3" is not row 3
    for w in re.findall(r"<UNK>|POP|[a-z']+|[0-9]+|[,?]|[^\s.!;:\"()'-]", text):
        if not re.fullmatch(r"<UNK>|POP|[a-z']+|[0-9]+|[,?]", w):
            w = "<UNK>"                                                          # another alphabet or a sign: never dropped silently
        if w[0].isdigit():
            numbers.append(int(w))
            w = f"N{len(numbers)}"
        if w not in ("POP", "<UNK>") or out[-1:] != [w]:
            out.append(w)
    return " ".join(out), numbers, by_id.get(found)


def build(answer, numbers, population, scene):
    """The reader's answer -> the four steps. Every number must have a job."""
    if answer in READER_CODES:
        raise Refused(answer, {"INVALID_REQUEST": "Say what to do and where. For example: score rows 1 to 5 of the okra F2.",
                               "UNSUPPORTED_TASK": "The robot can score plants, collect from selected plants and mark selected plants.",
                               "UNKNOWN_TARGET": "That place is not a plot the robot knows."}[answer])
    job, scope = answer.split()
    task, which = job.split("_")
    if len(numbers) != SCOPES[scope]:
        raise Refused("INVALID_REQUEST", "There is a number in the sentence that has no meaning here.")
    if population is None:
        raise Refused("AMBIGUOUS_TARGET", "Which population? Say its name, for example: the okra F2.")
    n, last, per = numbers, population["rows"], population["plants_per_row"]
    if scope == "TWO_ROWS" and abs(n[0] - n[1]) != 1:
        raise Refused("INVALID_REQUEST", "One row, or rows that follow each other, please.")
    rows = {"ALL": lambda: [1, last], "ROW": lambda: [n[0], n[0]], "ROWS": lambda: sorted(n), "TWO_ROWS": lambda: sorted(n),
            "FIRST_ROWS": lambda: [1, n[0]], "LAST_ROWS": lambda: [last - n[0] + 1, last], "ROW_PLANT": lambda: [n[0], n[0]],
            "PLANT_ROW": lambda: [n[1], n[1]], "ROW_PLANTS": lambda: [n[0], n[0]], "PLANTS_ROW": lambda: [n[2], n[2]]}[scope]()
    plants = {"ROW_PLANT": lambda: [n[1], n[1]], "PLANT_ROW": lambda: [n[0], n[0]], "ROW_PLANTS": lambda: sorted(n[1:]),
              "PLANTS_ROW": lambda: sorted(n[:2])}.get(scope, lambda: None)()
    if min(numbers, default=1) < 1 or not 1 <= rows[0] <= rows[1] <= last:
        raise Refused("PLAN_NOT_POSSIBLE", f"{population['name']} has rows 1 to {last}.")
    if plants and plants[1] > per:
        raise Refused("PLAN_NOT_POSSIBLE", f"Every row of {population['name']} has plants 1 to {per}.")
    step = {"action": task, "population": population["id"], "which": which, "rows": rows, "plants": plants}
    check_scene(step, scene)
    return [{"action": "GO_TO", "location": "FIELD"}, step, {"action": "GO_TO", "location": "HOME"}, {"action": "END"}]


def check_scene(step, scene):
    """Can the robot do this step now? The robot asks the same again before it moves."""
    robot, pop = scene["robot"], next((p for p in scene["populations"] if p["id"] == step["population"]), None)
    if pop is None:
        raise Refused("PLAN_NOT_POSSIBLE", "That population is not open.")
    if step["rows"][1] > pop["rows"] or (step["plants"] or [0, 0])[1] > pop["plants_per_row"]:
        raise Refused("PLAN_NOT_POSSIBLE", "That is outside the plot.")
    if robot["busy"] or robot["at"] != "HOME":
        raise Refused("PLAN_NOT_POSSIBLE", "The robot is still busy.")
    if step["action"] not in robot["can"]:
        raise Refused("PLAN_NOT_POSSIBLE", "This robot cannot do that.")
    if step["which"] == "SELECTED" and not pop["selected"]:
        raise Refused("PLAN_NOT_POSSIBLE", f"No plant of {pop['name']} is selected yet.")
    if step["which"] == "UNSCORED" and not pop["unscored"]:
        raise Refused("PLAN_NOT_POSSIBLE", f"Every plant of {pop['name']} has a score already.")


def follows_rules(body):
    """What the schema cannot say: ranges run upwards."""
    s = body["steps"][1]
    return s["rows"][0] <= s["rows"][1] and (s["plants"] is None or s["plants"][0] <= s["plants"][1] and s["rows"][0] == s["rows"][1])


def answer_request(request, read):
    """One whole request. ``read(words)`` -> (one of ANSWERS, how sure: 0 to 1). -> (HTTP status, body)"""
    try:
        if not request["instruction"].strip():
            raise Refused("INVALID_REQUEST", "The instruction is empty.")
        words, numbers, population = prepare(request["instruction"], request["scene"])
        reading, sure = read(words)
        if reading not in READER_CODES and sure < SURE:
            raise Refused("INVALID_REQUEST", "I am not sure what you mean. Please say it in other words.")
        steps = build(reading, numbers, population, request["scene"])
    except Refused as e:
        return 422, {"spec_version": VERSION, "error": {"code": e.code, "message": e.message}}
    return 200, {"spec_version": VERSION, "confidence": round(sure, 4), "steps": steps}
