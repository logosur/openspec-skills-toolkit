# Claude Code skills (OpenSpec toolkit)

**Stack-agnostic** Claude Code Agent Skills under this tree. Each skill is a folder containing **`SKILL.md`**. Resolve runtime commands (tests, URLs, auth) from the **target project's** toolkit override (`toolkit-override/openspec.md`) or docs — see [`00-openspec-stack-agnostic/SKILL.md`](00-openspec-stack-agnostic/SKILL.md).

## OpenSpec workflow — mapa OPSX core → alias ES

| OPSX `core` command | ES alias (command) | Invoke | Purpose |
|---------------------|-------------------|--------|---------|
| `openspec propose` | `prepara-tarea` | `/prepara-tarea` | Bootstrap change: EXPLORE → PROPOSE → HYDRATE → VERIFY (no product code). |
| `openspec explore` | — / `opsx-explore` | `/opsx-explore` | Explore mode — thinking / investigation, no implementation. |
| `openspec apply` | `aplica-tarea` | `/aplica-tarea` | Implement tasks from `tasks.md`. |
| `openspec sync` | `mejora-tarea` | `/mejora-tarea` | Hydrate artefacts until READY TO APPLY. |
| — | `openspec-gap-analysis` | `/gaps-spec` **or NL** (`analiza gaps`, `casuísticas faltantes`, …) | Honest gap loop (≤5 iter) → `GAPS.md`; Mode A (change-id) or Mode B (ad-hoc objective); no implementation. |
| — | `repasa-spec` | `/repasa-spec <slug>` **or NL** (`repasa la spec`, `full openspec pipeline`, …) | Sequential pipeline: gaps → hydrate → apply → gaps (multiagent, slug mandatory). |
| — | `run-spec` | `/run-spec <slug>` + description | **Top layer** — unattended idea → published branch: prepara → repasa → gap-closure loop → confirm review → feature tests → regression → publish, then **deploys to pre-production** with the project's documented command, asking nothing (an excluded project, or a change whose mission another session carries, ends at `READY TO DEPLOY`). |
| `openspec archive` | `archiva-tarea` | `/archiva-tarea` | Archive a completed change. |

## OpenSpec CLI skills (`openspec/`)

Grouped under **`openspec/`**:

| Folder | Purpose |
|--------|---------|
| [`openspec/openspec-explore/`](openspec/openspec-explore/SKILL.md) | Explore mode — thinking / investigation, no implementation. |
| [`openspec/openspec-propose/`](openspec/openspec-propose/SKILL.md) | Propose a new change (`openspec new change`, artefacts in order). |
| [`openspec/openspec-apply-change/`](openspec/openspec-apply-change/SKILL.md) | Apply / implement from `tasks.md`. |
| [`openspec/openspec-archive-change/`](openspec/openspec-archive-change/SKILL.md) | Archive a completed change. |

## Gap analysis skill

| Folder | Invoke | Purpose |
|--------|--------|---------|
| [`openspec-gap-analysis/`](openspec-gap-analysis/SKILL.md) | `/gaps-spec` **or NL** | Honest multiagent gap analysis → `GAPS.md`. **Mode A:** change-id in message. **Mode B:** objective without slug → ad-hoc scaffold. No product code. |

Command entry point: [`.claude/commands/gaps-spec.md`](../commands/gaps-spec.md).

## Full pipeline (`/repasa-spec`)

| Folder / command | Invoke | Purpose |
|------------------|--------|---------|
| [`repasa-spec/`](repasa-spec/SKILL.md) | `/repasa-spec <slug>` **or NL** | Run the full review-and-apply cycle **in strict order**: (1) `/gaps-spec`, (2) `/mejora-tarea`, (3) `/aplica-tarea`, (4) `/gaps-spec`. Unattended multiagent orchestration — **never parallel phases**. Slug required (Mode A only). |
| `repasa-spec` (command) | `/repasa-spec my-other-change` | Shortcut for «repasa la spec» / «full openspec pipeline». |

