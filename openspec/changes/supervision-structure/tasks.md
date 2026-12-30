# Tasks — supervision-structure

- [ ] 1. The structure check, in the validator and in the affected suite. (`supervision-code-structure`; R6)
  - [x] 1.1 Cycles, size, branches, silent handlers and second homes, with the baseline, its recording and the tests.
  - [ ] 1.2 `Job:` of each module, with its two tests; the baseline records the modules that lack it.
- [ ] 2. Pins of `wait` and `wait-closer` at the command line, green on the code before the change. (R3)
- [ ] 3. Isolation and memory. (R4)
  - [ ] 3.1 `told.py`: `announce_once` moves there with its format. No change of behaviour.
  - [ ] 3.2 `conditions.py`: each condition is a function. No change of behaviour.
  - [ ] 3.3 `detectors.py`: runner, `WATCHFAIL`, failed census, table of signals; `actions`, `rc` and `recycle` stop
        hiding their failures. (`watcher-detector-isolation`)
  - [ ] 3.4 Told after printed, in every line of `wait` and `wait-closer`; the unwritable memory. (`watcher-told-memory`)
- [ ] 4. Standing conditions: memory, repetition, one line for a finished session; self-test, signal table and reload
      notes of the skill. (`watcher-standing-conditions`; R1, R2, R7)
- [ ] 5. Behaviour contracts of 3 and 4, and the three deliberate undoings of `VERIFY.md`.
- [ ] 6. `wait_events` taken apart, one step per commit, pins green at each one; the baseline goes down with each. (R3)
- [ ] 7. Calls of the other changes in the watcher, when they are ready. (R5)
- [ ] 8. Complete suite in the cloud. (whoever integrates)
- [ ] 9. A real supervisor observed on an installed machine: a re-arm with something already stuck. (whoever installs)
