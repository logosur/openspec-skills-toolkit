---
name: run-spec
description: "Run the unattended OpenSpec pipeline through publication and eligible pre-production deploy."
disable-model-invocation: true
---

# Build spec — unattended OpenSpec run loop (idea → pre-production)

> **Command:** `.cursor/commands/run-spec.md`
> **Rule (L2):** `.cursor/rules/run-spec-openspec-loop.mdc`
> **State file:** `openspec/changes/<slug>/RUN-LOOP.md` (template: `docs/openspec/templates/RUN-LOOP-template.md`)
> **Delegates to:** `prepara-tarea` · `repasa-spec` (gaps → mejora → aplica → gaps) · `ejecuta-tests-reporte` · the project's deploy command (override `## Deploy`)
> **Stack:** resolve every runtime command from the target project — `.cursor/rules/00-openspec-stack-agnostic.mdc`

You are running **run-spec**: drive one OpenSpec change from a plain description to a feature deployed to pre-production **unattended**, stopping only on a blocker of §10, and closing with a machine-readable verdict.

This skill **orchestrates**. It does not re-implement gap analysis, hydration, apply, testing or deploy — each phase is delegated to the canonical skill/command that already owns it.

## Preconditions

| Requirement | Why |
|-------------|-----|
| The target project exposes the **OpenSpec CLI** (`openspec status`, `openspec validate`) | P1–P4 delegate to skills that call it; a missing binary stops the loop with `BLOCKED (openspec CLI unavailable)` rather than an opaque phase failure |
| The project documents its test / E2E / deploy commands (override, docs or `CLAUDE.md`) | P5, P6 and P8 resolve them from there; missing test commands downgrade the run to `READY TO DEPLOY` (§2), a missing deploy command ends P8 at `READY TO DEPLOY (no deploy command)` |

## When to use

| Use `/run-spec` | Use the individual command instead |
|-------------------|------------------------------------|
| "build this feature end to end", "de la idea al deploy" | Only gaps → `/gaps-spec` |
| A new idea + you want it specified, implemented, tested and deployed | Only hydrate → `/mejora-tarea` |
| An existing change you want driven to completion (resume mode) | Only implement → `/aplica-tarea` |
| Paced execution across ticks → `/loop /run-spec <slug>` | Only the review cycle → `/repasa-spec` |

## Phase table (canonical order — never parallel)

| # | Phase | Delegate | Exit gate (read from disk) |
|---|-------|----------|----------------------------|
| **P0** | Parse + state | — | slug valid; `RUN-LOOP.md` created or resumed |
| **P1** | Bootstrap | `prepara-tarea` + description | `proposal.md` + `tasks.md` + `specs/**/spec.md` + `VERIFY.md` exist |
| **P2** | Review pipeline | `repasa-spec` | `GAPS.md` has the pending line; `READY-TO-APPLY.md` exists |
| **P3** | Gap-closure loop | `repasa-spec` × ≤ `max_iter` | gate `PASS` (§4) |
| **P4** | Confirm review | `repasa-spec` (fresh reviewer) | gate still `PASS` |
| **P5** | Feature tests | `ejecuta-tests-reporte` | exit 0 |
| **P6** | Regression | project full tests + E2E | exit 0 (or documented `skipped` → downgrade P8) |
| **P7** | Publish | `git commit` + `git push -u origin <branch>` | branch pushed (or nothing to publish) |
| **P8** | Deploy (pre-production) | the project's deploy command (override `## Deploy`), authorized by the developer's standing order (nothing is asked) | deploy succeeded and verified from outside → `DEPLOYED (pre-production)` |

Phases run **one after another**. A phase starts only when the previous one reached `done`, `skipped`, or a documented `blocked` that does not stop the loop.

---

## P0 — Parse input and open state

### Parse (first line + body)

```text
/run-spec <slug> [--no-deploy] [--max-iter N]
<description line 1>
<description line 2…>
```

| Field | Rule |
|-------|------|
| `slug` | First whitespace-separated token after `run-spec` (optional leading `/`, no `:`). MUST be kebab-case. |
| `--no-deploy` | Optional flag anywhere on line 1. Sets `no_deploy = true`. |
| `--max-iter N` | Optional. `1 ≤ N ≤ 5`; `N > 5` clamps to 5 and is logged. Default **3**. |
| `description` | Everything after line 1, verbatim, newlines preserved. Flags are **never** part of the description. |

