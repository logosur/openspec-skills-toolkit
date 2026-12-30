# Supervision structure

## Why

The watcher (`supervisor-lock wait`) is one function of 493 lines that asks some twenty questions in a row. Four faults
follow from that shape:

- a condition that is already true when the wait starts is muted until it changes, so a session that was stuck before the
  supervisor re-armed is never named (only `NOWAKE` and `CUT` escape, each with its own exception);
- "already told" is saved before the line is printed: a watcher that stops in between loses the signal for good;
- several detectors have no guard of their own, so one that fails ends the whole wait, and others swallow their failure
  without a word;
- nothing stops the shape from getting worse: 59 of the 79 modules import each other in one cycle, and nobody measures it.

## What Changes

- A structure check in `scripts/validate-toolkit.py` with a saved baseline that may only improve.
- Every detector of the watcher runs by itself: a failure is written down, becomes the signal `WATCHFAIL` and never
  silences the others.
- "Told" becomes true after the line is out, in one module (`told.py`).
- One rule for a condition that already holds when the wait starts: it is announced, once per episode, with a stated
  repetition.
- `wait_events` is taken apart afterwards, one step per commit, only while the tests that pin it stay green.

## Impact

- Code: `global/scripts/lib/supervisor/{watch,told,detectors,cloud,interrupted,verdicts,stalls,actions,rc,recycle}.py`,
  `scripts/catalog/structure.py`, `scripts/validate-toolkit.py`.
- One new signal, `WATCHFAIL`, in the signal table of the supervision skill.
- A supervisor that re-arms hears, once, about conditions it used to have to find in the census.
- Not included: the limits of background work, the inventory of tasks, quieter automatic turns and independent
  acceptance. Each has its own change; this one adds their calls to the watcher when they are ready.
