# Design — revive-task-never-prompts

## D1. The task observes; the supervisor switches on

In a session started by a schedule the app asks the developer before `set_remote_control`, whatever the permission
mode. A scheduled task cannot use it without depending on him, so it does not use it at all. It still has the one thing
a script lacks, the app's view of each session (`list_sessions`), and reports it with `rc --report`. The supervisor, a
session the developer opened, can switch Remote Control on without a dialog: it is told by `RCOFF` and by the
end-of-turn block, as before.

The task never runs `rc --declined`. A scheduled task sees the same immediate return whether the developer refused or
nobody answered, and a `declined` mark hides the session from its supervisor for 24 hours. `--declined` is kept for the
supervisor, which does receive a real refusal.

## D2. The gate: a list in one place and a clause-level reading

`scripts/approval-tools.yaml` holds the tools that ask for approval in a scheduled session, each with its reason:
`set_remote_control`, `start_session`, `set_session_permission_mode`, `delete_session`, `set_setting`,
`suggest_connectors`, `AskUserQuestion`. The rule `scheduled-task-approval` of `validate-toolkit.py` reads every
`global/scheduled-tasks/*/SKILL.md` (frontmatter included) and finds each mention of a listed tool, bare or as
`mcp__<server>__<tool>`.

A mention is allowed only inside a prohibition: in the same sentence, the nearest action verb before it (llamar, usar,
ejecutar, invocar, activar, call, use, invoke, run…) is negated by a word right before it (no, nunca, never, not, ni…),
or a negation stands between that verb and the mention without punctuation («llama a A y no a B»). A comma ends the
clause, so «sin `declined`, llama a X» stays an order. A mention with no action verb before it in its sentence is also
an error: describing the tool in a scheduled task is rewritten as a prohibition. The reading is deliberately strict;
a false positive costs a rewording, a false negative costs a dialog the developer has to answer.

The rule runs in `validate-toolkit.py`, which every catalog change runs before closing; the evidence that it catches
the old task is a fixture copied from the task before this change (`tasks.md` 2.2).

## D3. What the script computes by itself

`rc` already knew each session's app record; it now also reads the CLI process files (the same source as the census
column `live`). From that:

- `needs_wake` is `true` when the session has no live process. The task's `--wake` is accepted and ignored for this.
- Remote Control lives only while the session has a process. A reported session (`on` or `off`) that has no process
  has lost it: it counts as off at once, with no grace (`lost`), so the supervisor hears of it in its next poll instead
  of after the task's next run plus the grace. After an app restart the task writes `off` on every session it sees;
  that write restarts nothing, because lost depends on the process, not on what was written.
- Lost is sticky: the script stores `lost_at` the first time it sees the reported session without a process (`rc`, the
  watcher, the end-of-turn hook, `--report off`), and only an `on` report clears it. A lost session that its supervisor
  woke has a process again but still no Remote Control; without the mark the grace would hide it.
- The grace (`off_since` + `rc_off_grace_min`) is only for a session that has a process and is off: someone switched it
  off by hand. A session never reported is left to the task's next report (covering it would need the full read of
  the app's records in the end-of-turn hook, which its time budget does not allow).

## D4. A wake is a local session start: memory admission and pacing

A session without a process is proposed for a wake only through an admission:

1. Order: supervisor, questions session, closing session, other children (by id). The questions session is first among
   the ones that can be woken, because it is where the developer answers from his phone.
2. Cap: at most `rc_wakes_per_pass` (default 2) proposed wakes machine-wide in each `rc_wake_pass_min` (default 5)
   minutes, kept in `rc.json` (`wakes`). A session already granted in the current pass keeps its grant. The cap is
   atomic across supervisors: `heavy-job` is asked outside the lock (it may take seconds, and the verdict cache has
   its own lock), for the room seen without it; then one file lock covers reading the grants, deciding and writing
   them, with the clock read inside the lock. A grant counts while `now - stamp < window`, so a stamp taken a moment
   later by another process counts too; expired grants are pruned in place and new ones are added, never written over
   a copy; and no call grants more than the number its memory verdict covered. The decision is a pure function
   (`rc.decide`) of the state, the rows, the clock and the verdict.
3. Memory: before granting new wakes, `heavy-job memory --need <rc_wake_need_pct x new grants>` (default 3 % per
   session). GO grants; WAIT or UNKNOWN grants nothing; the verdict is cached 60 s. Without `heavy-job` installed (the
   module is optional) there is no admission to pass.

A session left out is `deferred`: `memory` or `cap`. `rc` shows it (`deferred=memory`, «aplazada por memoria»), the
census shows `rc=off(aplazada por memoria)`, and `status` adds `rc_deferred` (JSON) and one `RC-DEFERRED` line. A
deferred session is not in `RCOFF` and does not block the end of a turn: it is neither a failure nor a refusal.
Sessions with a process are never deferred.

## D5. Within 20 minutes of the app's return, with nothing from the developer

After an app restart every session has lost its process. Two paths reach the supervisor:

- a supervisor that came back on its own polls `rc` every 2 minutes in `wait`, and `lost` sessions need no grace;
- a supervisor that stayed dead is woken by the task within 15 minutes; the `dead` wake-up text now tells it to run
  `rc` and switch Remote Control on in that same turn, and its end-of-turn block enforces it.

With memory GO the questions session is the first wake granted, so it is back within one task period plus one turn.
With memory WAIT nothing is woken. Tests build the state, the processes and the memory verdict synthetically.

## D6. Open hypothesis, not implemented

Waking a session spends one model turn for a line that asks it to do nothing. A `UserPromptSubmit` hook could
recognise the wake marker and stop the prompt before the model runs, keeping the process alive at no model cost. It is
not implemented: whether the app counts a session as active (and accepts `set_remote_control`) when its prompt is
stopped by a hook cannot be tested without the real app.

## Decisions taken while implementing

- The list lives in `scripts/` (a tool of this repository, not exported) because only the validator reads it.
- `heavy-job` UNKNOWN is treated as WAIT (the rule of the memory admission: never as if it were GO).
- The gate also caught the account-switch scheduled task (`suggest_connectors` and `set_remote_control`, evidence
  `evidence/gate-fails-on-develop.txt`). It is fixed in the same change: it names the missing connectors in its summary
  and leaves Remote Control to each project's supervisor. The text that `account-switch brief` prints for connectors is
  read by interactive sessions too and is left as it is; the task says not to follow it.