**When something is missing, derive it; do not ask:**

| Condition | Action |
|-----------|--------|
| Slug missing or not kebab-case, with a description | Derive a kebab-case slug from the description, say which, go on |
| Nothing on the line | Resume the unfinished change this conversation or `openspec list --json` shows as worked on most recently, say which, go on. With no unfinished change, stop with `BLOCKED (nothing to build)` and create nothing |
| Description empty **and** `openspec/changes/<slug>/` does **not** exist | Use what the conversation or the brief says about it. If neither says anything, `BLOCKED (no description for <slug>)`, and create nothing |
| Description empty **and** the folder exists | **Resume mode** — do not ask |

### Open or create the state file

`openspec/changes/<slug>/RUN-LOOP.md`, from `docs/openspec/templates/RUN-LOOP-template.md`.

- **New run:** create it with every phase `pending`, `iteration: 0`, verdict `RUNNING`.
- **Resume:** validate saved evidence against current inputs. Resume the first incomplete or invalidated phase. Reconcile remote state before retrying any side effect. Keep the attempt history and reset the budget only for explicit restart after exhaustion.
- **Crash-safe:** a phase left `running` is **not** trusted — re-read its exit gate from disk first; if the gate holds, mark it `done` and move on; if not, re-run it.

Write the file **after every phase transition** (start, end, blocker, gate reading). It is the loop's only memory: it must survive context compaction, a new session and paced ticks.

---

## §1 Delegation contract (every phase)

Each phase runs in a **fresh-context subagent** (`Task` tool, general subagent) so the orchestrator's context stays small and each phase re-derives its own facts.

**Exception — P7 (publish) and P8 (deploy to pre-production) run in the main agent**, because they mutate git and run the project deploy command — with its own preflight and any lock on a shared host — which must stay under the main agent, not a subagent.

### Subagent prompt template

```text
Project root: <abs path>. Change slug: <slug>.
Read <skill path> and execute it for this slug exactly as if the user had run `<slash command> <slug>`.
Ignore any "stop here / run the next command in a new message" instruction inside that skill:
you are one phase of an orchestrated pipeline (`run-spec`), the orchestrator continues.
<phase-specific extra instructions>

Return ONLY this report, max 15 lines:
phase_status: done|partial|blocked
evidence: <paths and/or commands with exit codes>
gaps_pending: <int|n/a>
tasks_unchecked: <int|n/a>
tasks_prod_verify: <int|n/a>
blocker: <one line|none>
```

**Never** accept a subagent's claim as a gate result. The orchestrator always re-reads the gate from disk (§4). Resolve mismatches conservatively per §4 before advancing.

---

## §2 Phases

Every repasa-spec delegation runs **one round only**. Pass that limit explicitly. P2 bootstraps the review and P3 owns subsequent rounds. Stop on blockers, even with zero actionable gaps. Pass the previous pending IDs and evidence paths for P3, skip unchanged pre-review work. P4 remains independent.

### P1 — Bootstrap (`prepara-tarea`)

- **Skip** with status `skipped (change prepared)` only when `proposal.md`, `tasks.md`, a `specs/**/spec.md` and a `VERIFY.md` with content are already in `openspec/changes/<slug>/`. A change without its `VERIFY.md` goes through this phase, which completes what is missing and keeps what is written.
- Otherwise delegate to `.cursor/skills/prepara-tarea/SKILL.md` with the verbatim description.
- Its mandatory closing (`Do not implement yet.` / `No implementes todavía.`) is a **phase boundary, not a loop stop** — record `done` and continue.
- **Exit gate:** `proposal.md`, `tasks.md`, at least one `specs/**/spec.md` and `VERIFY.md` with content exist.

### P2 — Review pipeline (`repasa-spec`)

- Delegate to `.cursor/skills/repasa-spec/SKILL.md` (gaps → mejora → aplica → gaps, sequential).
- Extra instruction: *"When you hydrate or apply, tag any task that can only be verified in production with the literal token `[prod-verify]` (see §5)."*
- Implementation does not start while a common piece has no recorded search (`docs/openspec/reuse.md`).
- **Exit gate:** `GAPS.md` contains the canonical pending line; `READY-TO-APPLY.md` exists.
- **Blocked** (no change folder, no `tasks.md` after hydration) → stop the loop with `BLOCKED (<reason>)`.

