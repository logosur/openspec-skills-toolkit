---
name: openspec-gap-analysis
description: "Find evidence-backed gaps without coding. Use on /gaps-spec, analiza gaps, casuísticas faltantes or GAPS.md."
---

# OpenSpec gap analysis

> **Rule:** `.cursor/rules/openspec-gap-analysis.mdc`  
> **Command alias:** `/gaps-spec` (`.cursor/commands/gaps-spec.md`)  

You are running **openspec-gap-analysis** (slash command **or natural language**): find **evidence-backed** spec gaps the user did not specify. **Gap discovery only** — no product code, no APPLY.

Use the multiagente contract. Search directly for small scopes. Delegate broad independent investigations read-only.

## 1. Resolve input (Mode A or Mode B)

### Parsing rules (apply in order)

Works for **`/gaps-spec`**, **`gaps-spec`**, and **natural-language** messages (same logic).

| Condition | Mode | Action |
|-----------|------|--------|
| Message contains a **slug** (`my-change`, `PROJ-1234`) or **path** (`openspec/changes/...`, ends in `.md`) as the change target | **A** | Derive `<slug>` from token or path |
| Slash command alone **or** NL message with review intent but **no** slug/path — objective text in same or following line(s) | **B** | Extract **review objective** verbatim (full user intent minus command keywords) |
| Neither slug nor objective text | **A** | Use the change this conversation works on or, with none, the unfinished one worked on most recently (`openspec list --json`); say which and go on. With none at all, stop and say so |
| Objective clearly present (NL or next line after `/gaps-spec`) | **B** | Do **not** ask — proceed |

### Mode A — existing change folder

Verify folder exists: `openspec/changes/<slug>/`. If not, stop and say so.

Read before iterating (if present):

- `proposal.md`, `design.md`, `specs/**/spec.md`, `tasks.md`, `OPERATOR.md`, `VERIFY.md`
- Existing `GAPS.md` (update in place; do not wipe verified rows without re-check)

### Mode B — ad-hoc / on-the-fly

1. **Review objective** = user text after command (multiline allowed); preserve verbatim for `GAPS.md`.
2. **Derive slug** for `openspec/changes/<slug>/`:
   - Prefer English kebab-case from objective keywords (max ~40 chars), e.g. `module-polling-connection-health`.
   - If objective too vague → `adhoc-YYYY-MM-DD-<short-hash>` (hash from first 6 hex chars of objective text).
3. **Create minimal scaffold** if folder missing:

**`proposal.md`** (stub only):

```markdown
# Proposal — <slug>

> Created by `/gaps-spec` ad-hoc (on-the-fly gap review).

## Review objective

<verbatim user objective>

## Notes

No full spec yet. Gap review driven by objective + codebase evidence.
Run `/prepara-tarea` or `/mejora-tarea` later to hydrate formal requirements.
```

4. **Do not** require `spec.md`, `tasks.md`, or full proposal before starting the loop.
5. Gap search scope = **review objective** + relevant code paths discovered in iter 1.

## 2. Bootstrap or open GAPS.md

Target: `openspec/changes/<slug>/GAPS.md`

If file missing, create **structure only** (no invented gap rows):

```markdown
# GAPS — <slug> (honest multiagent review)

> **Date:** YYYY-MM-DD
> **Mode:** A | B (ad-hoc)
> **Real status:** gaps verified → (pending | hydrated REQ-…)

## Review objective

<!-- Mode B: quote user objective verbatim. Mode A: omit or cite from proposal if helpful. -->

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| **1** | … | … |
…

## Consolidated matrix

Legend: **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|

## Useful casuistics (documentation, not always new REQ)

## Out of v1 (does not block APPLY)

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 0 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

Gaps pending (mejora + apply): <N>

## Verification (this document)

- **Verified:** …
- **Not verified:** …
```

**Mode B:** `## Review objective` is **mandatory** with verbatim user text.

### Pending count — mandatory (GAPS.md + chat)

Replace the previous count in place. Keep exactly one canonical line outside code examples.

After updating the matrix, compute **`gaps_pending`** and write it in `## Pending count` **and** as the **last line** of the chat report (see §7).

**Counting rule (exact):**

| Include in `gaps_pending` | Exclude |
|---------------------------|---------|
| Matrix row with **Status** = `FACT`, `PENDING`, or empty/missing status **and** a non-empty Evidence (FACT) column | `HYDRATED`, `ALREADY`, `REJECTED`, `INFERENCE`, `UNKNOWN` |
| Rows in **Consolidated matrix** only (not "Useful casuistics" notes unless promoted to matrix) | Rows marked "Out of v1" / documentation-only |

**Formula:** `gaps_pending` = number of consolidated-matrix rows that still need **`/mejora-tarea`** before APPLY is honest.

When `gaps_pending = 0` and all in-scope FACT rows are **HYDRATED** → next step is **`/aplica-tarea <slug>`** only.

**Canonical last line (GAPS.md `## Pending count` and chat — verbatim format):**

