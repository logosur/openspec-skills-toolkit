---
name: run-spec
description: "Top-level OpenSpec run loop — unattended from idea to a published branch (prepara → repasa → gap-closure loop → confirm review → feature tests → regression → commit + push), then a deploy to pre-production with the project's documented command, asking nothing — production is pre-production until the developer says otherwise; in a supervised or excluded project the run ends at READY TO DEPLOY. Auto-invoke on /run-spec, build spec, construye la spec entera, de la idea al deploy, loop openspec completo."
disable-model-invocation: true
---

# Build spec — unattended OpenSpec run loop (idea → pre-production)

> **Command:** `.cursor/commands/run-spec.md`
> **Rule (L2):** `.cursor/rules/run-spec-openspec-loop.mdc`
> **State file:** `openspec/changes/<slug>/RUN-LOOP.md` (template: `docs/openspec/templates/RUN-LOOP-template.md`)
> **Delegates to:** `prepara-tarea` · `repasa-spec` (gaps → mejora → aplica → gaps) · `ejecuta-tests-reporte` · the project's deploy command (override `## Deploy`)
> **Stack:** resolve every runtime command from the target project — `.cursor/rules/00-openspec-stack-agnostic.mdc`

You are running **run-spec**: drive one OpenSpec change from a plain description to a feature deployed to pre-production **unattended**, stopping only on a real blocker, and closing with a machine-readable verdict.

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
| **P1** | Bootstrap | `prepara-tarea` + description | `proposal.md` + `tasks.md` + `specs/**/spec.md` exist |
| **P2** | Review pipeline | `repasa-spec` | `GAPS.md` has the pending line; `READY-TO-APPLY.md` exists |
| **P3** | Gap-closure loop | `repasa-spec` × ≤ `max_iter` | gate `PASS` (§4) |
| **P4** | Confirm review | `repasa-spec` (fresh reviewer) | gate still `PASS` |
| **P5** | Feature tests | `ejecuta-tests-reporte` | exit 0 |
| **P6** | Regression | project full tests + E2E | exit 0 (or documented `skipped` → downgrade P7) |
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

**Clarification rules (ask once, then stop):**

| Condition | Action |
|-----------|--------|
| Slug missing or not kebab-case | Ask once for a kebab-case slug — stop, create nothing |
| Description empty **and** `openspec/changes/<slug>/` does **not** exist | Ask once for the description — stop |
| Description empty **and** the folder exists | **Resume mode** — do not ask |

### Open or create the state file

`openspec/changes/<slug>/RUN-LOOP.md`, from `docs/openspec/templates/RUN-LOOP-template.md`.

- **New run:** create it with every phase `pending`, `iteration: 0`, verdict `RUNNING`.
- **Resume:** read it, keep `iteration`, and start at the **first phase whose status is not `done`/`skipped`**. Never re-run a `done` phase.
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

**Never** accept a subagent's claim as a gate result. The orchestrator always re-reads the gate from disk (§4). On mismatch, **the file wins** and the mismatch is logged in `RUN-LOOP.md`.

---

## §2 Phases

### P1 — Bootstrap (`prepara-tarea`)

- **Skip** with status `skipped (proposal exists)` when `openspec/changes/<slug>/proposal.md` is already on disk.
- Otherwise delegate to `.cursor/skills/prepara-tarea/SKILL.md` with the verbatim description.
- Its mandatory closing (`Do not implement yet.` / `No implementes todavía.`) is a **phase boundary, not a loop stop** — record `done` and continue.
- **Exit gate:** `proposal.md`, `tasks.md` and at least one `specs/**/spec.md` exist.

### P2 — Review pipeline (`repasa-spec`)

- Delegate to `.cursor/skills/repasa-spec/SKILL.md` (gaps → mejora → aplica → gaps, sequential).
- Extra instruction: *"When you hydrate or apply, tag any task that can only be verified in production with the literal token `[prod-verify]` (see §5)."*
- **Exit gate:** `GAPS.md` contains the canonical pending line; `READY-TO-APPLY.md` exists.
- **Blocked** (no change folder, no `tasks.md` after hydration) → stop the loop with `BLOCKED (<reason>)`.

### P3 — Gap-closure loop

Repeat, at most `max_iter` times:

