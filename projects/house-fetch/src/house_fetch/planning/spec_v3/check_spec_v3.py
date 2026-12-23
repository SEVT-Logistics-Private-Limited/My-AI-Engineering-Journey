"""Self-check: python check_spec_v3.py. Schemas are valid; every case agrees with the schemas, the rules and the reference planner."""
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator as V

import reference_planner_v3 as ref

here = Path(__file__).parent
load = lambda f: json.loads((here / f).read_text())
S = {}
for k in ("request", "plan", "error_response"):
    s = load(f"{k}_schema_v3.json"); V.check_schema(s); S[k] = V(s)
bad = []


def reject(request, body):
    if not S["plan"].is_valid(body): return "schema"
    st = body["steps"]
    if st[1]["object"] != st[2]["object"]: return "rule"
    try: ref.check_scene(st[1]["object"], st[0]["location"], request["scene"])
    except ref.Refused: return "scene"


cases = [json.loads(l) for l in (here / "plan_cases_v3.jsonl").read_text().splitlines()]
if len({c["case_id"] for c in cases}) != len(cases): bad.append("duplicate case_id")
for c in cases:
    status, body = ref.plan(c["request"]); e = c["expected"]
    got = body["steps"] if status == 200 else body["error"]["code"]
    if got != e.get("steps", e.get("code")): bad.append((c["case_id"], c["request"].get("instruction"), got))
    if not S["plan" if status == 200 else "error_response"].is_valid(body): bad.append((c["case_id"], "body breaks its schema"))
    if status == 200 and reject(c["request"], body): bad.append((c["case_id"], "plan breaks a rule"))
answers = [json.loads(l) for l in (here / "plan_response_cases_v3.jsonl").read_text().splitlines()]
for c in answers:
    r = reject(c["request"], c["response"])
    if r != c["rejected_by"] or (r is None) != c["valid"]: bad.append((c["case_id"], r))
print(f"{len(cases)} shared cases, {len(answers)} answer cases, errors: {len(bad)}", *bad, sep="\n")
sys.exit(bool(bad))
