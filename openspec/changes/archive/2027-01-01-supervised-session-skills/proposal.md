# Proposal — supervised-session-skills

## Why

The sessions of a project with a supervisor are governed by the supervision skill, whoever opened them. Only text said so,
and a session cannot follow a rule about a role it does not know it has: nothing told it that it had a supervisor, and
nothing made it load the skill.

## What Changes

- **Detector.** `supervisor/child_skills.py` says what a session is in which supervision and which skills of its role it
  has not loaded. A work session needs every skill of `supervised_session_skills` (config piece `supervision`; by default
  `supervisa-sesiones` and `multiagente`, each only where it is installed). The questions, closing and reports sessions
  need only `supervisa-sesiones`.
- **Signal.** A line at the start of the session and with every message while a skill is missing; `supervisor-lock
  sessions` ends the row of such a session with `SINSKILL`.
- **Gate.** The new hook `supervised-skills-gate` denies the work tools until the skills are loaded, and
  `supervisor-stop-gate` holds the end of a turn once.
- The supervision skill gets the reference of the supervised role, and every brief starts by loading the skills.

## Who is never held

The supervisor; the usage role; a session nobody supervises; a subagent; a headless run; a project in fallback mode.
Reading, loading a skill, the task list and the question dialog are never held for anybody.

## Limits

- What counts is the call to the Skill tool, not its result.
- A session that is let through because of its role is asked again after five minutes, or as soon as a lock appears or
  goes.
- Only the direct children of the supervisor are recognised in a folder outside the project.
- Any error lets the call through and is written to `hook-errors.log`.

## Impact

`global/scripts/lib/supervisor/` (new `child_skills.py`; `hook`, `census`, `transcripts`, `settings`), the new hook, its
registration and contract, the `supervision` config piece and the supervision skill. An empty list turns it off.