Command entry point: [`.claude/commands/repasa-spec.md`](../commands/repasa-spec.md).

## Top layer (`/run-spec`)

| Folder / command | Invoke | Purpose |
|------------------|--------|---------|
| [`run-spec/`](run-spec/SKILL.md) | `/run-spec <slug>` + description | Drive **one** change from a plain description to a feature deployed to pre-production, unattended: P1 `prepara-tarea` → P2 `repasa-spec` → P3 gap-closure loop (≤ `--max-iter`, default 3) → P4 independent confirm review → P5 feature tests → P6 regression → P7 publish (commit + push current branch) → P8 deploy to pre-production (the project's deploy command, override `## Deploy`, under the developer's standing order; nothing is asked). |
| `run-spec` (command) | `/run-spec live-eta --no-deploy` | Same loop, skipping the deploy; the branch is still committed and pushed. |

| Mechanism | Detail |
|-----------|--------|
| Gate | Read from disk — `Gaps pending (mejora + apply): 0` in `GAPS.md` **and** no unchecked `tasks.md` item. A subagent's claim never decides it; on mismatch the file wins. |
| `[prod-verify]` | Literal token on a task line verifiable only in production: excluded from the gate, never auto-checked, listed verbatim in the final report. |
| State | `openspec/changes/<slug>/RUN-LOOP.md` (template: [`RUN-LOOP-template.md`](../../docs/openspec/templates/RUN-LOOP-template.md)) — written after every phase, so the loop resumes across compaction, sessions and `/loop` ticks. |
| Budget | `--max-iter N` (1–5, default 3), shared with test fix-forward passes; identical counts twice in a row → `NO PROGRESS`. |
| Paced mode | `/loop /run-spec <slug>` — one phase per tick. |
| Git | One authorized mutation: commit + push of the **current** branch. No merge, rebase, tag, force-push or other branch; nothing at all on the production branch. |
| Deploy (pre-production) | **No dialog.** A project's "deploy to production" is, by the developer's standing order, a deploy to pre-production, and that order is the approval. Another session's change, an excluded project, a project with no standing order, or `--no-deploy` ends at `READY TO DEPLOY`. |
| Verdict | Last line: `Run-spec verdict: DEPLOYED (pre-production) \| READY TO DEPLOY \| BLOCKED (<reason>) \| NO PROGRESS`. |

Command entry point: [`.claude/commands/run-spec.md`](../commands/run-spec.md).

## Related documentation

| Path | Purpose |
|------|---------|
| [`docs/openspec/skills/gap-analysis.md`](../../docs/openspec/skills/gap-analysis.md) | Long-form gap analysis procedure |
| [`docs/openspec/templates/GAPS-template.md`](../../docs/openspec/templates/GAPS-template.md) | Empty `GAPS.md` scaffold |
| [`docs/openspec/templates/GAPS-example.md`](../../docs/openspec/templates/GAPS-example.md) | Real-world example output |
| [`docs/openspec/README.md`](../../docs/openspec/README.md) | Documentation index |

Invoke skills with **`/skill-name`** (explicit) or let Claude auto-invoke them based on the skill's `description` when the conversation matches.

## Open HTML in Chrome (`/html`)

| Folder / command | Invoke | Purpose |
|------------------|--------|---------|
| [`html/`](html/SKILL.md) | `/html` | Open requested artifact as HTML in system Chrome; generate twin from `.md` if missing. |
| `html` (command) | `/html` | Shortcut for «abreme lo que te he pedido en chrome html». |

## Session close (`/cierra-sesion`)

| Folder / command | Invoke | Purpose |
|------------------|--------|---------|
| [`cierra-sesion/`](cierra-sesion/SKILL.md) | `/cierra-sesion [detalle]` **or NL** (`¿queda algo pendiente?`, `¿puedo cerrar la sesión?`) | Read-only close check: verdict in one line + up to 5 plain-language bullets with what is still pending. Never fixes, commits or pushes anything. |

