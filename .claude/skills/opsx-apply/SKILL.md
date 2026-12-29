---
name: opsx-apply
description: "Implement an approved OpenSpec change."
disable-model-invocation: true
---

# Apply and verify an approved change

Only on explicit request or an authorized pipeline phase. Never chain from standalone preparation or verification. Resolve the name from input, context or the sole active change. If ambiguous, use `openspec list --json` and ask. Announce the selection and how to override it.

1. Follow `.claude/skills/multiagente/SKILL.md` and `.claude/skills/40-openspec-safe-apply/SKILL.md` once. Resolve missing toolkit files under `~/.claude/` (installed skills are flat). Stay in the current agent for small, dependent steps.
2. Run `openspec status --change "<slug>" --json` and `openspec instructions apply --change "<slug>" --json`. Show schema, progress, pending items and dynamic instruction. For `blocked`, resolve missing artifacts within scope or report the blocker. For `all_done`, proceed to verification.
3. Before implementation read the union of all `contextFiles`, proposal, design, tasks, VERIFY, READY-TO-APPLY and spec deltas present for the change. Deduplicate paths, reuse unchanged reads. Require a verified READY TO APPLY verdict. Stop on contradictory evidence.
4. Implement pending tasks in order. Fix ordinary failures and verify each affected behavior before checking its box. Never weaken tests. Start no common piece without its recorded search and take from another repository only what the spec declares, adapted, as `docs/openspec/reuse.md` (or its copy under `~/.claude/`) says. Run required project checks and `openspec validate "<slug>"` when available. Do not repeat valid checks on identical inputs.
5. Report tasks completed this turn, totals, `## Verification` with evidence, every unchecked task or unverified behavior, blocker and next action. No completion claim while anything remains. No Git publication or history changes without authorization.