1. Evaluate the gate (§4). If `PASS` → P3 `done`, go to P4.
2. Otherwise run one `repasa-spec` iteration in a fresh subagent, `iteration += 1`, persist.
3. Compare `(gaps_pending, tasks_unchecked)` with the previous iteration:
   - **identical** → stop, verdict **`NO PROGRESS`** (do not spend the remaining budget);
   - improved → loop again while budget remains.
4. Budget exhausted with gate still `FAIL` → verdict **`BLOCKED (max-iter reached)`**.

The `max_iter` budget is **shared** with the fix-forward passes of P5 and P6.

### P4 — Confirm review (independent)

One `repasa-spec` in a **fresh-context** subagent, with this extra line in its prompt:

> *"Do not assume any prior result. Re-derive gaps from the spec and the codebase as if you had never seen this change."*

Then re-evaluate the gate from disk:

- `PASS` → P4 `done`, go to P5.
- `FAIL` **and** budget remains → back to P3 (log the return in the iteration log).
- `FAIL` **and** no budget → verdict **`BLOCKED (confirm review found gaps)`**.

### P5 — Feature tests

- Delegate to `.cursor/commands/ejecuta-tests-reporte.md` — the **narrowest** project test command that covers the change (derived from `tasks.md` + `specs/**`).
- Exit 0 → `done` (record the exact command and exit code).
- Non-zero → classify per `.cursor/rules/openspec-e2e-regression-guard.mdc`:

| Classification | Action |
|----------------|--------|
| Application regression | Fix forward via `aplica-tarea` (consumes budget), re-run |
| Outdated test, spec agrees | Update the test to match the spec, re-run |
| Legitimate behaviour change | Update the **spec first**, then the test, re-run |
| Ambiguous | Verdict **`BLOCKED (ambiguous test failure)`** — do not guess |

- Project documents no test command → `skipped (no project test command)`.
- Test command documented but the environment cannot run it (container bound to another working tree, service down, runner missing) → **`blocked`** → `BLOCKED (test environment unavailable)`, naming the command and the reason. **Never a skip**: a run with no test signal must not look like a clean one.
- **Never** relax, skip or delete an assertion to obtain green.

### P6 — Regression

- Run the project's **full** test command and E2E suite as documented in its override or docs.
- Same classification and fix-forward rules as P5.
- No full test/E2E command documented → `skipped (no regression signal)` **and** P8 is downgraded: the run still publishes (P7) and ends with **`READY TO DEPLOY`** without deploying.
- **Classify every P6 failure against the branch's base commit**: a test that also fails at the base, in code this run never touched, is **pre-existing** — record it, report it verbatim, let P7 publish, and do **not** run P8. A failure this run introduced blocks both. Prove the classification (the base's own result, or that the failing test depends on nothing the run changed); never assume it.
- The loop **never** reaches P7 with P5 red or with a regression it introduced, and **never** reaches P8 with any red suite.

### P7 — Publish (commit + push the current branch, main agent)

Runs when P5 and P6 are `done`. This is the loop's **only** git mutation.

1. Inspect the tree so the message is accurate: `git status -sb`, `git diff --stat`.
2. **Clean tree already in sync with its upstream** → `skipped (nothing to publish)`.
3. **Current branch is the project's production branch** (`main` by default, or whatever the project override or docs name) → make **no** git mutation, record `blocked (on production branch)`, and carry that fact into the P8 record as its first line.
4. **Look at what you are about to stage** (`git status --porcelain`). Files that are not part of this change's declared Impact — unrelated edits, another session's work, build artefacts, caches, generated bundles — MUST NOT be swept in: if the project ignores them, fine; otherwise stage only the change's own paths (`git add <paths>`), and when the split is not obvious **ask** which files belong in the commit before staging anything.
5. Commit with one English imperative message (first line ≤ 72 chars) naming the change, then `git push -u origin <current-branch>`.
6. Record the staged file list as P7 evidence, so what was published is visible without re-running git.
7. Record the commit hash, subject and pushed branch as P7 evidence.

**Authorization:** invoking `/run-spec` authorizes exactly this commit and this push, and nothing else. **Never** merge, rebase, cherry-pick, tag, force-push, or push any branch other than the current one. P7 runs even with `--no-deploy` — publishing is independent of deploying.

### P8 — Deploy to pre-production (main agent)

