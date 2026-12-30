# Tasks — bound-background-work

Order: red test, smallest code, next one. Nothing under `global/` is accepted yet: the draft in the branch is corrected by this list.

- [ ] 1. Replays and cases corrected to this specification, run against `origin/main` and seen to fail for their own reason
      (all; output kept)
- [ ] 2. `goals.py`: the goal, its tries, their causes and ends, the durations (R1 to R1c, R7c, R15, R15b, D1)
- [ ] 3. `progress.py`: output, open files, threads, repeated errors (R4, R4b)
- [ ] 4. `limits.py`: age, limit, what a test and a service are, when a review is due (R2 to R2d, R3, R6, D2)
- [ ] 5. `reviews.py` and the hook: the list of tasks, what each answer needs, the open case without live tasks, folders without a
      repository (R0, R3b, R3c, R5, R7, R13)
- [ ] 6. `exits.py`: park, more time, replacement, not needed (R6b, R7b, R7d, R7e, R8)
- [ ] 7. `overdue.py`: the line, its repetition, the turn of the supervisor, the look that fails; `REVIEWLATE` retired
      (R9 to R10, R13, R14)
- [ ] 8. `queue-exit`, one signal for one job, and idleness (fairness delta, R12)
- [ ] 9. Keys in `settings.py` and `supervision.json`, the signal in `watch.py` and in the table of the skill, behaviour contracts
- [ ] 10. Older tests that asserted the opposite: same names, corrected bodies; what needs the approval of the owner, listed
- [ ] 11. Coverage of the changed lines and injected faults, with every survivor listed
- [ ] 12. Recorded reviews of real sessions replayed: the share of false alarms
- [ ] 13. Related suites, `validate-toolkit`, `privacy-check`, `behavior_check`; `VERIFY.md` filled in
- [ ] 14. Full suite in the cloud (the supervisor)
- [ ] 15. Provoked failures in a trial project and seven days of observation, by somebody who wrote none of this
