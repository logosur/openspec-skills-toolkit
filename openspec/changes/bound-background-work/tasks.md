# Tasks — bound-background-work

The first delivery was written, judged against this specification by somebody else and attacked by another. It was rejected (`GAPS.md`, "Second
round"). The specification was amended; the code under `global/` is still the rejected one. This list redoes it.

Order: red test, smallest code, next one. A box is ticked only with its proof in the repository: the name of the test, or the output in `VERIFY.md`.
Every test asks for the exact minute, never for a range.

## Done before the rejection, and still valid

- [x] The modules of design D7, the ledger of goals, the keys and the signal `TASKOVERDUE`. Every requirement they hold is checked again below

## First delivery, again

- [ ] 1. The attacks and the probes enter the repository as tests that fail today, before any code: `test_background_attacks.py`, in the style of the
      replays, with synthetic data only. Their red output on the present tip goes into `VERIFY.md`, test by test
      - `HiddenWorkTest`: `test_r0_3_a_watcher_with_company`, `test_r0_4_a_helper_of_a_workflow`, `test_r0_5_it_hangs_below_a_helper_that_writes`,
        `test_r0_6_moved_to_the_background`, `test_r0_7_a_loop_left_behind`, `test_r0_8_a_window_for_the_owner`
      - `LostEndTest`: `test_r0_2_silent_for_two_days`, `test_r0_9_its_record_is_lost` (deleted, half a line, unreadable), `test_r1_9_nobody_saw_the_end`,
        `test_r7_8_a_helper_that_was_cut`, `test_r7_10_three_days_later`
      - `NotProgressTest`: `test_r1_7_waits_in_pieces`, `test_r1_8_the_same_failure_again_and_again`, `test_r1_10_it_ends_well_and_says_nothing_new`,
        `test_r4_8_a_line_at_the_start`, `test_r4_9_it_asks_and_it_has_not_come`, `test_r4_12_the_same_error_with_other_orders`,
        `test_r5_4_a_loop_with_new_words`, `test_r5_6_two_texts_in_turns`
      - `HealthyTest`: `test_r1_11_a_server_that_starts`, `test_r2_13_a_runner_that_says_nothing`, `test_r4_10_orders_that_work`,
        `test_r4_11_three_times_and_then_work`
      - `ClockTest`: `test_r1_12_three_hours_back`; `RunnerTest`: `test_r2_3_called_a_test`
      - `FailingLookTest`: `test_r13_3_a_busy_file`, `test_r13_4_one_unreadable_among_two`
- [ ] 2. The clauses that no test covered: `test_r2_12_the_longest_one`, `test_r2_14_too_long`, `test_r4_7_nothing_to_measure`,
      `test_r5_5_no_process_left`, `test_r6_7_more_than_the_most`, `test_r6_8_a_server_for_longer`, `test_r7_11_a_sentence_for_anything`,
      `test_r7_12_nobody_above`, `test_r8_3_real_work_goes_on` (to 145), `test_r9_7_nobody_answers`, `test_r9_8_what_launched_it_is_gone`,
      `test_r3_4_a_helper_and_its_command`, `test_r3_6_it_advances`
- [ ] 3. The older replays and the matrix corrected to the exact minutes of design D2 (R1.2, R2.1, R2.2, R2.5, R2.6, R2.9, R3.2, R5.1, R6.1, R6.4, R6.5, R8.2,
      R9.1) and to every way of joining, launching and ending; seen to fail
- [ ] 4. The list of tasks: any depth, the commands of helpers, loose processes, the watcher alone, what cannot be read (R0 to R0e, R13, D13)
- [ ] 5. What is a test: the program and nothing else, the table of D12, `test_runners` (R2c)
- [ ] 6. Progress, news and repetitions, one function for the three places (R4 to R4d)
- [ ] 7. Ends: nobody saw it, the same error, waits by the clock, a helper that was cut (R1c, R1d, R7c)
- [ ] 8. The clock that goes back (R1e); cases read from the ledger, and what cleaning may remove (R7b)
- [ ] 9. The one rule of the supervisor, the grace of 10 and the second look at 5; services and parked work go on being reviewed (R2d, R3, R8, R9, D2)
- [ ] 10. Answers: a text already used, no processes left (R5)
- [ ] 11. The three contracts with the statements of D14, their tests, and the list for the owner; the table of signals of the skill
- [ ] 12. Older tests that asserted the opposite: same names, corrected bodies. Every one of them listed in `VERIFY.md`, with what it said and what it says
- [ ] 13. Bring in `origin/main`; related suites, `validate-toolkit`, `privacy-check`, `behavior_check`, with their output in `VERIFY.md`
- [ ] 14. Coverage of the changed lines and injected faults, with every survivor listed
- [ ] 15. Recorded tasks of real sessions replayed: the share of false alarms, apart for commands with words and no counter, for commands of helpers and for
      loose processes. Above the 5 % of `VERIFY.md`, back to the specification
- [ ] 16. The attacks again, and new ones, by somebody who wrote none of this; full suite in the cloud (the supervisor)
- [ ] 17. Provoked failures in a trial project and seven days of observation, by somebody who wrote none of this

## Second delivery

Until then these requirements are not met, and nobody may say so.

- [ ] 18. Idleness of a session that only answers (R12)
- [ ] 19. One signal for one job (fairness delta 2): meanwhile a job of more than 60 minutes may be told by both
- [ ] 20. Causes: errors of the provider and errors that no retry heals (R15.1, rest of R15b). Meanwhile a helper cut by the provider is an open case (R7c),
      and it counts as a try
- [ ] 21. What the owner stopped himself (R7.6): meanwhile it is an open case like any other