> A project's "deploy to production" is, by the developer's standing order, a deploy to **pre-production** until he says
> otherwise in writing, and that order is the approval the old P8 dialog used to ask for: P8 opens **no dialog** and
> asks nothing. The order belongs to the developer's own global rules or to the project's docs (override `## Deploy`),
> never to this toolkit; where neither documents it, nothing is deployed and the run ends at `READY TO DEPLOY`.

Decide in this order (first row that matches wins):

| Situation | Action |
|-----------|--------|
| `no_deploy = true` | **`READY TO DEPLOY`** (P7 already published) |
| The session is **supervised** (a supervisor owns the deploy, by a lock in the repo or because the brief says so) | Do **not** deploy: the supervisor does. End with **`READY TO DEPLOY`** |
| The project is **excluded** from unattended deploys (the project's own docs or override say so, or the developer's rules list it) | No deploy: **`READY TO DEPLOY`**, and the deploy is left to the developer as a decision, with "do not do it" as the default |
| No project deploy command | **`READY TO DEPLOY (no deploy command)`**: the missing command is reported as data and nothing waits |
| No standing written order authorizes an unattended deploy of this project | **`READY TO DEPLOY`** + print the exact command to run |
| Otherwise | Deploy, as below |

**Deploying:**

1. Run the project's documented deploy command (override `## Deploy`, or its docs) in the main agent, exactly as a
   developer would. Its safeguards run and are **not** asked about: the backup or copy its runbook requires before a
   migration, the dry run if there is one, any lock that serializes deploys of a shared host, and verification from
   outside (URL, HTTP code, the function touched).
2. Deploy succeeded and verified from outside → **`DEPLOYED (pre-production)`**, with the URL and what was verified.
3. Deploy failed → go back to the last deployed commit (the marker the project keeps, or its documented rollback),
   quote the decisive log line, and end with **`BLOCKED (deploy failed, reverted)`**.

The loop never runs FTP, SSH or a CI dispatch of its own beyond what the project's deploy command does.

**Prohibited:** deploying a project that is excluded or a supervised session; skipping a safeguard of the project's
runbook; reaching a nicer verdict by deploying with a red suite.

---

## §3 State file schema (`RUN-LOOP.md`)

```markdown
# RUN LOOP — <slug>

| Key | Value |
|-----|-------|
| slug | <slug> |
| mode | inline \| paced |
| no_deploy | true \| false |
| max_iter | <N> |
| iteration | <n> |
| started | <ISO8601> |
| updated | <ISO8601> |
| verdict | RUNNING \| DEPLOYED (pre-production) \| READY TO DEPLOY \| BLOCKED (<reason>) \| NO PROGRESS |

## Phases

| Phase | Delegate | Status | Evidence | Updated |
|-------|----------|--------|----------|---------|
| P0 parse+state | — | done | slug=<slug>, flags=… | … |
| P1 bootstrap | prepara-tarea | pending | | |
| P2 review | repasa-spec | pending | | |
| P3 gap-closure | repasa-spec ×N | pending | | |
| P4 confirm | repasa-spec (fresh) | pending | | |
| P5 feature tests | ejecuta-tests-reporte | pending | | |
| P6 regression | project tests + E2E | pending | | |
| P7 publish | git commit + push | pending | | |
| P8 deploy (pre-production) | project deploy command (no dialog) | pending | | |

## Gate (last reading)

| Metric | Value |
|--------|------:|
| gaps_pending | <int> |
| tasks_unchecked | <int> |
| tasks_prod_verify | <int> |
| result | PASS \| FAIL \| UNKNOWN |

## Iteration log

| Iter | Phase | gaps_pending | tasks_unchecked | Note |
|------|-------|-------------:|----------------:|------|

## Deploy (pre-production)

<!-- command run, safeguards, verification from outside, or why P8 was skipped (supervised, excluded, --no-deploy) -->

## Residual (production)

<!-- verbatim [prod-verify] task lines -->
```

Status values: `pending` · `running` · `done` · `skipped` · `blocked`.

---

## §4 Gate — computed from files, never from prose

