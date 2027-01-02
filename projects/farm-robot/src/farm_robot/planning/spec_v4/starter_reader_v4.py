"""A first rule reader for Plan Spec v4. It passes the 70 shared cases; task K2 makes it read what people really type.

read("score rows N1 to N2 of the POP") -> ("SURVEY_ALL ROWS", 0.95)      The words come from farm_rules_v4.prepare().
Rule: every word must have a job. One word without a job, and the sentence is refused.
"""
import re

SURE = 0.95
NOT = r"\w+n't|dont|cant|wont|cannot|not|no(?! score\b)|never|none|nothing|except|without|instead|but|stop|cancel|ignore"
WHEN = r"tomorrow|later|tonight|yesterday|today|after|before|when|while|until|if|unless|every|daily|weekly|already|again and again"
QUESTION = r"is|are|was|were|did|does|do|has|have|what|which|who|why|how|where|when"
OTHER_TASKS = (r"water|irrigate|spray|weed|prune|plough|plow|sow|plant a|dig|fertili[sz]e|pick|pluck|cut|harvest the pods|select|reject|choose|"
               r"delete|make|cook|clean|dance|sing|open|close|sell|buy")
OTHER_PLACES = r"greenhouse|polyhouse|kitchen|bedroom|hall|house|garden|orchard|road|store|shed|office|nursery|pond|tank"
POLITE = (r"please|kindly|pls|hello|hi|hey|ok|okay|robot|thank you|thanks|could you|can you|would you|will you|i want you to|i need you to|"
          r"now|quickly|carefully|go and|go to the field and|start to")
SURVEY = (r"score|scan|survey|check|inspect|examine|photograph|look at|walk through|"
          r"(?:take|get) (?:a |the )?(?:photos?|pictures?|images?) of|record(?: the)? (?:scores|traits) (?:of|for)")
COLLECT = (r"collect (?:the )?(?:seed |seeds |pods |packets )?from|(?:start|do|run) (?:the |a )?(?:harvest|collection) (?:round|route)|"
           r"(?:bring|take) the tray to|follow the harvest route")
TAG = r"mark|tag|flag|(?:put|place|set) (?:a |the )?(?:marker|tag|flag)s? (?:at|on|beside|next to)"
UNSCORED = (r"(?:all )?(?:the )?(?:unscored|not yet scored|remaining) plants|(?:all )?(?:the )?plants (?:that|which) (?:have no score(?: yet)?|are not scored(?: yet)?)|"
            r"(?:all )?(?:the )?plants without a score")
SELECTED = r"(?:all )?(?:the )?selected plants(?: again)?"
ALL = r"all (?:the )?plants|(?:the )?(?:whole|entire) (?:field|plot|population)|(?:the )?plants|everything|all(?: of it)?|(?:the )?POP"
WHERE = r"(?:\b(?:in|of|from|at|on|for)\b )?(?:the )?"
SCOPES = [("ROW_PLANTS", r"row N1 ,?(?: and)? ?plants? N2 (?:to|until|through|and) N3"), ("PLANTS_ROW", rf"plants? N1 (?:to|through) N2 {WHERE}row N3"),
          ("ROW_PLANT", r"row N1 ,? ?(?:the )?plant N2"), ("PLANT_ROW", rf"plant N1 {WHERE}row N2"),
          ("FIRST_ROWS", rf"{WHERE}first N1 rows"), ("LAST_ROWS", rf"{WHERE}last N1 rows"),
          ("ROWS", rf"(?:{WHERE})(?:all )?(?:plants (?:in|of) )?rows? (?:from )?N1 (?:to|until|through) (?:row )?N2"), ("TWO_ROWS", rf"{WHERE}rows? N1 and (?:row )?N2"),
          ("ROW", rf"{WHERE}(?:whole |entire )?(?:row (?:number )?N1|N1 row)")]
NO = ("INVALID_REQUEST", 1.0)


def read(words):
    t = f" {words} "
    take = lambda pattern: re.subn(rf"(?<=\s)(?:{pattern})(?=\s)", " ", t, count=1)
    has = lambda pattern: re.search(rf"(?<=\s)(?:{pattern})(?=\s)", t)
    if has(NOT) or has(WHEN) or "<UNK>" in t:
        return NO
    polite = re.sub(rf"(?<=\s)(?:{POLITE})(?=\s)", " ", t)
    asked = polite != t and re.search(r"(?:could|can|would|will) you", t)                # "can you score row 3?" is a request
    t = re.sub(r"\s+", " ", polite if not asked else polite.replace("?", " "))
    t = re.sub(r"^(?: ,)+|(?:, )+$", " ", t)
    if "?" in t or re.match(rf" (?:{QUESTION}) ", t):
        return NO
    if has(OTHER_TASKS):
        return "UNSUPPORTED_TASK", 1.0
    if has(OTHER_PLACES):
        return "UNKNOWN_TARGET", 1.0
    which = None
    for name, pattern in (("UNSCORED", UNSCORED), ("SELECTED", SELECTED)):               # first: "plants that have no score" holds the word score
        t, n = take(pattern)
        which = name if n else which
    jobs = []
    for job, pattern in (("TAG", TAG), ("COLLECT", COLLECT), ("SURVEY", SURVEY)):
        t, n = take(pattern)
        jobs += [job] * n
        if has(pattern):
            return NO                                                                    # the same job twice
    if len(jobs) != 1:
        return NO
    scope = "ALL"
    for name, pattern in SCOPES:
        t, n = take(pattern)
        if n:
            scope = name
            break
    if which is None:
        t, n = take(ALL)
        which = "ALL" if n else None
    t = re.sub(r"(?<=\s)(?:(?:in|of|from|for|at) )?(?:the )?POP(?: field| plot| population)?(?=\s)", " ", t)
    if scope == "ALL" and which is None and jobs != ["COLLECT"]:
        return NO
    if jobs != ["SURVEY"]:                                                               # collecting and marking are for selected plants only
        if which not in ("SELECTED", None) or which is None and jobs == ["TAG"]:
            return NO
        which = "SELECTED"
    if re.sub(r"[\s,]+|(?<=\s)(?:in|of|the|and)(?=\s*$)", "", t):                        # something is left that has no job
        return NO
    return f"{jobs[0]}_{which or 'ALL'} {scope}", SURE
