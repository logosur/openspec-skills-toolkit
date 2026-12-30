# Tasks — bound-background-work

Order: red test, smallest code, next one. Nothing under `global/` is accepted yet: the draft in the branch is corrected by this list.

- [ ] 1. Replays and cases corrected to this specification, run against `origin/main` and seen to fail for their own reason
      (R1 to R14; output kept)
- [ ] 2. `goals.py`: the goal, its tries, its durations, how a try ended (R1, D1)
- [ ] 3. `progress.py`: output, threads, repeated errors (R4)
- [ ] 4. `limits.py`: age, limit, usual duration, when a review is due (R2, R3, D2)
- [ ] 5. `reviews.py` and the hook: what each answer needs, the open case without live tasks, folders without a repository
      (R3, R5, R13)
- [ ] 6. `exits.py`: cloud, park, extension, replacement, not needed (R6, R7, R8)
- [ ] 7. `overdue.py` and `standing.py`: the line, its repetition, the turn of the supervisor, the hour without progress, the look
      that fails (R9, R10, R11, R13)
- [ ] 8. `queue-exit` and idleness (R8, R12)
- [ ] 9. Keys in `settings.py` and `supervision.json`, the signal in `watch.py` and in the table of the skill, behaviour contracts
- [ ] 10. Older tests that asserted the opposite: same names, corrected bodies; what needs the approval of the owner, listed
- [ ] 11. Coverage of the changed lines and injected faults, with every survivor listed
- [ ] 12. Recorded reviews of real sessions replayed: the share of false alarms
- [ ] 13. Related suites, `validate-toolkit`, `privacy-check`, `behavior_check`; `VERIFY.md` filled in
- [ ] 14. Full suite in the cloud (the supervisor)
- [ ] 15. Provoked failures in a trial project and seven days of observation, by somebody who wrote none of this