Command entry point: [`.claude/commands/cierra-sesion.md`](../commands/cierra-sesion.md).

## Cross-project / stack-agnostic skills

| Folder | Purpose |
|--------|---------|
| [`00-openspec-stack-agnostic/`](00-openspec-stack-agnostic/SKILL.md) | Resolve commands, paths, and URLs from the target project instead of assuming a stack. |
| [`00-openspec-master/`](00-openspec-master/SKILL.md) | Master EXPLORE → PROPOSE → HYDRATE → VERIFY → APPLY → ARCHIVE workflow. |
| [`00-openspec-orchestrator/`](00-openspec-orchestrator/SKILL.md) | OpenSpec orchestration layer (same lifecycle, orchestrator framing). |
| [`10-openspec-refactor-solid/`](10-openspec-refactor-solid/SKILL.md) | SOLID / dependency-injection refactors of project-owned code, planned as an OpenSpec change. |
| [`20-openspec-hydrate-spec/`](20-openspec-hydrate-spec/SKILL.md) | Hydrate weak proposals until testable. `20-hydrate-spec` is a deprecated alias that points here. |
| [`30-openspec-anti-hallucination/`](30-openspec-anti-hallucination/SKILL.md) | Prevent invented implementation details. `openspec-anti-hallucination` is a deprecated alias that points here. |
| [`40-openspec-safe-apply/`](40-openspec-safe-apply/SKILL.md) | Safe APPLY phase — gates, scope control, evidence-backed completion. |
| [`openspec-e2e-regression-guard/`](openspec-e2e-regression-guard/SKILL.md) | OpenSpec as source of truth for E2E regression protection. |
| [`openspec-extract-spec-from-doc/`](openspec-extract-spec-from-doc/SKILL.md) | Convert a `.doc`/`.docx`/`.odt` ticket reference document into an OpenSpec spec/design/tasks/VERIFY. |
| [`openspec-fix-changes-gitignore/`](openspec-fix-changes-gitignore/SKILL.md) | Optional: decide version vs gitignore for fix-only OpenSpec/E2E artefacts. |
| [`rune-specs/`](rune-specs/SKILL.md) | Optional RUNE specs for business-logic services (PHP-oriented). |

## All skills

Folders not covered by the sections above. Every skill folder must be named somewhere in this README; `python3 scripts/validate-toolkit.py` checks it.

| Folder | Purpose |
|--------|---------|
| [`comando-verificar/`](comando-verificar/SKILL.md) | Deep combinatorial verification with a matrix artifact — forms, services, casuistics. |
| [`exporta-spec/`](exporta-spec/SKILL.md) | Update the copy of the catalog that other projects keep, without touching what each one adapted. |
| [`harness-spec/`](harness-spec/SKILL.md) | Persistent, re-runnable test harness for a spec/change plus an independent supervisor agent. |
| [`multiagente/`](multiagente/SKILL.md) | Unattended multi-agent execution of a specified task. |
| [`openspec-workflow/`](openspec-workflow/SKILL.md) | Guardrails for AI-assisted OpenSpec work: source of truth first, tests never relaxed just to pass. |
| [`opsx-apply/`](opsx-apply/SKILL.md) | Implement tasks from an OpenSpec change (OPSX command skill). |
| [`opsx-archive/`](opsx-archive/SKILL.md) | Archive a completed change (OPSX command skill). |
| [`opsx-propose/`](opsx-propose/SKILL.md) | Propose a new change and generate all its artifacts in one step (OPSX command skill). |
| [`qa/`](qa/SKILL.md) | Honest QA HTML report with mobile-first then desktop screenshots and a combinatorial matrix. |
| [`verifica-tarea/`](verifica-tarea/SKILL.md) | OpenSpec change verification — 100% scenario matrix, VERIFY gates, honest evidence. |
