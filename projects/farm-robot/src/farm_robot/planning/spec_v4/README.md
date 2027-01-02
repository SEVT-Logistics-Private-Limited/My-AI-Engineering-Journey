# spec_v4: the agreement between planner and robot

Install: `pip install jsonschema fastapi uvicorn httpx` (Python 3.10 or newer)

```
python check_spec_v4.py                                     # must end with: errors: 0
python check_reader_v4.py                                   # must print: 70 of 70 right
uvicorn api_v4:app --port 8001 --timeout-keep-alive 30      # the service
python check_service_v4.py http://localhost:8001            # in a second terminal
```

The contract is [PLAN_SPEC_V4.md](PLAN_SPEC_V4.md). `SHA256SUMS` covers the 8 files that belong to it. A change to one of them needs both sides, and new checksums:

```
sha256sum PLAN_SPEC_V4.md *_schema_v4.json farm_rules_v4.py plan_cases_v4.jsonl plan_response_cases_v4.jsonl check_spec_v4.py > SHA256SUMS
```

The reader, the service and their tests may change without that.
