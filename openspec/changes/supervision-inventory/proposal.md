# Proposal — supervision-inventory

## Why

The supervision is a list of recognisers. Each one knows one way of going wrong and says nothing about the rest, so
whatever nobody thought of looks the same as health. No piece holds the set of what is alive or owed; therefore no piece
can notice that something is missing from it.

Measured on one machine, read only:

1. In the last seven days the watchers woke the supervisors 2,994 times. Since the signals for hung work exist, 8,383
   wakes gave 6 `HUNG`, 2 `WAITLOOP`, 1 `REVIEWLATE` and no `CRASH` or `MODELSTALL`, while the owner kept finding hung work
   by himself.
2. A container stack was up in the folder of a helper that had been silent for more than 15 hours. No signal has a word for
   a container.
3. Of 577 processes of the user, 54 were in the folder of a project and outside every session. Five known kinds explained
   42. Nothing listed the other 12.
4. An item told four times to the same supervisor was still open after nine hours. Nobody else was ever told.
5. A condition that already holds when a watcher starts is kept quiet by that watcher, and the watcher itself renews the
   sign of life of its supervisor. A supervisor that does nothing looks alive.
6. Errors while reading go to a log file and count as "nothing found".

## What Changes

One property replaces the closed list: **every live or owed thing has an owner, a deadline and a dated, measured proof of
progress. Whatever lacks one of the three is an alarm.** So is a kind of thing nobody foresaw, and a source that cannot be
read.

- **An inventory of the machine**, one row per thing: sessions, helpers, commands, processes without a session, containers,
  jobs, cloud runs and cloud sessions, of every project, with or without a supervisor. What is left out is counted, with
  its reason.
- **It is made outside every session**, by the timer that already runs, from what the machine shows and never from what a
  session says.
- **One signal, `UNACCOUNTED`**, that climbs with the age of the alarm: the session that launched it, the supervisor of the
  project, the task that wakes supervisors, the owner. A party that is itself in alarm is skipped.
- **A row closes only when the thing is gone.** No answer, notice, relay or restart moves its clock. A written reason
  extends a deadline twice at most.
- **What was told to a supervisor and disappears still owes its outcome**: what became of the work.
- **The inventory is watched too**: the watchers of the supervisors notice when it stops, and it notices when they do.
- **The first notice leaves at 15 minutes without progress**, with the exact command that removes what is left over.
- **It starts in shadow mode**: it lists and writes down what it would have told, and tells nobody, until its noise is
  measured.

## Impact

- Affected specs: `supervision-inventory` (new).
- Affected code: `global/scripts/lib/supervisor/inventory/` (new package); one call in `watchdog.py`, one in `watch.py`, one
  in `hook.py` and one in `unattended.py`; the command `supervisor-lock inventory`; the `inventory` key of
  `global/config/supervision.json`; the signal table of the skill; behaviour contracts.
- It leans on `bound-background-work`, which judges the background work of a live session. The inventory lists that work
  and tells about it only when that piece did not get it solved.

It never stops a process, a container, a session or a run, and never changes a queue.

## Out of scope, with the change that takes it

| What | Where |
|---|---|
| Rows for the orders of the owner and for documented work without a session | `inventory-order-rows` |
| Retiring the signals the inventory makes redundant, one by one, with the figures of the shadow period | `retire-covered-signals` |
| Recovering by itself a supervisor whose process is alive and whose turn is hung | `recover-hung-supervisor`, made next |
| Whether finished work is what was ordered | `independent-acceptance` |
