# Plan Spec v2 (vendored)

Copied byte for byte from the planner side (Rekha): `Robot_Brain_project`, branch `consolidate-source-repositories`,
folder `spec_v2/`, commit `3e0af66`. [SOURCE.json](SOURCE.json) records the source and each file's SHA-256;
`tests/test_planning_spec.py` fails if any file here changes without updating it.

**Status: DRAFT** until both sides approve it. To take a new version: copy the files from the planner repository,
update `SOURCE.json` (commit and hashes), and rerun the executor gate (`scripts/executor_gate.py`).

Never edit these files here: a change to the contract is made on the planner side and copied in.
