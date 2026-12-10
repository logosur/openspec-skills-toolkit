---
description: "Top layer — drive one OpenSpec change from idea to a published branch unattended (prepara → repasa → gap-closure loop → confirm → tests → regression → commit + push), then deploy to pre-production with the project's documented command, asking nothing — in a supervised or excluded project it ends at READY TO DEPLOY"
argument-hint: "[slug] [--no-deploy] [--max-iter N]"
---

# Build spec (OpenSpec top-level loop)

You are running **run-spec**: take a plain description and drive it to a feature deployed to pre-production **unattended**, stopping only on a real blocker.

## Mandatory (this turn)

1. Read **`.claude/skills/run-spec/SKILL.md`** in the same turn **before** executing any phase.
2. Create or resume the state file **`openspec/changes/<slug>/RUN-LOOP.md`**.
3. Execute phases P0 → P8 in order, one at a time, each delegated to its canonical skill in a fresh-context subagent (publish and the pre-production deploy run in the main agent).
4. Close with the mandatory report and the canonical last line `Run-spec verdict: <VERDICT>`.

## Invocation

```text
/run-spec [slug]
[descripción del problema o de la feature]
```

Examples:

```text
/run-spec live-eta
Mostrar el ETA en vivo en la tarjeta, recalculado en cada poll.
```

```text
/run-spec live-eta --no-deploy --max-iter 2
Mostrar el ETA en vivo en la tarjeta.
```

```text
/run-spec live-eta
```

The third form is **resume mode**: the change already exists, so no description is required and the loop continues from `RUN-LOOP.md`.

## Parsing

| Field | Rule |
|-------|------|
| `slug` | First whitespace-separated token after `run-spec` (optional leading `/`, no `:`). MUST be kebab-case. |
| `--no-deploy` | Skip the deploy and end at `READY TO DEPLOY`. P7 still commits and pushes the current branch. |
| `--max-iter N` | Gap-closure budget, `1 ≤ N ≤ 5` (above 5 clamps to 5 and is logged). Default **3**. |
| description | All lines after line 1, verbatim. Flags are never part of it. |

Ask **once** and stop when: the slug is missing or not kebab-case; or the description is empty **and** `openspec/changes/<slug>/` does not exist.

## Phases

| # | Phase | Delegate | Exit gate |
|---|-------|----------|-----------|
| P0 | Parse + state | — | slug valid; `RUN-LOOP.md` created or resumed |
| P1 | Bootstrap | `/prepara-tarea <slug>` + description | proposal + tasks + specs on disk (skipped if `proposal.md` exists) |
| P2 | Review pipeline | `/repasa-spec <slug>` | `GAPS.md` pending line + `READY-TO-APPLY.md` |
| P3 | Gap-closure loop | `/repasa-spec <slug>` × ≤ `max_iter` | `gaps_pending = 0` **and** 0 unchecked tasks without `[prod-verify]` |
| P4 | Confirm review | `/repasa-spec <slug>` (fresh reviewer) | gate still passes |
| P5 | Feature tests | `/ejecuta-tests-reporte <slug>` | exit 0 |
| P6 | Regression | project full tests + E2E | exit 0 (none documented → downgrades P7) |
| P7 | Publish | `git commit` + `git push -u origin <branch>` | branch pushed (or nothing to publish) |
| P8 | Deploy (pre-production) | the project's deploy command (override `## Deploy`; nothing is asked) | deploy succeeded and verified from outside → `DEPLOYED (pre-production)` |

Inner "stop here, run the next command in a new message" lines of the delegated skills are **overridden** inside this loop — same pipeline override as `/repasa-spec`.

## Gate and `[prod-verify]`

The gap-closure gate is read from disk, never from an agent's prose:

- `gaps_pending` — the last `Gaps pending (mejora + apply): N` line in `GAPS.md`.
- `tasks_unchecked` — unchecked `tasks.md` lines **without** the literal token `[prod-verify]`.
- `tasks_prod_verify` — unchecked lines **with** it: never blocking, never auto-checked, always listed verbatim in the final report.

## Git and deploy

**Publish (P7) and the pre-production deploy (P8) are both automatic, with the exceptions below.**

Invoking `/run-spec` authorizes exactly **one** git mutation: committing the pending work and pushing the **current** branch (`git push -u origin <branch>`). The loop never merges, rebases, tags, force-pushes, or pushes another branch, and it makes no git mutation at all on the project's production branch.

P8 opens **no dialog**. A project's "deploy to production" is, by the developer's standing order, a deploy to **pre-production**, and that order (kept in the developer's global rules or in the project's docs, never in this toolkit) is the approval. If the session is **supervised** (a supervisor owns the deploy), the project is **excluded** from unattended deploys, no standing order covers it, or `--no-deploy` is set, the loop ends at `READY TO DEPLOY` and the deploy is left to whoever owns it. Otherwise it runs the project's documented deploy command (override `## Deploy`) with its own safeguards (backup, dry run, runbook, any lock on a shared host, verification from outside). If the deploy fails it goes back to the last deployed commit and quotes the decisive log line.

| Situation | Verdict |
|-----------|---------|
| Deploy succeeded and verified from outside | `DEPLOYED (pre-production)` |
| Supervised session, excluded project, no standing order, or `--no-deploy` | `READY TO DEPLOY` |
| Deploy failed and was reverted | `BLOCKED (deploy failed, reverted)` |
| No project deploy command | `READY TO DEPLOY (no deploy command)` |

## Paced mode

`/loop /run-spec <slug>` runs **one phase per tick** and yields with `ScheduleWakeup` semantics (`noop`, `stop`, `prompt`, `delaySeconds` matched to what is actually awaited). Cursor uses its own `/loop` monitored-shell mechanism. Without a wake-up primitive the loop says so and runs inline.

## Output

`## Run loop — <slug>` (phase table) → `## Verification` → `## Residual` → `## Resumen`, and the last line, verbatim:

```text
Run-spec verdict: DEPLOYED (pre-production) | READY TO DEPLOY | BLOCKED (<reason>) | NO PROGRESS
```

## Relation

| Command | Role |
|---------|------|
| `/run-spec <slug>` | **Top layer** — idea → published branch, unattended, deployed to pre-production (or `READY TO DEPLOY` if supervised or excluded) |
| `/repasa-spec <slug>` | Layer below — one review-and-apply cycle (P2/P3/P4 here) |
| `/prepara-tarea`, `/gaps-spec`, `/mejora-tarea`, `/aplica-tarea` | Individual phases — do not chain them by hand while `run-spec` is running |
| `/ejecuta-tests-reporte`, `/verifica-tarea`, `/harness-spec` | Tests and deeper verification |
| `/finaliza-spec`, `/archiva-tarea` | Commit + archive — manual, after the loop |
