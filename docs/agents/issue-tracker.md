# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues in this repository.

- **It is public.** No tokens, e-mail addresses, private links or internal details in an issue.
- **Ask first.** Create, change or close issues only when the user asked for it, or started a skill that does it.
- **Use `gh api`.** `gh issue` and `gh pr` need GitHub's GraphQL, which is blocked in Claude Code's cloud sessions.

## Conventions

Run them inside the clone: `gh api` fills in `{owner}` and `{repo}` by itself.

- **Create an issue**: write the text to a file, then `gh api repos/{owner}/{repo}/issues -f title="..." -F body=@body.md -f "labels[]=needs-triage"`
- **Read an issue**: `gh api repos/{owner}/{repo}/issues/<number>`, and its comments: `gh api --paginate repos/{owner}/{repo}/issues/<number>/comments`
- **List issues**: `gh api --paginate "repos/{owner}/{repo}/issues?state=open&labels=<label>" --jq '.[] | select(.pull_request == null) | {number, title, labels: [.labels[].name]}'`. GitHub lists pull requests here too; the `select` leaves them out.
- **Comment on an issue**: `gh api repos/{owner}/{repo}/issues/<number>/comments -F body=@comment.md`
- **Apply a label**: `gh api repos/{owner}/{repo}/issues/<number>/labels -f "labels[]=<label>"`
- **Remove a label**: `gh api -X DELETE repos/{owner}/{repo}/issues/<number>/labels/<label>`
- **Create a missing label**: `gh api repos/{owner}/{repo}/labels -f name="<label>" -f color="ededed" -f description="..."`
- **Close**: comment first, then `gh api -X PATCH repos/{owner}/{repo}/issues/<number> -f state=closed -f state_reason=completed` (`not_planned` with the label `wontfix`)

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature requests; `/triage` reads this flag.)_

When set to `yes`, PRs run through the same labels and states as issues:

- **Read a PR**: `gh api repos/{owner}/{repo}/pulls/<number>`, and the diff with `-H "Accept: application/vnd.github.diff"`.
- **List external PRs for triage**: `gh api --paginate "repos/{owner}/{repo}/pulls?state=open" --jq '.[] | select(.author_association | IN("CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "NONE")) | {number, title, author: .user.login}'`
- **Comment / label / close**: the commands for issues, with the number of the PR.

GitHub shares one number space across issues and PRs, so a bare `#42` may be either. `gh api repos/{owner}/{repo}/issues/42` shows a `pull_request` field if it is a PR.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Read the issue and its comments, as above.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single issue with **child** issues as tickets.

- **Map**: a single issue labelled `wayfinder:map`, holding the Notes / Decisions-so-far / Fog body.
- **Child ticket**: an issue linked to the map as a GitHub sub-issue: `gh api repos/{owner}/{repo}/issues/<map>/sub_issues -F sub_issue_id=<child-db-id>`. Where that does not work, add the child to a task list in the map body and put `Part of #<map>` at the top of the child body. Labels: `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`). Once claimed, the ticket is assigned to the driving dev.
- **Blocking**: GitHub's **native issue dependencies**: `gh api -X POST repos/{owner}/{repo}/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`. A **database id** comes from `gh api repos/{owner}/{repo}/issues/<n> --jq .id`; it is _not_ the `#number` or `node_id`. `issue_dependencies_summary.blocked_by` counts the open blockers. Where dependencies are not available, put a `Blocked by: #<n>, #<n>` line at the top of the child body. A ticket is unblocked when every blocker is closed.
- **Frontier query**: `gh api --paginate repos/{owner}/{repo}/issues/<map>/sub_issues --jq '.[] | select(.state == "open")'`, then drop any with an open blocker or an assignee; first in map order wins.
- **Claim**: `gh api repos/{owner}/{repo}/issues/<n>/assignees -f "assignees[]=$(gh api user --jq .login)"`, the session's first write.
- **Resolve**: comment with the answer, close the issue, then append a context pointer (gist + link) to the map's Decisions-so-far: `gh api -X PATCH repos/{owner}/{repo}/issues/<map> -F body=@map.md`.
