# Design — supervision-structure

## D1. A ratchet, not a wall
The code does not meet the limits today (41 functions over 60 lines, 59 modules in one cycle). A limit that fails at once would be
switched off. The baseline accepts what exists, by name and figure, and only lets it shrink. "Better but not recorded" also
fails: otherwise a function that went from 400 lines to 80 could grow back to 400 unnoticed.

Limits: 60 lines and 15 branches leave out nearly all of the present functions (26 of the package are longer), so what is over them
is really an exception. The selftest is not measured: it is a script of cases, not product code.

The check lives in the validator because every suite, the affected one included, already runs it.

## D2. One question, one home
Six questions are answered in many places (which locks exist, what was told, is a process alive, is the project held, is
the developer present, who may be woken). The check counts the places outside the agreed home. `told.py` exists from this
change; the other homes are named so that nobody adds one more copy, and are built when their code is next touched.

## D3. One runner for every detector
`detectors.Round` is one poll. `run(name, detect)` returns the lines of a detector or, if it raises, writes the
traceback and keeps the failure. The guarantees are the runner's, so a detector cannot forget them. A detector that catches
its own failure to stay quiet hides it; `actions`, `rc` and `recycle` stop doing that.

Conditions of sessions run one by one per session: one unreadable transcript costs one session, not the rest.

If the census itself fails, the detectors that need it work with the last good one; the comparison with the previous poll
starts at the first good one.

## D4. Told after printed
`told.after(save)` runs `save` at once outside a round, so other callers do not change. Inside one it is kept, and
`Round.finish` prints, flushes and only then saves. What was not printed is dropped. The order chosen can tell something
twice (a stop between print and save) and never zero times. Two watchers of the same supervisor could, in the same
second, both tell it; the lock used to prevent that, and losing a signal is worse.

## D5. Already true at the start
Muting existed to avoid a wait that ends at once every round. The memory of what was told does that job better: it survives the
re-arm and knows when it is due again. 120 minutes is the repetition `NOWAKE` and `QUEUED` already have. `IDLE` and
`MODE` are not repeated: the first says that a session ended a turn, which is no fault, and the second may be the developer's choice.

The memory belongs to the supervisor (`<owner>|<kind>:<subject>@<episode>`): one that takes over hears it all once.

## D6. Pins before the knife
`test_supervisor_watch_contract.py` runs the real command and looks at the exit code, the lines and the files. It is
committed against the old code first. Cases that this change alters on purpose are written as they are today and changed
in the commit that alters them, so the difference can be read.
