# Proposal — closer-off-weak-machines

## Why

A supervision opened a closing session by default. It is one more live process that waits most of the time, and on a
machine short of memory that process costs more than the checks it saves the supervisor. There the closing session has to
be off, and used only when the developer asks for it.

## What Changes

- **Policy.** `lib/closer_policy.py` says whether a supervision uses a closing session. The first match wins: the
  developer's order for that supervision; `closer_sessions` of the config piece `supervision` (`on` or `off`); and with
  `auto`, the default, the machine: off with 16 GiB of RAM or less, or with 8 CPU threads or less
  (`closer_weak_ram_gib`, `closer_weak_threads`), on elsewhere. The machine is measured, never assumed.
- **Command.** `supervisor-lock closer` says which one holds and why. `supervisor-lock closer on|off --order "<his words>"`
  changes it for one supervision, and is refused unless he typed in the calling session a moment ago.
- **While off**, nothing registers, opens, asks for, waits for, renames, recycles or wakes a closing session, and the
  supervisor verifies and archives the finished sessions itself, as it already did without a live closing session.
- **A leftover one** (registered before they went off) is a finished session: its watcher ends, no control holds its turn,
  and the supervisor is told to archive and unregister it (`beat --closer none`).
- The supervision skill, the role table and the account switch rule say so, with a reload note.

## Limits

- The order lasts until the opposite order. There is no way back to `auto` other than deleting its file.
- A closing session is recognised by the id in the lock or by a title of `closer_session_titles`. One opened by hand with
  another title is an ordinary session of the project.
- The gate on `start_session` covers the main sessions of the project. Any error lets the call through.
- A watcher armed by an older copy of the code does not know about this. It ends when the supervisor unregisters the
  closing session, with `NOT CLOSER`.

## Impact

`global/scripts/lib/closer_policy.py` and `lib/supervisor/closer_switch.py` (new); `closing`, `closable`, `census`,
`backlog`, `titles`, `rc`, `recycle`, `recycle_apply`, `revival`, `wake_next`, `child_skills`, `lock`, `cli` and
`settings` of the supervision package; `account-switch`, `project-pause` and `session-nudge`; the `supervision` config
piece, module and skill. A machine above both thresholds behaves as before.
