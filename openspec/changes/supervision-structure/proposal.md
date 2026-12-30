# Supervision structure

## Why

The watcher (`supervisor-lock wait`) is one function of 493 lines that asks some twenty questions in a row. A condition
that is already true when a wait starts is muted; "already told" is saved before the line is printed; some detectors end
the whole wait when they fail and others fail without a word; the watcher writes the supervisor's sign of life, so a
supervisor that stopped looks alive; and nothing stops the shape from getting worse. Signals are lost, and each repair
touches about ten files.

## Current behaviour

Line numbers are those of `235debaa`, under `global/scripts/lib/supervisor/`. F = FACT, read in the code.

| # | Label | What happens today | Evidence |
|---|---|---|---|
| E1 | F | A level (`MODE`, `WAITING`, `MODELSTALL`, `HANDOFF`, `IDLE`, `CLOSABLE`, `SUBAGENT_SILENT`) already true in the first snapshot is muted until it stops being true | `watch.py:656-659`, `907-908` |
| E2 | F | `HUNG` is muted the same way | `watch.py:655`, `903-905` |
| E3 | F | `NOWAKE` and `CUT` escape, each with its own exception | `watch.py:909-934` |
| E4 | F | "Told" is written before the line is printed, also in the watcher of the closing session | `cloud.py:331-350`; `watch.py:210`, `254`, `371`, `384-431`; `closing.py:180` |
| E5 | F | A guard filters lines after they were saved as told. Latent: today every signal with a memory passes the filter | `watch.py:954-955` |
| E6 | F | `levels()`, `heads()` and the census have no guard: a failure ends the wait | `watch.py:651`, `659`, `660`, `863`, `868`, `874`, `906`, `944`, `948` |
| E7 | F | Other failures disappear without a log | `watch.py:461`, `576`, `641`, `933`, `942`; `askdue.py:27-32`; `recycle.py:557-568`; `cloud.py:357-358` |
| E8 | F | `actions`, `rc` and `recycle` log their own failure and answer "nothing to say" | `actions.py:194-196` and the same shape in the other two |
| E9 | F | 59 of the 79 modules form one import cycle; no test measures it | `scripts/structure-baseline.json` |
| E10 | F | The supervisor re-arms after every turn, so E1 hides whatever began during that turn | `watch.py:909-914` (the comment that made `NOWAKE` an exception) |
| E11 | F | The watcher renews the `heartbeat` of the lock every minute, so the checks of stopped supervisors, which begin with its age, never look at one whose watcher is running | `watch.py:865-867`; `lock.py:722`; `revival.py:185`, `196`; `watchdog.py:165-169` |
| E12 | UNKNOWN | How many past losses each fault caused | not needed for the decision |

## Order

First the check, the pins, the isolation of the detectors and what already holds at the start: other changes need them. The
sign of life is specified here and comes afterwards.

## Expected behaviour

Every detector speaks or its failure does. A line is remembered as told once it is out. What already holds when the wait
starts is told, and then only as often as its stated repetition. A watcher proves that a watcher runs and nothing else.
The structure can only get better.

## What Changes

One specification for each job:

- `supervision-code-structure`: the code is measured against a baseline that may only improve. An observer never acts, and
  each state file has a single writer.
- `watcher-detector-isolation`: a failed detector costs its own lines only, and becomes the signal `WATCHFAIL`.
- `watcher-told-memory`: told means printed.
- `watcher-standing-conditions`: what is announced when it already holds, and how often it repeats.
- `supervisor-sign-of-life`: who proves that a supervisor lives, that its post is held and that it works.

Two rules of `developer-question-batches` and `questions-session-top-level` that ordered silence on a failed read change, and
one of `account-switch-questions-resume` that looked only at the `heartbeat`.

## Scope

**Included:** `watch.py`; the new modules `signals.py`, `detectors.py`, `told.py`, `conditions.py`, `lock_store.py` and
`watching.py`; who reads the `heartbeat` (`lock`, `revival`, `watchdog`, `account-switch`); the marks of "told" in `cloud`,
`interrupted`, `verdicts`, `stalls`, `rc`, `questions_wake` and `closing` (`wait-closer`); the errors that detectors swallow;
the structure check; the signal table of the supervision skill; behaviour contracts.

**Excluded:**

- `HUNG`, `NOWAKE`, `CLOSABLE` and `SUBAGENT_SILENT`: only isolated. What each one says and when does not change, so the first,
  the third and the fourth stay muted when they already hold at the start. Whether any of them is retired is decided by the
  change on the inventory.
- What happened between two waits and is only a difference between two polls: a session that stopped at a permission
  prompt (`AWAITING`), that lost its process (`GONE`) or that crashed (`CRASH`). It is the inventory's as well.
- Telling again a line that came out and that the supervisor never acted on. The place is ready (design, D4).
- Taking `wait_events` apart beyond what these jobs need. It follows later and holds nothing back.
- Several pieces decide by themselves that work is hung (`HUNG`, `MODELSTALL`, `NOWAKE`, `SUBAGENT_SILENT`, `stalls`,
  `reviews`). One answer is the inventory's job.
- One job in one sentence for hooks, commands and skill texts: the check covers the modules of the package only.
- Limits of background work, the inventory of tasks, quieter automatic turns and independent acceptance. Each has its own
  change. This one adds their calls to the watcher when they are ready.
- `reviews.py` and its mark of what was told: it is being rewritten in the change on background work.
- One answer for liveness, presence and held projects; the Stop chain; `cmd_revive`; the lock without feature imports.
  The check freezes them so that they cannot grow. **This change does not make the whole system SOLID** and must not be
  reported as if it did.
- Any new deadline or threshold. Those that exist keep their values.

## Impact

- One new signal, `WATCHFAIL`.
- The first wait after the update tells what was muted, in one wake. After that, only repetitions.
- A supervisor whose turn was cut while its watcher ran is now found by the task that wakes supervisors.
- An unchanged file format: `announced/<key>.<name>.json`. One new file of that format,
  `announced/<key>.standing.json`, and one record for each watcher, `watching/<key>.json`.

Reuse: see `design.md`.