```bash
C=openspec/changes/<slug>

gaps_pending=$(grep -E '^\*{0,2}Gaps pending \(mejora \+ apply\): [0-9]+\*{0,2}$' "$C/GAPS.md" 2>/dev/null | tail -1 | grep -oE '[0-9]+' | tail -1)
tasks_unchecked=$(grep -E '^[[:space:]]*- \[ \]' "$C/tasks.md" 2>/dev/null | grep -vc '\[prod-verify\]')
tasks_prod_verify=$(grep -E '^[[:space:]]*- \[ \]' "$C/tasks.md" 2>/dev/null | grep -c '\[prod-verify\]')
```

| Condition | Result |
|-----------|--------|
| `gaps_pending == 0` **and** `tasks_unchecked == 0` | **PASS** |
| Either is `> 0` | **FAIL** |
| `GAPS.md` missing, or the canonical line absent (`gaps_pending` empty) | **UNKNOWN** → treated as **FAIL**; the next `repasa-spec` iteration regenerates the line |

The phase subagent must end its report with the same canonical line. **The more pessimistic value wins:** take `max(file, report)`. A report claiming *fewer* gaps than `GAPS.md` never lowers the count — the file wins. A report claiming *more* (typically the P4 confirm reviewer finding something new) is authoritative: **write those findings into `GAPS.md` first**, then re-read the file, so the gate is never satisfied by discarding a real finding. Either way log `gate mismatch (report <a> / file <b>) → <resolution>` in the iteration log and do not advance until the file and the report agree.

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

A stopped loop is **resumable**: running `/run-spec <slug>` again picks up from `RUN-LOOP.md` with a fresh budget.

---

## §7 Paced mode (`/loop`)

Default is **inline**: all phases in one turn.

**Paced** is the developer running `/loop /run-spec <slug>` (dynamic mode, no interval). Per tick:

1. Read `RUN-LOOP.md`.
2. Execute **at most one** phase (or one P3 iteration).
3. Persist state.
4. Arm the next wake-up with the Cursor `/loop` **monitored shell output** mechanism — a unique sentinel per loop and the prompt in the JSON payload:

```bash
sleep <seconds>
echo 'AGENT_LOOP_WAKE_build_spec_<slug> {"prompt":"/run-spec <slug>"}'
```

| Situation | Sentinel armed? | Delay |
|-----------|-----------------|-------|
| A phase advanced the state | yes | short (the next phase can start immediately) |
| Waiting on an external signal (deploy CI, remote queue) | yes | matched to that wait (e.g. ~480 s for an ~8 min CI) |
| Terminal verdict reached (`DEPLOYED (pre-production)`, `READY TO DEPLOY`, `BLOCKED`, `NO PROGRESS`) | **no** — stop, kill any watcher PID | — |

- The payload `prompt` is the same `/run-spec <slug>` text, verbatim, every tick.
- Use a unique sentinel per slug so unrelated loops do not collide; do not create duplicate sleepers.
- In **Claude Code** the equivalent contract uses `ScheduleWakeup` (`noop`, `stop`, `prompt`, `delaySeconds` clamped 60–3600) instead of a shell sentinel; never schedule short polls for harness-tracked subagents.
- If no wake-up primitive is available, **say so** and run inline.

---

## §8 Token budget (mandatory)

| Rule | |
|------|--|
| Read this skill **once** per run | do not re-read it per phase |
| Do **not** read the delegated skills | each subagent reads its own |
| Orchestrator context = the state table | never the full `GAPS.md`, `spec.md` or `tasks.md` |
| Gate checks are `grep`/`tail` | never a full-file read |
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
| Missing/invalid slug, or missing description on a new change | Ask once — stop |
| Missing credentials or human-only access | `BLOCKED (<reason>)` |
| OpenSpec CLI unavailable in the target project | `BLOCKED (openspec CLI unavailable)` — name the missing binary |
| Ambiguous product decision that cannot be inferred safely | `BLOCKED (ambiguous …)` |
| Ambiguous test failure (spec/code/test disagree) | `BLOCKED (ambiguous test failure)` |
| Destructive or high-risk operation needing confirmation | `BLOCKED` — ask, never assume |
| No deploy command in the project | `READY TO DEPLOY (no deploy command)` |
| Deploy fails | Revert to the last deployed commit → `BLOCKED (deploy failed, reverted)` |
| Explicit user interrupt | Stop, persist state, report progress |

Ordinary fixable failures (a red test, a lint error, a missing import, an unchecked task) are **not** stop conditions — fix forward within the budget.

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
