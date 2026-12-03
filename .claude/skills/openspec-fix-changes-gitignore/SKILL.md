---
name: openspec-fix-changes-gitignore
description: "Decides from their content whether an OpenSpec change or E2E spec is ticket-scoped fix evidence (gitignored) or a product feature (versioned), and asks when it is mixed; optional, paths adapted per application repo. Use when about to git add an openspec/changes/<slug>/ folder or a ticket-scoped E2E spec (gitignore artefactos)."
---

# OpenSpec and E2E fix artifacts — gitignore by content (optional)

**Optional skill.** Copy into an **application repo** and adapt E2E paths to the project's own (`## Browser and E2E` of `.claude/toolkit-override/openspec.md`). Not required for the toolkit itself.

Decide **version** vs **ignore** by reading content:

1. Changes under `openspec/changes/<slug>/`
2. E2E specs under your project's test tree when they are **ticket-scoped fix evidence**, not canonical product regression.

When in doubt → ask the developer. Do not assume from slug alone (`fix-*`, `mejora-*`, `add-*`).

## OpenSpec — read first

1. `openspec/changes/<slug>/proposal.md`
2. `openspec/changes/<slug>/specs/**/spec.md`
3. `design.md`, `tasks.md`, `VERIFY.md` when present

## E2E — read first

1. The full E2E spec file body
2. Matching OpenSpec change for the same ticket
3. Project README distinguishing **canonical CI suite** vs **local ticket evidence**

## Classify as **fix** → gitignore

**OpenSpec change** when it restores broken behavior, does not add a new product capability, and cites QA/defects.

**E2E spec** when it is primarily ticket evidence (screenshots, DOM dumps, one-off env vars), not a reusable CI contract.

```gitignore
/openspec/changes/<slug>/
/<e2e dir>/<ticket-scoped>.spec.<ext>
```

## Classify as **feature** → version

New capability, stable API/flow, canonical E2E regression for CI.

## Always local (typical)

- `openspec/changes/**/evidence/`
- The E2E runner's output folders (test results, HTML reports), output JSON

## Agent obligation

Before `git add` under classified paths: read content, update `.gitignore` for fix-only artefacts, ask when mixed fix+feature.

## Example table

| Artefact | Signal | Decision |
|----------|--------|----------|
| `add-rest-api` + spec | New public API | Feature → version |
| `fix-checkout-validation` | QA defects, existing flow | Fix → ignore (optional) |
| `checkout-happy-path` E2E spec | Canonical CI flow | Feature → version |
