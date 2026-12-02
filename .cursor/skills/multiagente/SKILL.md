---
name: multiagente
description: Orchestrates unattended multi-agent execution for a specified task. Use when the user says /multiagente, modo multiagente, usa el modo multiagente, de forma desatendida, or no pares hasta terminarlo todo.
---

# Multiagente

Use this skill when the user asks to run a specified task in unattended multi-agent mode.

## Contract

Interpret the request as:

```text
usa el modo multiagente para [tarea especificada], de forma desatendida. No pares hasta terminarlo todo.
```

The goal is not to merely start work. The goal is to finish the task, verify it, and make any unfinished state impossible to miss.

## Roles

### Main agent

- Owns the task, acceptance criteria, orchestration, and final verdict.
- Splits work into small assignments for subagents when useful.
- Monitors real evidence: tests, logs, CLI output, HTTP responses, browser checks, build output, generated artifacts, or repository files.
- Interprets failures and sends the observed error and expected outcome as a follow-up to the same subagent, or to a fresh one that carries the previous result.
- Does not accept subagent claims without checking the relevant evidence.

### Subagents

- Execute bounded tasks: explore code, implement a focused change, run a test group, inspect failures, review risks, or prepare evidence.
- Return files touched, commands run, results, and any blocker.
- Do not decide that the overall task is complete; only the main agent closes.

## Workflow

1. Restate the task internally as acceptance criteria.
2. Inspect the project before editing: stack, commands, relevant docs/rules, existing patterns, and current state.
3. Create a short task list for orchestration when the work has more than one meaningful step.
4. Launch subagents for independent or specialized work, in parallel only for disjoint files or material (the global rule `orquestacion-de-subagentes.md` says the same, where installed):
   - No agent for a short lookup (about five tool calls): do it in the main agent.
   - One agent per independent piece with all its questions and micro-tasks in one brief; related questions on the same material go to one agent.
   - A follow-up goes to the same agent (if active in the last 5 minutes) or to a fresh one whose brief carries the previous result.
5. Integrate results and apply or request additional focused work until the criteria are met.
6. Verify through the narrowest reliable checks first, then broaden only as risk requires.
7. If verification fails, treat the failure as the next task and continue.
8. Close only with a clear completion, verification, and residual-risk report.

## Supervision and subprojects

A repository can have several supervisors when the machine's private supervision override declares subprojects for it (`supervisor-lock project --json` then shows a `subproject`). If the project declares no subprojects, skip this section: there is one supervisor per repository, as before.

- Before acquiring or reporting a supervisor lock, resolve the scope: the explicit `--subproject <id|main>` you were given, otherwise the scope of your own session and directory (`supervisor-lock project --session <id> --json`). The main agent never defaults to `main` just because it was opened at the repository root.
- Take the lock for that scope: `supervisor-lock acquire --session <id> --subproject <id>`. Scopes coexist, but a second live supervisor for the same scope is refused (`HELD`, exit 3): that session does not supervise the subproject.
- For every session you open whose inferred scope (directory, then branch prefix) is not already the right one, run `supervisor-lock assign --session <id> --subproject <id>` once it exists. Question and closing sessions are assigned by registering them with `beat --mailbox` or `--closer`. An assignment is deliberate and is never rewritten automatically.
- Census, backlog, parks, questions and watchers are scoped. Integration and deployment stay shared per repository: run authorized integration commands through `supervisor-lock integrate --session <id> -- <command>`, which serializes them and grants no permission.
- The detail is in `reference/subproyectos.md` of the `supervisa-sesiones` skill, when it is installed.

## Stop Conditions

Do not stop for ordinary test failures, linter errors, missing imports, type errors, failing browser checks, or incomplete subtasks. Fix forward and verify again.

Stop only for:

- Missing credentials or human-only access.
- Ambiguous product requirements that cannot be inferred safely.
- Explicit user interruption.
- Git commit, push, merge, or rebase requiring explicit authorization.
- Destructive or high-risk operation requiring confirmation.

When stopped, report: current progress, exact blocker, evidence, and the smallest next user action.

## Verification Gate

Before final response, inventory every claim of completion. For each one, include matching evidence under a `## Verification` section. If a behavior was not verified, label it `Not verified` and do not use completion wording for that behavior.

For browser-observable work, verify in the browser when the project rules provide browser tooling. For backend-only work, run the relevant tests or framework commands. For docs/config/tooling, validate the consuming command or file shape where practical.

## OpenSpec Integration

When the task is OpenSpec apply or validation:

- Read the command/rule/skill instructions first: apply, verify, safe-apply, and this multiagente skill.
- Use `openspec status --change "<slug>" --json`, `openspec instructions apply --change "<slug>" --json`, and `openspec validate "<slug>"` when available.
- Read every `contextFiles` path returned by OpenSpec before implementation.
- Work pending `tasks.md` items in order unless the spec explicitly says otherwise.
- Mark a task complete only after implementation and matching verification for that task.
- If the session cannot complete all tasks, the final response must show the remaining unchecked tasks and why they remain.
- Never let an OpenSpec apply/verify turn end with hidden partial state.
