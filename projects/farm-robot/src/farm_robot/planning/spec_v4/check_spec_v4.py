"""Self-check: python check_spec_v4.py. Must print "errors: 0". Needs: pip install jsonschema"""
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator as V

import farm_rules_v4 as rules

here, bad = Path(__file__).parent, []
S = {k: V(json.loads((here / f"{k}_schema_v4.json").read_text())) for k in ("request", "plan", "error_response")}
lines = lambda f: [json.loads(x) for x in (here / f).read_text().splitlines()]


def rejected_by(request, body):
    if not S["plan"].is_valid(body):
        return "schema"
    if not rules.follows_rules(body):
        return "rule"
    try:
        rules.check_scene(body["steps"][1], request["scene"])
    except rules.Refused:
        return "scene"


cases, answers, used = lines("plan_cases_v4.jsonl"), lines("plan_response_cases_v4.jsonl"), set()
for c in cases:
    def reader(words, c=c):
        used.add(c["reading"])
        if c["reading"] is None:
            bad.append((c["case_id"], "the code should have refused before the reader was asked"))
        return c["reading"] or "INVALID_REQUEST", 1.0
    if not S["request"].is_valid(c["request"]):
        bad.append((c["case_id"], "request breaks its schema"))
    status, body = rules.answer_request(c["request"], reader)
    got = body["steps"] if status == 200 else body["error"]["code"]
    if got != c["expected"].get("steps", c["expected"].get("code")):
        bad.append((c["case_id"], c["request"]["instruction"], got))
    if not S["plan" if status == 200 else "error_response"].is_valid(body) or status == 200 and rejected_by(c["request"], body):
        bad.append((c["case_id"], "answer breaks the contract"))
for c in answers:
    if (r := rejected_by(c["request"], c["response"])) != c["rejected_by"] or (r is None) != c["valid"]:
        bad.append((c["case_id"], r))
if len({c["case_id"] for c in cases}) != len(cases):
    bad.append("the same case_id twice")
print(f"{len(rules.ANSWERS)} answers, {len(cases)} shared cases, {len(answers)} answer cases, errors: {len(bad)}", *bad, sep="\n")
sys.exit(bool(bad))
