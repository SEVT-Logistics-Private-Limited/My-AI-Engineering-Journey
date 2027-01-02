"""python check_reader_v4.py: how many shared cases does the reader get right? Needs no other package."""
import json
import sys
from pathlib import Path

import farm_rules_v4 as rules
from starter_reader_v4 import read

cases, wrong = [json.loads(x) for x in (Path(__file__).parent / "plan_cases_v4.jsonl").read_text().splitlines()], 0
for c in cases:
    status, body = rules.answer_request(c["request"], read)
    got, want = body["steps"] if status == 200 else body["error"]["code"], c["expected"]
    if got != want.get("steps", want.get("code")):
        wrong += 1
        print(c["case_id"], repr(c["request"]["instruction"]), "->", got if status != 200 else got[1])
print(f"{len(cases) - wrong} of {len(cases)} right")
sys.exit(bool(wrong))
