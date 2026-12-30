# Supervision structure

## Why

The watcher (`supervisor-lock wait`) is one function of 493 lines that asks some twenty questions in a row. A condition
that is already true when a wait starts is muted; "already told" is saved before the line is printed; some detectors end
the whole wait when they fail and others fail without a word; and nothing stops the shape from getting worse. Signals are
lost, and each repair touches about ten files.

## Current behaviour

Line numbers are those of `235debaa`, under `global/scripts/lib/supervisor/`. F = FACT, read in the code.

| # | Label | What happens today | Evidence |
|---|---|---|---|
| E1 | F | A level (`MODE`, `WAITING`, `MODELSTALL`, `HANDOFF`, `IDLE`, `CLOSABLE`, `SUBAGENT_SILENT`) already true in the first snapshot is muted until it stops being true | `watch.py:656-659`, `907-908` |
| E2 | F | `HUNG` is muted the same way | `watch.py:655`, `903-905` |
| E3 | F | `NOWAKE` and `CUT` escape, each with its own exception | `watch.py:909-934` |
| E4 | F | "Told" is written before the line is printed, also in the watcher of the closing session | `cloud.py:331-350`; `watch.py:210`, `254`, `369`, `384-431`; `closing.py:180` |
| E5 | F | A guard filters lines after they were saved as told | `watch.py:954-955` |
| E6 | F | `levels()`, `heads()` and the census have no guard: a failure ends the wait | `watch.py:478`, `513`, `891`, `906`, `947` |
| E7 | F | Other failures disappear without a log | `watch.py:576`, `641`, `933`, `942` |
| E8 | F | `actions`, `rc` and `recycle` log their own failure and answer "nothing to say" | `actions.py:194-196` and the same shape in the other two |
| E9 | F | 59 of the 79 modules form one import cycle; no test measures it | `scripts/structure-baseline.json` |
| E10 | F | The supervisor re-arms after every turn, so E1 hides whatever began during that turn | `watch.py:909-914` (the comment that made `NOWAKE` an exception) |
| E11 | UNKNOWN | How many past losses each fault caused | not needed for the decision |

## Expected behaviour

Every detector speaks or its failure does. A line is remembered as told once it is out. What already holds when the wait
starts is told, and then only as often as its stated repetition. The structure can only get better.

## What Changes

One specification for each job:

- `supervision-code-structure`: the code is measured against a baseline that may only improve.
- `watcher-detector-isolation`: a failed detector costs its own lines only, and becomes the signal `WATCHFAIL`.
- `watcher-told-memory`: told means printed.
- `watcher-standing-conditions`: what is announced when it already holds, and how often it repeats.

Then `wait_events` is taken apart, one step per commit, only while the tests that pin it stay green.

## Scope

**Included:** `watch.py`; the new modules `detectors.py`, `told.py` and `conditions.py`; the marks of "told" in `cloud`,
`interrupted`, `verdicts`, `stalls`, `rc`, `questions_wake` and `closing` (`wait-closer`); the errors that `actions`, `rc` and `recycle` swallow;
the structure check; the signal table of the supervision skill; behaviour contracts.

**Excluded:**

- Limits of background work, the inventory of tasks, quieter automatic turns and independent acceptance. Each has its own
  change. This one adds their calls to the watcher when they are ready.
- `reviews.py` and its mark of what was told: it is being rewritten in the change on background work.
- One answer for liveness, presence and held projects; the Stop chain; `cmd_revive`; the lock without feature imports.
  The check freezes them so that they cannot grow. **This change does not make the whole system SOLID** and must not be
  reported as if it did.
- Any new deadline or threshold. Those that exist keep their values.

## Impact

- One new signal, `WATCHFAIL`.
- The first wait after the update tells everything that was muted, in one wake. After that, only repetitions.
- An unchanged file format: `announced/<key>.<name>.json`. One new file of that format, `announced/<key>.levels.json`.

Reuse: see `design.md`.