```text
Gaps pending (mejora + apply): <N>
```

Replace `<N>` with the integer count. **No extra text on that line.** Chat body may have sections above; this line is **always last**.

## 3. Multiagent loop (max 5 iterations)

Orchestrator runs one focus per iteration, with at most one `explore` subagent per focus carrying all that iteration's questions.

### Iteration focus table

| Iter | Focus | Orchestrator actions | Subagent (`explore`) |
|------|-------|----------------------|----------------------|
| **1** | Primary code paths (spec REQ **or** objective keywords) | Map scope → modules/services/routes | Trace async, KV, DL, locks, webhooks |
| **2** | Adjacent integrations & edge cases | Compare assumptions vs grep hits | Find stubs, missing classes, ID field mismatches |
| **3** | Ops / security / tooling coexistence | Read `OPERATOR.md` if present; permissions, admin vs CLI | Search admin UIs, recovery paths, locks |
| **4** | Cross-verify spec/objective ↔ code ↔ GAPS.md | Mode A: `grep '^## Requirement'` on spec; Mode B: re-read objective vs findings | None: the orchestrator confirms file existence (`Glob`, `Grep`) |
| **5** | STOP check | If no new FACT gaps → **STOP** early | N/A |

**Early stop:** after all relevant risks have been checked, stop when no new FACT is found — remaining candidates are INFERENCE, REJECTED (policy), UNKNOWN, or ALREADY.

### When to spawn subagents

| Situation | Subagent type | Prompt must include |
|-----------|---------------|---------------------|
| Broad code search across application source (one per iteration focus) | `explore`, thoroughness `medium` | Slug, objective or REQ ids, return path+line evidence only |
| Verify single hypothesis (file exists?) | None: the orchestrator itself (`Grep`/`Glob`) | No subagent for a single check |
| Readonly environment checks | Orchestrator | Project health check, `openspec validate <slug>` — no writes |

Subagents return: candidate gap, evidence quote, suggested taxonomy. Orchestrator **re-verifies** before writing FACT rows.

## 4. Evidence

Check the relevant REQ inventory, symbols, routes and permissions using the project’s preferred search tools. For a formal change, run `openspec validate "<slug>"` if available. Use documented read-only health checks only when relevant. Keep the decisive lines and reuse unchanged evidence. No database changes, product edits or commits.

Read `docs/openspec/reuse.md` and add a FACT row for each gap of its section "Review of the spec" and, once the code exists, for each FAIL of "Verification of the code". A change of text, style or a configured value has none.

## 5. Update matrix rows

For each candidate:

1. Assign taxonomy: **FACT** | **INFERENCE** | **REJECTED** | **ALREADY** | **UNKNOWN** | **HYDRATED**.
2. **FACT** only with `path:line` or command output in Evidence column.
3. Increment gap IDs (`G-01`, `G-02`, …) — do not reuse IDs for different gaps.
4. If FACT and missing from spec → note proposed REQ id in **Req** column as `(proposed REQ-XX-NN)` — **do not edit spec.md** in this skill during standalone gap analysis.

Update the iteration table after each iter with **honest** outcome (including "0 FACT gaps").

After the loop (or on early stop), recompute **`gaps_pending`**, fill **`## Pending count`** in `GAPS.md`, and use that integer in the chat's mandatory last line (§7).

## 6. Optional spec deltas (proposal only)

After loop, you MAY list **proposed** REQ additions in chat or a short `## Proposed spec deltas` section in `GAPS.md` — bullet list mapping G-xx → draft REQ title. **Do not** implement or edit `spec.md` unless user runs `/mejora-tarea` in a **new** turn.

## 7. Close

Report (in chat, **before** the mandatory last line):

- **Mode** (A or B) and path to `GAPS.md`
- Derived slug (Mode B)
- Iterations run (and early STOP at iter N if applicable)
- Counts: FACT found | HYDRATED | INFERENCE | REJECTED | UNKNOWN
- Table snapshot from `## Pending count` in `GAPS.md`
- Next step: if `gaps_pending > 0` → **`/mejora-tarea <slug>`**; if zero, recommend apply only for a verified READY change. Otherwise name the missing preparation or blocker.

**Mandatory last line (chat — always last, no text after):**

```text
Gaps pending (mejora + apply): <N>
```

Use the same integer as in `GAPS.md` `## Pending count`. Prohibited to close without this line or with a different number than the file.

**Stop lines (before the mandatory last line, not after):**

Do not implement yet.

No implementes todavía.

Gap analysis complete. Run **`/mejora-tarea <slug>`** or **`/aplica-tarea <slug>`** in a **new** message when ready.

## Related

- `.cursor/rules/openspec-gap-analysis.mdc`
- `.cursor/rules/hazlo-en-modo-multiagente.mdc`
- `.cursor/skills/30-openspec-anti-hallucination/SKILL.md`
- `.cursor/skills/mejora-tarea/SKILL.md` — hydrate after gaps
- `.cursor/skills/aplica-tarea/SKILL.md` — implement after READY
