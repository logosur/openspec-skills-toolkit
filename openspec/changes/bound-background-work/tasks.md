# Tasks — bound-background-work

The first delivery was written, judged against this specification by somebody else and attacked by another. It was rejected (`GAPS.md`, "Second
round"). The specification was amended; the code under `global/` is still the rejected one. This list redoes it.

Order: red test, smallest code, next one. A box is ticked only with its proof in the repository: the name of the test, or the output in `VERIFY.md`.
Every test asks for the exact minute, never for a range.

## Done before the rejection, and still valid

- [x] The modules of design D7, the ledger of goals, the keys and the signal `TASKOVERDUE`. Every requirement they hold is checked again below

## First delivery, again

- [x] 1. The attacks and the probes enter the repository as tests that fail today, before any code: `test_background_attacks.py`, in the style of the
      replays, with synthetic data only. Their red output on the present tip goes into `VERIFY.md`, test by test
      - `HiddenWorkTest`: `test_r0_3_a_watcher_with_company`, `test_r0_4_a_helper_of_a_workflow`, `test_r0_5_it_hangs_below_a_helper_that_writes`,
        `test_r0_6_moved_to_the_background`, `test_r0_7_a_loop_left_behind`, `test_r0_8_a_window_for_the_owner`, `test_r0_11_what_a_job_covers`, `test_r2_16_waiting_for_nothing`
      - `LostEndTest`: `test_r0_2_silent_for_two_days`, `test_r0_9_its_record_is_lost` (deleted, half a line, unreadable), `test_r1_9_nobody_saw_the_end`,
        `test_r7_8_a_helper_that_was_cut`, `test_r7_10_three_days_later`, `test_r0_12_every_way_to_finish` (records of the real shape, with invented content),
        `test_r7_13_it_left_something_running`
      - `NotProgressTest`: `test_r1_7_waits_in_pieces`, `test_r1_8_the_same_failure_again_and_again`, `test_r1_10_it_ends_well_and_says_nothing_new`,
        `test_r4_8_a_line_at_the_start`, `test_r4_9_it_asks_and_it_has_not_come`, `test_r4_12_the_same_error_with_other_orders`,
        `test_r5_4_a_loop_with_new_words`, `test_r5_6_two_texts_in_turns`, `test_r1_13_waits_of_other_kinds`, `test_r4_13_one_byte_a_minute`,
        `test_r6_9_nothing_to_show_and_it_had`
      - `HealthyTest`: `test_r1_11_a_server_that_starts`, `test_r2_13_a_runner_that_says_nothing`, `test_r4_10_orders_that_work`,
        `test_r4_11_three_times_and_then_work`, `test_r4_14_a_part_never_read`, `test_r4_15_three_times_and_then_it_only_reads`,
        `test_r4_16_an_error_left_behind`, `test_r5_7_a_late_answer`, `test_r0_10_what_is_not_work_of_anybody`, `test_r2_15_waiting_for_a_long_good_test`,
        `test_r2_17_one_job_told_once`, `test_r8_5_six_in_a_queue_that_moves`
      - `QueueTest`: `test_r8_6_its_holder_hangs`, `test_r9_1_the_night_of_the_queue` (both queues)
      - `ClockTest`: `test_r1_12_three_hours_back`; `RunnerTest`: `test_r2_3_called_a_test`
      - `FailingLookTest`: `test_r13_3_a_busy_file`, `test_r13_4_one_unreadable_among_two`
- [x] 2. The clauses that no test covered: `test_r2_12_the_longest_one`, `test_r2_14_too_long`, `test_r4_7_nothing_to_measure`,
      `test_r5_5_no_process_left`, `test_r6_7_more_than_the_most`, `test_r6_8_a_server_for_longer`, `test_r7_11_a_sentence_for_anything`,
      `test_r7_12_nobody_above`, `test_r8_3_real_work_goes_on` (to 145), `test_r9_7_nobody_answers`, `test_r9_8_what_launched_it_is_gone`,
      `test_r3_4_a_helper_and_its_command`, `test_r3_6_it_advances`.
      Proof: `test_background_clauses`, 12 tests, and `test_r8_3` in the replays
- [x] 3. The older replays and the matrix corrected to the exact minutes of design D2 (R1.2, R2.1, R2.2, R2.5, R2.6, R2.9, R3.2, R5.1, R6.1, R6.4, R6.5, R8.2,
      R9.1) and to every way of joining, launching and ending; seen to fail.
      Proof: `test_background_replays`, 75 tests; `test_background_matrix`, 63 combinations; the minutes that changed, in `VERIFY.md`
- [x] 4. The list of tasks: any depth, the commands of helpers, loose processes, the watcher alone, what cannot be read, the ends of each kind of helper,
      the trees left out (R0 to R0e, R13, D1, D13).
      Proof: `HiddenWorkTest`, `LostEndTest`, `FailingLookTest` of both files, `WhatCountsTest`, R3.4
- [x] 5. A wait takes the state of its job (R2e). What is a test: the program and nothing else, the table of D12, `test_runners` (R2c).
      Proof: R2.3, R2.4, R2.10, R2.13, R2.15, R2.16, R2.17
- [x] 6. Progress, news and repetitions, one function for the three places (R4 to R4d).
      Proof: `NotProgressTest`, `ProgressTest`, R4.10 to R4.16, R5.4, R5.6
- [x] 7. Ends: nobody saw it, the same error, what ends and says nothing, a helper that was cut (R1c, R1d, R7c).
      Proof: R1.6 to R1.11, R1.13, R7.7, R7.8, R7.13, R0.12
- [x] 8. The clock that goes back (R1e); cases read from the ledger, and what cleaning may remove (R7b).
      Proof: R1.12, R7.1, R7.4, R7.10, R0.9
- [x] 9. The one rule of the supervisor, the grace of 10 and the second look at 5; services and parked work go on being reviewed;
      a queue that moves is told once, and `QUEUESTALL` is not touched:
      `test_r8_7_the_signal_of_the_queue_goes_on`, and `test_both_ask_each_at_its_minute` in `test_supervisor_fairness` (R2d, R3, R8, R8b, R9, D2).
      Proof: `QueueTest`, `OtherWorkTest`, `QuietTest`, `SupervisorLineTest`, the matrix, `TrueExitTest` with R8.7
- [x] 10. Answers: a text already used, no processes left, a late one, and who gives time to what (R5, R6b).
      Proof: `AnswerTest`, R5.5, R5.7, R6.7, R6.8, R6.9
- [ ] 11. The three contracts with the ids and statements of D14 (written, they do not change any more), the one of the mode that records, their tests, and the
      list for the owner; the table of signals of the skill
- [ ] 12. Older tests that asserted the opposite: same names, corrected bodies. Every one of them listed in `VERIFY.md`, with what it said and what it says
- [ ] 13. Bring in `origin/main`; related suites, `validate-toolkit`, `privacy-check`, `behavior_check`, with their output in `VERIFY.md`
- [ ] 14. Coverage of the changed lines and injected faults, with every survivor listed
- [x] 15. The two classes, the mode that only records and the check that switches it on (R16 to R16c, D15). `test_background_share.py`, written first and with synthetic records:
      `test_r16_1_a_hung_command_below_the_most` (what is told is compared, text by text, with the program without the change),
      `test_r16_2_the_file_cannot_be_written`, `test_r16_3_too_few_records`, `test_r16_4_over_a_ceiling` (one that fails if tasks past their limit are left out
      of the count), `test_r16_5_a_setting_alone`, `test_r16_6_a_rule_that_never_speaks`, `test_r16_7_it_passes`,
      `test_r16_8_ends_without_a_result`, `test_r16_9_a_wait_for_nothing`, `test_r16_10_hours_of_approvals`, `test_r16_11_the_look_fails`,
      `test_r16_12_what_only_looks_old`, `test_r16_13_the_end_was_seen_later`, `test_r16_14_healthy_and_very_long`; and for what was
      missing in the records, `test_r16b_trees_that_nobody_launched`, `test_r16c_once_it_speaks_the_answers_are_recorded`, `test_r16c_a_look_that_fails_is_recorded` and
      `test_r16_8_a_joined_session_closes_with_its_command`. No real record enters the repository
- [x] 15b. The account of R16d (amended after the sixth review): `test_r16_15_product_and_hour`, `test_r16_16_its_hour_passed`, `test_r16_17_twice_with_nothing`,
      `test_r16_18_no_account`, `test_r16_19_in_a_queue_that_moves`, `test_r16_21_it_only_reads`, `test_r16_22_the_supervisor_decides` and `test_r16_20_a_replay_that_could_not_measure`, in `test_background_share.py`
- [ ] 16. The attacks again, and new ones, by somebody who wrote none of this; full suite in the cloud (the supervisor)
- [ ] 17. The yes of the owner to the three contracts of D14, before installing. Installed with only the certain notices on, seven days of real use; the three hangs provoked in a trial project, by somebody who wrote none of this. Then
      `limits-check`, with its output in `VERIFY.md`. If it fails, back to the specification with the records; the ceilings are not raised
- [ ] 18. Only after it passed: the other notices on, and the cases on a real machine of `VERIFY.md`

## Second delivery

Until then these requirements are not met, and nobody may say so.

- [ ] 19. Idleness of a session that only answers (R12)
- [ ] 20. Causes: errors of the provider and errors that no retry heals (R15.1, rest of R15b). Meanwhile a helper cut by the provider is an open case (R7c),
      and it counts as a try
- [ ] 21. What the owner stopped himself (R7.6): meanwhile it is an open case like any other
