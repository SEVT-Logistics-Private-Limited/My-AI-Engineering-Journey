# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

This is a **multi-context** repo: every project in `projects/` is a context of its own.

## Before exploring, read these

- **`CONTEXT-MAP.md`** at the repo root: it points at one `CONTEXT.md` per project. Read each one relevant to the topic.
- **`docs/adr/`** for decisions about the whole repo, and **`projects/<name>/docs/adr/`** for those of one project. Read ADRs that touch the area you're about to work in.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

**Older decisions** are in the projects' own docs, such as `docs/design.md`, `docs/PLAN.md` and `docs/stage1_decision_record.md`. They count like ADRs. Link to them, don't copy them.

## File structure

```
/
├── CONTEXT-MAP.md                     ← points at each project's CONTEXT.md
├── docs/adr/                          ← decisions about the whole repo
└── projects/
    ├── house-fetch/
    │   ├── CONTEXT.md
    │   └── docs/adr/                  ← decisions of this project
    └── pickplace-abcd/
        ├── CONTEXT.md
        └── docs/adr/
```

A project's `CONTEXT.md` and ADRs change in a pull request of that project: one project per PR.

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in the project's `CONTEXT.md`. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_
