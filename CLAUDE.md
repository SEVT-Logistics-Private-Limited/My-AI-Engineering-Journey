# Working in this repository

## Quality bar: zero failures

Every project here aims for 100%, with no failure left unexplained or unfixed. The full rules are in [ROADMAP.md](ROADMAP.md#quality-bar-zero-failures). When planning or changing any project:

- Plan for 100% on the release test set. A single failure blocks the release until it has a root cause, a fix and a regression test in CI.
- Size the tests to back the claim: 0 failures in *n* runs bounds the failure rate below 3/*n*. Use 300 in a row for "under 1%".
- No silent failures. Each step checks its own result, then recovers (re-observe and retry), then stops safely and says why.
- Give every failure a stage label (robot: `plan` / `perception` / `grasp` / `place`) and report results broken down by label.
- On hardware, safety limits (collision, drop, workspace, speed, emergency stop) are enforced in code, never left to a success rate.
- Report results as measured. Never round 199/200 up to 100%.
