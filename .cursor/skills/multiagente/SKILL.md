---
name: multiagente
description: "Orchestrate independent work to completion. Use on /multiagente, modo multiagente or trabajo desatendido."
---

# Unattended execution

Use the supplied task or ask once if absent. Define acceptance criteria, project constraints and the narrowest reliable checks. Keep a short plan for multi-step work. Follow the installed orquestacion-de-subagentes rule when available. The main agent verifies evidence and owns the verdict.

- Do short lookups (about five calls), tightly coupled edits and routine checks directly. Delegate only when independent work saves more than starting a new context or independent review is required.
- One agent per independent piece, with all questions, relevant paths, constraints and expected evidence together. Parallelize only disjoint material. Follow up with the exact error on the same agent within five minutes or when its context is smaller. Otherwise carry the previous result into the new brief.
- Agents return changed paths, checks, results and blockers. Inspect evidence before accepting it. Repair ordinary failures and retest affected behavior. Never relax assertions.
- A feature told in words is a change, not a list of edits: in a project with `openspec/`, take it through `prepara-tarea`, `repasa-spec` and `run-spec`, in that order and following their `SKILL.md`, before any product code. The end of one step is not the end of the task.
- For OpenSpec, the active apply or verification procedure owns CLI calls, artifacts and task order. Never recursively invoke it. Check off only implemented and verified tasks.
- Stop for human access, unresolved product ambiguity, interruption or missing authorization for risky operations or Git mutations. Continue independent authorized work.

Close with `## Verification`. Match claims to tests, browser observations for UI, or consumer checks for tooling. Mark missing evidence `Not verified`. Report remaining tasks, exact blockers, risks and the smallest next action.

## Supervision and subprojects

If the repository declares no subprojects, use its single scope. Otherwise the agent never defaults to `main`. Resolve `--subproject` or `supervisor-lock project --session <id> --json` before acquiring. Stop on `HELD`. Use `assign --session` for deliberate assignments and `integrate --session` for authorized integration. See [scope and locks](references/subprojects.md) and the supervisor's `reference/subproyectos.md`.
