# Tasks — supervision-structure

- [x] 1. The structure check, in the validator and in the affected suite. (`supervision-code-structure`; R6)
  - [x] 1.1 Cycles, size, branches, silent handlers and second homes, with the baseline, its recording and the tests.
  - [x] 1.2 `Job:` of each module; an observer never acts; one writer for each state file; the handlers that escaped. A
        deliberate violation for each.
- [x] 2. Pins of `wait` and `wait-closer` at the command line, green on the code before the change. (R3)
- [ ] 3. Isolation and memory. (R4)
  - [x] 3.1 `lock_store.py`, `signals.py` and `told.py` (`announce_once` moves there with its format, and the two paths of the
        reserve mode). No change of behaviour.
  - [x] 3.2 `conditions.py`: each condition is a function. No change of behaviour.
  - [ ] 3.3 `detectors.py`: runner, `WATCHFAIL`, failed census, table of signals, failures that were swallowed, `REGISTRY_BIG`
        in the list. (`watcher-detector-isolation`, `developer-question-batches`, `questions-session-top-level`)
  - [ ] 3.4 Told after printed, in every line of `wait` and `wait-closer`; the unwritable folder. (`watcher-told-memory`)
- [ ] 4. Standing conditions: memory, one clock for the repetitions; self-test, signal table and reload notes of the
      skill. (`watcher-standing-conditions`; R1, R2, R7)
- [ ] 5. Behaviour contracts of 3 and 4, and the deliberate undoings of `VERIFY.md`.
- [ ] 6. Complete suite in the cloud. (whoever integrates)
- [ ] 7. A real supervisor observed on an installed machine: a re-arm with something already stuck. (whoever installs)

Later, written and not started:

- [ ] 8. The sign of life: failing tests first, then `watching.py`, `lock.held_age` and the readers of D8.
      (`supervisor-sign-of-life`, `account-switch-questions-resume`; R8)
  - [ ] 8.1 The texts that become false: `vigilancia.md`, `arranque.md`, the help of `wait --owner`; and the specification and
        tasks of `supervisor-subprojects` that name `beat_owner`.
- [ ] 9. The call of the inventory in the watcher, when it is ready. (R5)

## Next step

Task 3.1, a move without change of behaviour, one commit for each module:

1. `lock_store.py`: `Store` with what it needs from `lock`; it imports only `util`. `lock.Store` stays as a name. The check
   names `lock` as the module that writes locks (`LOCK_OWNER` in `scripts/catalog/structure.py`): it must still pass.
2. `signals.py`: `GUARD_EVENTS` and `SIGNALS` as they are; `lint` imports them from there; `watch.SIGNALS` and
   `watch.GUARD_EVENTS` stay as names. The table by detector comes with 3.3.
3. `told.py`: `announce_once` with its format, and the two paths of the reserve mode; `cloud.announce_once`,
   `watch.fallback_root` and `watch.fallback_watch_path` stay as names. It imports `util` and `lock_store` only.

Done when the 23 pins pass unchanged, `watch` is out of the import cycle, no measure of the check is higher and the baseline
is recorded lower. Every new module begins with `Job:`.

Apart, not part of this change: `verdicts.close_verdict` returns nothing when a typed message stands right before the closing
words, with no tool call in between, so that session is offered for closing only after two hours of quiet. The loop that
reads the last message backwards must stop at an earlier message instead of taking it for a later one. Failing test first,
in a fix of its own.
