# Proposal — helpers-off-weak-machines

## Why

A supervision opened two helper sessions by default: a closing session and a reports session. Each is one more live process
that waits most of the time, and on a machine short of memory that process costs more than what it saves the supervisor.
There both have to be off, and used only when the developer asks for one.

## What Changes

- **Policy.** `lib/helper_policy.py` says, for each of the two roles on its own, whether a supervision uses that session.
  The first match wins: the developer's order for that supervision; `closer_sessions` or `reports_sessions` of the config
  piece `supervision` (`on` or `off`); and with `auto`, the default, the machine: off with 16 GiB of RAM or less, or with 8
  CPU threads or less (`weak_machine_ram_gib`, `weak_machine_threads`), on elsewhere. The machine is measured, never assumed.
- **Commands.** `supervisor-lock closer` and `supervisor-lock reports-session` say which one holds and why. With
  `on|off --order "<his words>"` they change it for one supervision, and are refused unless he typed in the calling session
  a moment ago.
- **While a role is off**, nothing registers, opens, asks for, adopts, waits for, renames, recycles, rotates or wakes such a
  session. The supervisor does its work as it already did without one: it verifies and archives the finished sessions, and
  shows the status report at the end of its next turn when the Stop hook hands it over. The report is written at its hours as
  before.
- **A leftover one** (registered before its role went off) is a finished session: no control holds its turn, and the
  supervisor is told to archive and unregister it (`beat --closer none`, `beat --reports none`).
- The supervision skill, the role table and the account switch rule say so, with a reload note.

## Limits

- The order lasts until the opposite order. There is no way back to `auto` other than deleting its file.
- A helper is recognised by the id in the lock or by its title (`closer_session_titles`, `reports.session_title`). One opened
  by hand with another title is an ordinary session of the project.
- The gate on `start_session` covers the main sessions of the project. Any error lets the call through.
- A `wait-closer` armed by an older copy of the code does not know about this. It ends when the supervisor unregisters the
  closing session, with `NOT CLOSER`.
- Without a reports session a resting supervisor is not woken to show a report: he sees it after its next turn, asks for it,
  or gets one desktop notice for the whole machine (`reports.notify_after_min`). That was so before this change.

## Impact

`global/scripts/lib/helper_policy.py` and `lib/supervisor/helper_switch.py` (new); `closing`, `closable`, `census`,
`backlog`, `titles`, `rc`, `recycle`, `recycle_apply`, `revival`, `wake_next`, `child_skills`, `reports`, `reports_stop`,
`report_render`, `lock`, `cli` and `settings` of the supervision package; `account-switch`, `project-pause` and
`session-nudge`; the `supervision` config piece, module and skill. A machine above both thresholds behaves as before.
