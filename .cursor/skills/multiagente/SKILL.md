---
name: multiagente
description: "Orchestrate independent work to completion. Use on /multiagente, modo multiagente or trabajo desatendido."
---

# Unattended execution

Use the supplied task. With none, take the work this conversation or the project has unfinished, and say which. Define acceptance criteria, project constraints and the narrowest reliable checks. Keep a short plan for multi-step work. Follow the installed orquestacion-de-subagentes rule when available. The main agent verifies evidence and owns the verdict.

- Do short lookups (about five calls), tightly coupled edits and routine checks directly. Delegate only when independent work saves more than starting a new context or independent review is required.
- One agent per independent piece, with all questions, relevant paths, constraints and expected evidence together. Parallelize only disjoint material. Follow up with the exact error on the same agent within five minutes or when its context is smaller. Otherwise carry the previous result into the new brief.
- Agents return changed paths, checks, results and blockers. Inspect evidence before accepting it. Repair ordinary failures and retest affected behavior. Never relax assertions.
- A feature told in words is a change, not a list of edits: in a project with `openspec/`, take it through `prepara-tarea`, `repasa-spec` and `run-spec`, in that order and following their `SKILL.md`, before any product code. The end of one step is not the end of the task.
- For OpenSpec, the active apply or verification procedure owns CLI calls, artifacts and task order. Never recursively invoke it. Check off only implemented and verified tasks.
- Settle doubts yourself: the written sources, then the option you would recommend, then `panel-de-decision`. Apply it and record it with `ask-queue decide` when installed, otherwise in the final report. An ambiguity is not a reason to stop.
- What needs human access or an authorization nobody has written is not done and not worked around: record it (`ask-queue add`, default «No hacerlo») and finish everything that does not depend on it. Only the user's interruption stops the whole task.

Close with `## Verification`. Match claims to tests, browser observations for UI, or consumer checks for tooling. Mark missing evidence `Not verified`. Report remaining tasks, exact blockers, risks and the smallest next action.

## Supervision and subprojects

In a supervised project, `supervisor-lock role --session <id>` shows your role and your mission. You carry that mission to the end: implement, integrate and, where a written authorization exists, deploy. Do not wait for the supervisor to do any of that.

A repository has one root supervisor. If the project declares no subprojects, it has a single scope and the rest of this section does not apply. When it declares them, each one is a set of paths; it has a supervisor of its own only while an open mission names one.

- The agent never defaults to `main` just because it was opened at the repository root. Resolve the scope first: the explicit `--subproject <id|main>` you were given, otherwise `supervisor-lock project --session <id> --json`.
- A lock that answers `HELD` (exit 3) already has its supervisor: do not take it. Go on as the supervised session you are.
- If a session's inferred scope (directory, then branch prefix) is not the right one, run `supervisor-lock assign --session <id> --subproject <id>` once it exists. An assignment is deliberate and is never rewritten automatically.
- Integration and deployment are shared by the whole repository: run the authorized commands through `supervisor-lock integrate --session <id> -- <command>`, which serializes them and grants no permission.

Detail: [scope and locks](references/subprojects.md), and `reference/arranque.md` of the `supervisa-sesiones` skill when it is installed.
