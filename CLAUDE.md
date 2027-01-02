# Working in this repository

## Where we are: HANDOFF.md

@HANDOFF.md

[HANDOFF.md](HANDOFF.md) is one page: goal, current state, files in work, last changes, what failed, what comes next, the user's rules. The line above loads it into every new chat. If its text is not there, open it before anything else.

- **At the start of a chat:** check the page with the commands at its end. If the user gave no task, say in a few lines where we are and what comes next, and wait for their go.
- **After every finished step** (a result, a merge, a deployment, a decision of the user, a failure with its cause): update it, in the pull request of that step. Replace what is no longer true; it is not a diary. It stays one page, about 80 lines.
- **When a project is finished:** its results go into its own README and docs, and the page names the next project.
- **Nothing private:** this repository is public. No tokens, e-mail addresses, private links or internal details.
- **A fresh chat** is a good idea when a task is finished, when the topic changes, or after the same mistake twice, never in the middle of a running test. Bring the page up to date and push it first.

## Quality bar: zero failures

Every project here aims for 100%, with no failure left unexplained or unfixed. The full rules are in [ROADMAP.md](ROADMAP.md#quality-bar-zero-failures). When planning or changing any project:

- Plan for 100% on the release test set. A single failure blocks the release until it has a root cause, a fix and a regression test in CI.
- Size the tests to back the claim: 0 failures in *n* runs bounds the failure rate below 3/*n*. Use 300 in a row for "under 1%".
- No silent failures. Each step checks its own result, then recovers (re-observe and retry), then stops safely and says why.
- Give every failure a stage label (robot: `plan` / `perception` / `grasp` / `place`) and report results broken down by label.
- On hardware, safety limits (collision, drop, workspace, speed, emergency stop) are enforced in code, never left to a success rate.
- Report results as measured. Never round 199/200 up to 100%.

## Before writing code

- **Any code change:** follow the `karpathy-guidelines` skill.
- **A new feature:** first use the `grilling` skill to question the user about the plan.
- **A large new design:** stop before any code, and suggest that the user runs `/egm:egm-brainstorm`.

## New projects: one plan, one folder

When the user gives an implementation plan for something new, it becomes its own project in `projects/<short-name>/`, set up like `projects/pickplace-abcd/`. Don't add it to an existing project.

- **Before coding:** check the plan against the repository and the lead's direction, and tell the user about gaps. Then build it phase by phase; each phase passes its gate before the next one starts.
- **Same layout:** `README.md` (short write-up), `ROADMAP.md` (phases and gates), `CLAUDE.md` (project rules), `docs/` (design, results, failures), `src/`, `tests/`, `scripts/`, `config/`. Add `web/`, `deploy/` and `assets/` only when they are needed.
- **Own CI workflow:** `.github/workflows/<short-name>.yml`, run only when that project changes.
- **Leave the live projects alone:** import their code, never edit or copy it. One project per PR.
- **List it once it exists:** a row and a short section in the main README, a row in the root ROADMAP and a line in the repository map.

## Main README: short and simple

It is an overview for someone new. Each project gets one sentence on what it does, a demo, one small table of test results, a few key points and links. Release notes, version history, failure counts and detailed test results go in the project's own README and docs.

## Next project, after the farm robot

Something like [theseus.bot](https://theseus.bot): a two-armed robot on wheels that works in a grocery store at night (restocking shelves, picking online orders, scanning shelves, checking expiry dates).

This is a note for reference. Don't start, plan or create a folder until the user shares the implementation plan. Then the rules under "New projects: one plan, one folder" apply.

## Agent skills

### Issue tracker

Tickets are GitHub issues in this repository. It is public, so nothing private goes into them. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Multi-context: one `CONTEXT.md` per project in `projects/`, and `CONTEXT-MAP.md` at the top points to them. See `docs/agents/domain.md`.
