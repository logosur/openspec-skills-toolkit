---
name: openspec-e2e-regression-guard
description: "Protect E2E assertions. Use when a browser regression conflicts with the specification."
---

# OpenSpec + E2E Regression Guard

OpenSpec is the **source of truth** for expected application behavior. E2E tests are the **executable verification** of OpenSpec behavior. This skill protects against silently weakening tests to hide regressions.

Resolve the project's E2E suite paths and run commands from the project's toolkit override or docs (see `.claude/skills/00-openspec-stack-agnostic/SKILL.md`) — do not assume any layout.

## Mandatory workflow when changing application code

1. Identify affected user flows, screens, routes, forms, permissions, async paths and side effects.
2. Find the related OpenSpec spec (`openspec/changes/*/specs/**/spec.md` or promoted `openspec/specs/**`). If none exists for the affected behavior, **create or propose one before** changing E2E tests.
3. Run or reason about the relevant E2E tests.
4. If an E2E test fails, classify the failure as exactly one of:
   - **application regression**
   - **legitimate behavior change already reflected in OpenSpec**
   - **outdated or incomplete test**
   - **ambiguous case** (OpenSpec does not say, or contradicts itself)

## Strict rules

1. Never weaken, delete, skip, or rewrite E2E assertions only to make tests pass.
2. Never update E2E tests in a way that contradicts OpenSpec.
3. Never change OpenSpec silently to match a broken implementation.
4. If code behavior differs from OpenSpec, **assume regression** unless there is explicit evidence of an intended change.
5. If behavior is intentionally changed: update OpenSpec **first**, then the E2E tests.
6. If the expected behavior is unclear, settle it with written sources in this order: OpenSpec, the project's rules and documented decisions, the behavior before the change. Record the decision in the change (`design.md`).
7. If they do not settle it, take the reversible option: keep the assertion and the previous behavior, and record the doubt. Never resolve a doubt by weakening a test.
8. Do not remove E2E coverage unless equivalent or stronger coverage is added.
9. Prefer stable selectors: `data-testid`, accessible roles, labels, ARIA — framework-specific stable hooks when documented.
10. Avoid fragile selectors: CSS classes alone, DOM tree depth/nth, generated ids, purely visual text as the sole anchor.

## Coverage (maximum, measurable)

- The inventory of flows must be **exhaustive** (derived from project routing/form/permission sources documented in the override or project docs); a **drift guard** fails if a source surface is missing from inventory when the project defines one.
- The audit passes only when **every applicable in-scope dimension** has a passing scenario, and every exclusion is listed with a reason. No silent gaps.

## Required report after changes

Always report: affected OpenSpec specs, affected E2E tests, behavior added/removed, assertions added/removed, possible regressions, and the doubts settled: what was decided, with which source and how it is undone.

## Golden rule

Implementation must conform to OpenSpec. Tests must verify OpenSpec. If implementation, tests and OpenSpec disagree, **do not silently resolve the conflict** — name the disagreement, apply the strict rules above and report what was decided.

## Related

- Principles: tests encode the spec and the code adapts to correct tests, not the reverse; every claim of «verified» carries real evidence. The project's own test-first and verification policies (override `## Project rules`) add to these.
- `.claude/skills/openspec-fix-changes-gitignore/SKILL.md` — version product regression specs; gitignore fix/evidence-only specs.
- `.claude/skills/00-openspec-stack-agnostic/SKILL.md` — resolve E2E paths/commands per project.
