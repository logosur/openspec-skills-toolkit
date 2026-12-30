# Tasks — supervision-structure

- [ ] 1. The structure check, in the validator and in the affected suite. (`supervision-code-structure`; R6)
  - [x] 1.1 Cycles, size, branches, silent handlers and second homes, with the baseline, its recording and the tests.
  - [ ] 1.2 `Job:` of each module; an observer never acts; one writer for each state file; the handlers that escaped. A
        deliberate violation for each.
- [ ] 2. Pins of `wait` and `wait-closer` at the command line, green on the code before the change. (R3)
- [ ] 3. The sign of life: failing tests first, then `watching.py`, `lock.held_age` and the readers of D8.
      (`supervisor-sign-of-life`; R8)
- [ ] 4. Isolation and memory. (R4)
  - [ ] 4.1 `lock_store.py`, `signals.py` and `told.py` (`announce_once` moves there with its format). No change of behaviour.
  - [ ] 4.2 `conditions.py`: each condition is a function. No change of behaviour.
  - [ ] 4.3 `detectors.py`: runner, `WATCHFAIL`, failed census, table of signals, failures that were swallowed, `REGISTRY_BIG`
        in the list. (`watcher-detector-isolation`, `developer-question-batches`, `questions-session-top-level`)
  - [ ] 4.4 Told after printed, in every line of `wait` and `wait-closer`; the unwritable folder. (`watcher-told-memory`)
- [ ] 5. Standing conditions: memory, one clock for the repetitions; self-test, signal table and reload notes of the
      skill. (`watcher-standing-conditions`; R1, R2, R7)
- [ ] 6. Behaviour contracts of 3 to 5, and the deliberate undoings of `VERIFY.md`.
- [ ] 7. The call of the inventory in the watcher, when it is ready. (R5)
- [ ] 8. Complete suite in the cloud. (whoever integrates)
- [ ] 9. A real supervisor observed on an installed machine: a re-arm with something already stuck. (whoever installs)
