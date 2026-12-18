# Plan Spec v2 (vendored)

Copied byte for byte from the planner side (Rekha): `Robot_Brain_project`, branch `consolidate-source-repositories`,
folder `spec_v2/`, commit `2d93d7d` (tag `spec-v2.1`). [SOURCE.json](SOURCE.json) records the source and each file's
SHA-256; `tests/test_planning_spec.py` fails if any file here changes without updating it.

**Status: APPROVED v2.1** by both collaborators on 18 Dec 2026. v2.1 makes `destination_station` optional (the
planner reads the destination from the instruction, §4.1); requests still send `spec_version` "2". To take a new
version: copy the files from the planner repository, update `SOURCE.json` (commit and hashes), and rerun the
executor gate (`scripts/executor_gate.py`) and the Phase 9 gate (`scripts/phase9_gate.py`).

Never edit these files here: a change to the contract is made on the planner side and copied in.
