"""python check_service_v4.py http://localhost:8001 : the shared cases against the running service. Needs: pip install httpx"""
import json
import sys
from pathlib import Path

import httpx

url, wrong = sys.argv[1].rstrip("/"), 0
cases = [json.loads(x) for x in (Path(__file__).parent / "plan_cases_v4.jsonl").read_text().splitlines()]
with httpx.Client(timeout=5) as web:
    print(web.get(f"{url}/healthz").json())
    for c in cases:
        r, want = web.post(f"{url}/plan", json=c["request"]), c["expected"]
        got = r.json().get("steps") or r.json()["error"]["code"]
        if got != want.get("steps", want.get("code")) or r.status_code != (200 if "steps" in want else 422):
            wrong += 1
            print(c["case_id"], got)
    for bad in (b"{", b"[]", b'{"spec_version": "4"}', b"x" * 70000):
        r = web.post(f"{url}/plan", content=bad)
        wrong += r.status_code != 422 or r.json()["error"]["code"] != "INVALID_REQUEST"
print(f"{len(cases)} cases and 4 broken requests, wrong: {wrong}")
sys.exit(bool(wrong))