### P3 — Gap-closure loop

Repeat, at most `max_iter` times:

1. Evaluate the gate (§4). If `PASS` → P3 `done`, go to P4.
2. Otherwise check the shared budget, increment and persist it before running one `repasa-spec` round in a fresh subagent.
3. Compare `(gaps_pending, tasks_unchecked)` with the previous iteration:
   - **identical** → stop, verdict **`NO PROGRESS`** (do not spend the remaining budget);
   - changed → loop again only while budget remains.
4. Budget exhausted with gate still `FAIL` → verdict **`BLOCKED (max-iter reached)`**.

The `max_iter` budget is **shared** with the fix-forward passes of P5 and P6.

### P4 — Confirm review (independent)

One `repasa-spec` in a **fresh-context** subagent, with this extra line in its prompt:

> *"Do not assume any prior result. Re-derive gaps from the spec and the codebase as if you had never seen this change."*

Then re-evaluate the gate from disk:

- `PASS` → P4 `done`, go to P5.
- `FAIL` **and** budget remains → back to P3 (log the return in the iteration log).
- `FAIL` **and** no budget → verdict **`BLOCKED (confirm review found gaps)`**.

P5–P6 require the [test and regression gates](references/tests.md). Read them before delegating P5 or resuming P6. Share the iteration budget, reuse matching evidence and block release on introduced regressions.

P7–P8 require the [publication and deployment procedure](references/release.md) before any publication or deployment. Main agent only. Never include unrelated work. Blocked publication, red suites or absent test evidence preclude deployment.

## §3 State file

Use the P0 template only on creation. Persist phase status (`pending`, `running`, `done`, `skipped`, `blocked`), evidence, budget spent and residuals. Record a fresh attempt separately when explicitly resumed.

## §4 Gate — computed from files, never from prose

Run `python3 <this skill directory>/gate.py "openspec/changes/<slug>"`. Read only its JSON. Exit 0 = PASS, 1 = FAIL, 2 = UNKNOWN. Missing, unreadable or ambiguous inputs and command errors never pass. Repair the input before retrying. Require zero gaps and zero unchecked non-production tasks. A reported blocker also stops advancement.

For gap phases, compare the reported count to the canonical `Gaps pending (mejora + apply): N` on disk. **The more pessimistic value wins:** take `max(file, report)`. A report claiming *fewer* gaps than `GAPS.md` never lowers the count — the file wins. A report claiming *more* (typically the P4 confirm reviewer finding something new) is authoritative: **write those findings into `GAPS.md` first**, then re-read the file, so the gate is never satisfied by discarding a real finding. Either way log `gate mismatch (report <a> / file <b>) → <resolution>` in the iteration log and do not advance until the file and the report agree.

---

## §5 `[prod-verify]` — production-dependent tasks

A task whose verification is only possible in production (PRO host smoke, real payment provider, real mail delivery, production data migration) carries the literal token **`[prod-verify]`** in its `tasks.md` line:

```markdown
- [ ] 8.1 Run the migration on the production database [prod-verify]
```

| Rule | |
|------|--|
| Excluded from `tasks_unchecked` | it never blocks the gate |
| Never auto-checked | only a human flips it |
| Listed verbatim | under **Residual (production)** in `RUN-LOOP.md` and in the final report |
| Applied sparingly | only when a production host, provider or dataset is genuinely required — not for "hard to test locally" |

Other commands ignore the marker: for `/finaliza-spec` and `/archiva-tarea` such a task is still an unchecked task, by design.

---

## §6 Loop budget and convergence

| Knob | Value |
|------|-------|
| `max_iter` | default **3**, `--max-iter N` with `1 ≤ N ≤ 5` (clamped, logged) |
| Consumers of the budget | P3 iterations, P4 → P3 returns, P5/P6 fix-forward passes |
| Convergence guard | `(gaps_pending, tasks_unchecked)` unchanged between two consecutive iterations → **`NO PROGRESS`** |
| Budget exhausted | **`BLOCKED (max-iter reached)`** with the remaining counts and items listed verbatim |

Resume from `RUN-LOOP.md` per P0. A crash or paced tick never resets the budget.

---

