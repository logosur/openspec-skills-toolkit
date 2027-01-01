# Proposal — archive-old-remote-entries

## Why

Every time Remote Control is switched on again for a session, the account gets one more entry in its list of sessions and the one before stays there for ever,
disconnected. `supervisor-lock titles` renames the older ones with a suffix; nothing takes them away. Measured on one machine: 81 entries of Remote Control, 43 of them
disconnected for more than three days. Of those, 21 are older copies of a session that is open and connected through a newer entry, and 12 belong to sessions the app has
archived in every account. Whoever looks at the list from a phone has to find the good one among them.

Archiving one does not touch its session: among the last 600 archived entries of that account, 33 belong to sessions that are still open in the app.

## Current and expected behaviour

| Entry of Remote Control | Today | After this change |
|---|---|---|
| Disconnected for more than a day, and its session is connected through a newer one | stays, with the suffix | archived |
| Disconnected for more than a day, and its session is archived in every account folder of the app | stays | archived (a day after the installation: the day is counted, not guessed) |
| Its session is archived in one account folder and open in another | stays | stays, and `titles` says why |
| No record of its session on this machine (the permanent access of a project, another machine) | stays | stays, and `titles` says why |
| Connected, or disconnected for less than a day | stays | stays |

## What Changes

- **`supervisor-lock titles --fix` archives the entries that are proven old**, and so does the watchdog, which already runs it. Without `--fix` it says which ones and why.
- **What is not proven stays**, with its reason.
- Two settings: `remote_archive_after_h` (24; 0 turns it off) and `remote_permanent_prefix`, how the title of a permanent access begins: those are never touched.

## Scope

Included: a new module in `scripts/lib/supervisor` and its call from `titles.py`, one more field in the list that `cloud.py` keeps, the setting, its tests and the text of the piece.

Excluded: deleting an entry; the entries of cloud sessions and of test runners (`cloud-tests` archives its own); sessions of the app; entries of other accounts, which the list does
not show; the permanent access of a project (`rc`).
