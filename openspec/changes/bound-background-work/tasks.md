# Tasks — bound-background-work

Order: red test, smallest code, next one. Nothing under `global/` is accepted yet: the draft in the branch is corrected by this list.

## First delivery: the limit, its detection and its end

- [x] 1. Replays and cases corrected to this specification, run against `origin/main` and seen to fail for their own reason
      (output kept)
- [x] 2. `goals.py`: the goal, its tries and ends, the durations, the third try (R1 to R1c, R7b, R7c for a restart, R15 for the
      count, D1)
- [x] 3. `progress.py`: output, open files, threads, repeated errors (R4, R4b)
- [x] 4. `limits.py`: age, limit, what a test and a service are, when a review is due (R2 to R2d, R3, R6, D2)
- [x] 5. `reviews.py` and the hook: the list of tasks, what each answer needs, the open case without live tasks, folders without a
      repository (R0, R3b, R3c, R5, R7, R13)
- [x] 6. `exits.py`: park, more time, replacement, not needed; `queue-exit` with the same check (R6b, R7d, R7e, R8, fairness delta 1)
- [x] 7. `overdue.py`: the line, its repetition, the turn of the supervisor, the look that fails; `REVIEWLATE` retired
      (R9 to R10, R13, R14)
- [x] 8. Keys in `settings.py` and `supervision.json`, the signal in `watch.py` and in the table of the skill, behaviour contracts
- [x] 9. Older tests that asserted the opposite: same names, corrected bodies; what needs the approval of the owner, listed
- [ ] 10. Coverage of the changed lines and injected faults, with every survivor listed
- [ ] 11. Recorded reviews of real sessions replayed: the share of false alarms
- [ ] 12. Related suites, `validate-toolkit`, `privacy-check`, `behavior_check`; `VERIFY.md` filled in
- [ ] 13. Full suite in the cloud (the supervisor)
- [ ] 14. Provoked failures in a trial project and seven days of observation, by somebody who wrote none of this

## Second delivery

Until then these requirements are not met, and nobody may say so.

- [ ] 15. Idleness of a session that only answers (R12)
- [ ] 16. One signal for one job (fairness delta 2): meanwhile a job of more than 60 minutes may be told by both
- [ ] 17. Causes: errors of the provider, errors that no retry heals, a cut of the environment by a limit or an account (rest of R15
      and R15b); meanwhile only the end of the session's process is known as one
- [ ] 18. A helper that ended without a result, and what the owner stopped himself (rest of R7c, R7.6)