## §7 Paced mode

Only when invoked via `/loop`, follow [paced execution](references/paced.md) before the first tick.

## §8 Token budget (mandatory)

| Rule | |
|------|--|
| Read this skill **once** per run | do not re-read it per phase |
| Do **not** read the delegated skills | each subagent reads its own |
| Orchestrator context = the state table | never the full `GAPS.md`, `spec.md` or `tasks.md` |
| Gate checks use `gate.py` | never a full-file read |
| Skip a phase whose exit gate already holds | on resume, and on a satisfied precondition |
| No `.md` outside `openspec/changes/<slug>/` | no analysis reports, no scratch docs |
| Subagent reports | ≤ 15 lines, the 6 fixed keys of §1, nothing else |
| Subagents inside a phase | no agent for a short lookup; one agent per piece with all its questions; a follow-up to the same agent. Fresh-context phases stay |
| Final chat | only the mandatory sections of §9 |

---

## §9 Final report (mandatory shape)

```markdown
## Run loop — <slug>
<phase table copied from RUN-LOOP.md>

## Verification
<commands, exit codes, evidence paths — one line each>

## Residual
<[prod-verify] tasks verbatim · residual gaps · blockers>

## Resumen
<verified facts only>
```

**Last line, verbatim format, nothing after it:**

```text
Run-spec verdict: <VERDICT>
```

`<VERDICT>` ∈ `DEPLOYED (pre-production)` | `READY TO DEPLOY` | `BLOCKED (<reason>)` | `NO PROGRESS`, identical to the verdict stored in `RUN-LOOP.md`.

---

## §10 Stop conditions

| Condition | Action |
|-----------|--------|
| Nothing to build: no slug, no description and no unfinished change | `BLOCKED (nothing to build)` (P0) |
| Missing credentials or human-only access | Finish every task that does not need it, record it (below), then `BLOCKED (<reason>)` |
| OpenSpec CLI unavailable in the target project | `BLOCKED (openspec CLI unavailable)` — name the missing binary |
| Ambiguous product decision | **Not a stop.** Decide from the written sources; if they do not settle it, take the option you would recommend; if you cannot tell, use `panel-de-decision`. Apply it and record it. Only when the panel cannot determine it either and going on could do harm: leave out that piece, record it, finish the rest |
| Ambiguous test failure (spec/code/test disagree) | The specification decides. Only if it says nothing and neither the sources nor a panel settle it: `BLOCKED (ambiguous test failure)` |
| Destructive or hard-to-recover operation without a written authorization | Do **not** do it. Record it, finish everything that does not depend on it; `BLOCKED (<operation> not authorized)` only if the change cannot be completed without it |
| No deploy command in the project | `READY TO DEPLOY (no deploy command)` |
| Deploy fails | Follow the release procedure and report the verified rollback status |
| Explicit user interrupt | Stop, persist state, report progress |

Ordinary fixable failures (a red test, a lint error, a missing import, an unchecked task) are **not** stop conditions — fix forward within the budget.

**To record** is to note it where the developer will see it, without stopping for an answer: a decision with `ask-queue decide`, and something only he can authorize or provide with `ask-queue add` and the default «No hacerlo». Where that tool is not installed, in `RUN-LOOP.md` and the final report.

Every blocker appears in **both** `RUN-LOOP.md` and the final report. Partial state is never hidden.

---

## §11 Related

| Path | Role |
|------|------|
| `.cursor/commands/run-spec.md` | Slash command entry point |
| `.cursor/skills/prepara-tarea/SKILL.md` | P1 |
| `.cursor/skills/repasa-spec/SKILL.md` | P2, P3, P4 |
| `.cursor/commands/ejecuta-tests-reporte.md` | P5 |
| `.cursor/rules/openspec-e2e-regression-guard.mdc` | P5/P6 failure classification |
| `.cursor/skills/multiagente/SKILL.md` | Unattended orchestration contract |
| `.cursor/rules/00-openspec-stack-agnostic.mdc` | Resolve project test/E2E/deploy commands |
| `docs/openspec/templates/RUN-LOOP-template.md` | State file template |
| `/verifica-tarea`, `/harness-spec` | Deeper verification — optional, **after** the loop |
| `/finaliza-spec`, `/archiva-tarea` | Commit + archive — manual, **after** the loop |
