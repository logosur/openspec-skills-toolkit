# Proposal — revive-task-never-prompts

## Why

The app's scheduled task `reanimar-supervisoras` exists so that nothing waits for the developer after an app restart.
With the option `remote_control_always` it also called the app tool `set_remote_control`. In a session started by a
schedule the app always asks the developer before that tool runs, even in bypass mode: the call returns at once, a
"needs your answer" card and a desktop notification stay behind, and the task depended on him. The task then recorded
`rc --declined`, which hid the session from its supervisor's `RCOFF` signal for 24 hours, so sessions without Remote
Control stayed off and nobody was told.

From a supervisor (a session the developer opened) the same tool asks nothing: a session without a process needs one
message first, then the call succeeds. That is the path that works, and it must not be hidden.

Waking a session only to give it Remote Control starts a local process. When many of them are woken at once after an
app restart, the memory they take can make the system's out-of-memory guard kill the whole app, and with it every
session. A wake therefore has to pass the machine's memory admission and be spread out.

## What Changes

- **The task only observes.** Step 4 of `global/scheduled-tasks/reanimar-supervisoras/SKILL.md` reads the real state
  with `list_sessions` and records it with `rc --report <id> --state on|off`. It never calls `set_remote_control` and
  never runs `rc --declined` (a scheduled task cannot tell a refusal from a dialog nobody answered). Its closing line
  forbids any tool that asks the developer for approval. The frontmatter `description` says the same.
- **A catalog gate.** `scripts/validate-toolkit.py` gets the rule `scheduled-task-approval`: it fails when any
  `global/scheduled-tasks/*/SKILL.md` tells the model to call a tool of the list in `scripts/approval-tools.yaml`
  (tools that ask for approval in a scheduled session, each with its reason). A task may name such a tool only as an item of a
  forbidden block with a fixed marker; any other mention fails, whatever its wording.
- **`supervisor-lock rc` computes what it can.** Whether a session needs a wake comes from the script (a live CLI
  process for that session, as the census column `live`), not from the task's `--wake` (still accepted). A reported session
  without a process has lost Remote Control: it is signalled at once, without the grace, whatever the task writes on it
  afterwards, and stays lost after a wake until an `on` report. `--declined` stays for a real refusal a supervisor receives.
- **Memory admission and pacing of wakes.** A session that needs a wake is proposed (in `RCOFF` and in the end-of-turn
  block) only when `heavy-job memory --need <rc_wake_need_pct x wakes>` answers GO, at most `rc_wakes_per_pass`
  machine-wide per `rc_wake_pass_min`, the questions session first, then the closing session, then the other children.
  On WAIT, or with the cap reached, the session is shown as deferred (`rc`, `sessions`, `status`), never counted as a
  failure or a refusal, and never blocks the end of a turn. Sessions that have a process are not affected: turning
  Remote Control on costs no memory.
- **Same-turn check after a death.** The wake-up text of reason `dead` and the reload steps of the supervision skill
  tell the supervisor to check the Remote Control of its sessions in that same turn.
- **Docs.** `rc.py` docstring and texts, `reference/vigilancia.md` row `RCOFF`, `reference/arranque.md`,
  `reference/cambios.md` (entry 2026-12-06), the module manifest description and the README row. The skill core does
  not grow.

## Out of scope

- Waking a session without spending a model turn (for example a `UserPromptSubmit` hook that drops the wake line).
  Kept as an open hypothesis in `design.md`; not implemented until it can be tested for real.

## Impact

- `global/scheduled-tasks/reanimar-supervisoras/SKILL.md`, `global/scripts/lib/supervisor/{rc,settings,census,lock,revival}.py`,
  `global/config/supervision.json`, `global/modules/supervision.yaml`, the supervision skill references, `README.md`,
  `scripts/validate-toolkit.py`, `scripts/approval-tools.yaml`, tests.
- New config keys in the piece `supervision`: `rc_wake_need_pct`, `rc_wakes_per_pass`, `rc_wake_pass_min`,
  `rc_resignal_min` (minutes before an open episode of loss is signalled again; 30, 0 never repeats it). With
  `remote_control_always` off (the toolkit default) nothing changes.
