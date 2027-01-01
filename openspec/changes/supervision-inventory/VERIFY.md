# VERIFY — supervision-inventory

> **Date:** 2026-12-30. Plan written before the code; "Result" is filled with what was run.

Tests in `scripts/toolkit/tests/pieces/`: `sources` = `test_inventory_sources`, `rules` = `test_inventory_rules`, `pass` =
`test_inventory_pass`, `wiring` = `test_inventory_wiring`. One row for each scenario of the specification, which has its GIVEN, WHEN and
THEN; each test names its row.

| Id | Requirement: scenario | Proof | Result |
|----|-----------------------|-------|--------|
| V-01 | Every session, helper and background process is a row: one of each | sources | sessions only, passed: `test_one_row_for_each_session_that_is_not_archived`; the rest is border: helpers and commands are no rows (design D13) |
| V-02 | Every session, helper and background process is a row: A project without a supervisor | sources | no test of its own: sessions are listed by the same code with and without a supervisor |
| V-03 | Every session, helper and background process is a row: A helper that has been silent for many hours | sources | border: helpers and commands are no rows (design D13) |
| V-04 | Every session, helper and background process is a row: cut while the machine was off | sources | border: helpers and commands are no rows (design D13) |
| V-05 | Every session, helper and background process is a row: A process whose folder is gone | sources | border: helpers and commands are no rows (design D13) |
| V-06 | What is left out is counted: processes of the desktop | sources | border: helpers and commands are no rows (design D13) |
| V-07 | What is left out is counted: A program nobody foresaw | sources | border: helpers and commands are no rows (design D13) |
| V-08 | A helper that ended has not necessarily delivered: cut by an error of the api | sources, rules | border: helpers and commands are no rows (design D13) |
| V-09 | A helper that ended has not necessarily delivered: it talks about an error | sources, rules | border: helpers and commands are no rows (design D13) |
| V-10 | A helper that ended has not necessarily delivered: it ended waiting | sources, rules | border: helpers and commands are no rows (design D13) |
| V-11 | What cannot be read is an alarm and not a death: A source hangs or fails | pass | passed: `test_it_raises`, `test_it_never_returns`, `test_it_answers_rubbish`, `test_it_comes_back` |
| V-12 | What cannot be read is an alarm and not a death: one transcript that cannot be read | pass | passed: `test_a_row_that_cannot_be_read_twice_is_unread`, `test_a_transcript_that_cannot_be_read` |
| V-13 | What cannot be read is an alarm and not a death: the list of processes comes empty | pass | passed: `test_no_process_can_be_read`, `test_a_list_of_processes_that_comes_empty_is_a_failure` |
| V-14 | What is unknown is an alarm: A new type of source | rules, pass | passed: `test_a_new_type_nobody_wrote_rules_for`, `test_it_reaches_the_supervisor`, `test_what_is_unknown_is_an_alarm` |
| V-15 | What is unknown is an alarm: A limit raised until nothing is late | rules, pass | passed: `test_a_limit_raised_until_nothing_is_late`; rules only |
| V-16 | The owner is who launched it: the one that launched it is gone | rules, sources | partial, passed: `test_the_supervisor_of_its_project_answers_for_a_session`; who launched it is not read |
| V-17 | The owner is who launched it: A leftover where somebody works | rules, sources | border: helpers and commands are no rows (design D13) |
| V-18 | The owner is who launched it: the supervisor is relayed | rules, sources | passed: `test_a_relay_does_not_move_the_age` |
| V-19 | What the owner of the machine started by hand is theirs: A server in a terminal and an editor from the menu | sources, rules | border: helpers and commands are no rows (design D13) |
| V-20 | Progress is measured on the thing itself: A session that repeats itself | sources, rules | passed: `test_repeating_is_said`, `test_the_same_readings_again_are_not_steps` |
| V-21 | Progress is measured on the thing itself: A loop with new text | sources, rules | passed: `test_new_orders_without_a_product` |
| V-22 | Progress is measured on the thing itself: busy for ever | sources, rules | sessions only: passed: `test_new_orders_without_a_product` |
| V-23 | Progress is measured on the thing itself: reading, and long work | sources, rules | passed: `test_a_supervisor_has_twice_as_long_and_the_start_is_a_product`, `test_products` |
| V-24 | What is said is never progress: A false answer | rules, sources | passed: `test_what_did_not_happen_is_not_a_product` |
| V-25 | What is said is never progress: the watcher keeps the lock | rules, sources | passed: `test_the_watcher_is_its_live_process_and_the_lock_says_nothing` |
| V-26 | What is said is never progress: A helper works and its session does not | rules, sources | passed: `test_a_helper_excuses_while_it_advances`; rules only |
| V-27 | Everything at work has a deadline: A hung session | rules, sources | passed: `test_a_hung_session`, `test_a_hung_turn_says_its_last_step_and_what_it_had_running` |
| V-28 | Everything at work has a deadline: A legitimate long test beside a hung one | rules, sources | passed: `test_something_that_runs_excuses_within_its_limit`, `test_a_test_that_runs_is_a_wait` |
| V-29 | Everything at work has a deadline: called a test | rules, sources | border: helpers and commands are no rows (design D13) |
| V-30 | Everything at work has a deadline: an approval nobody sees | rules, sources | passed: `test_an_approval_nobody_sees`, `test_an_order_that_ends_at_once_open_and_without_a_process` |
| V-31 | Everything at work has a deadline: cut in the middle | rules, sources | passed: `test_cut_in_the_middle`, `test_nothing_is_missing_from_a_supervision_held_back` |
| V-32 | A supervisor at rest has a live watcher: its watcher died | rules, sources | passed: `test_a_supervisor_at_rest_needs_its_watcher`, `test_a_supervisor_without_a_watcher` |
| V-33 | A supervisor at rest has a live watcher: on guard for hours | rules, sources | passed: `test_a_supervisor_at_rest_needs_its_watcher` |
| V-34 | A wait comes from a closed list and has an end: waiting for a long test | rules, sources | passed: `test_a_test_that_runs_is_a_wait`, `test_a_supervisor_waiting_for_its_test_is_not_hung` |
| V-35 | A wait comes from a closed list and has an end: what it waits for hangs | rules, sources | passed: `test_waiting_for_another_row`; rules only |
| V-36 | A wait comes from a closed list and has an end: waiting for something that ended | rules, sources | passed: `test_waiting_for_another_row`; rules only |
| V-37 | A wait comes from a closed list and has an end: the usage limit | rules, sources | passed: `test_the_usage_limit`, `test_the_usage_limit_and_when_it_is_renewed` |
| V-38 | A wait comes from a closed list and has an end: A question to the owner | rules, sources | passed: `test_a_dialog_has_an_hour` |
| V-39 | Many at once are one alarm: the provider does not answer | rules, pass | passed: `test_many_at_once_are_one_alarm_that_keeps_its_first_age` |
| V-40 | Many at once are one alarm: two of six | rules, pass | passed: `test_two_of_six_are_two_alarms` |
| V-41 | An alarm climbs until somebody can act: A hung session of a supervised project | wiring, pass | passed: `test_the_armed_watcher_prints_it`, `test_a_row_is_said_once_and_again_when_its_reason_changes`, `test_what_the_watcher_said_before_is_not_said_twice`, `test_the_questions_session_at_its_dialog_waits_for_him`, `test_a_session_asleep_by_his_order_is_no_row` |
| V-42 | An alarm climbs until somebody can act: many rows | wiring, pass | the notice is grouped (`run._line`); no test with many rows |
| V-43 | An alarm climbs until somebody can act: the supervisor is in the middle of a turn | wiring, pass | not built: needs the calls of `watch.py`, `hook.py` and `watchdog.py` |
| V-44 | An alarm climbs until somebody can act: nobody solves it, or nobody is there | wiring, pass | passed: `test_the_owner_hears_after_half_an_hour_and_not_again_for_hours` |
| V-45 | An alarm climbs until somebody can act: the notice cannot be shown | wiring, pass | passed: `test_a_notice_that_cannot_be_shown_is_sent_again` |
| V-46 | Nobody is told twice for one thing: the review did its work | rules | border: helpers and commands are no rows (design D13) |
| V-47 | Nobody is told twice for one thing: the review failed | rules | border: helpers and commands are no rows (design D13) |
| V-48 | Nobody is told twice for one thing: its session hangs too | rules | border: helpers and commands are no rows (design D13) |
| V-49 | Coming back is not being late: eight hours asleep | pass | passed: `test_after_a_long_gap_what_was_in_time_gets_one_quiet_limit` |
| V-50 | The pass survives: it hangs | pass, wiring | partial, passed: `test_it_never_returns`; the limit of the whole child process is its caller's, needs the calls of `watch.py`, `hook.py` and `watchdog.py` |
| V-51 | The pass survives: the timer died and the watchers hide it | pass, wiring | not built: needs the calls of `watch.py`, `hook.py` and `watchdog.py` |
| V-52 | The pass survives: A slow pass that lost its turn | pass, wiring | partial, passed: `test_two_passes_at_once_and_only_one_writes`; no take-over of a lock held by a live hung pass |
| V-53 | The pass survives: the memory is damaged | pass, wiring | passed: `test_a_memory_that_is_damaged_or_gone_is_said` |
| V-54 | The first notice does not wait for the timer: due between two passes | wiring | not built: needs the calls of `watch.py`, `hook.py` and `watchdog.py` |
| V-55 | The first notice does not wait for the timer: it advanced in between | wiring | not built: needs the calls of `watch.py`, `hook.py` and `watchdog.py` |
| V-56 | It only looks, and it is cheap: everything in alarm | pass, sources | passed: `test_ten_passes_with_everything_in_alarm`, `test_it_only_reads` |
| V-57 | It only looks, and it is cheap: A secret in a command | pass, sources | passed: `test_a_secret_in_a_command_is_not_shown` |
| V-58 | It starts in shadow and by project: measuring the noise | wiring, pass | passed: `test_shadow_writes_down_and_tells_nobody` |
| V-59 | It starts in shadow and by project: one project first | wiring, pass | not built: `mode` is of the machine, not of a project |
| V-60 | It starts in shadow and by project: the owner opened it and left | wiring, pass | partial, passed: `test_nobody_is_told_of_what_is_held_back`; no source reports that the owner is there |
| V-61 | The listing answers what is going on: A surprise question | wiring | sessions only: passed: `test_the_listing_says_what_it_does_not_look_at` |
| V-62 | The listing answers what is going on: A hung supervisor | wiring | passed: `test_a_hung_supervisor_is_one_row_of_format_one` |
| V-63 | One place decides each thing: somebody mixes them later | rules | passed: `test_nobody_mixes_them` |

Beyond the scenarios:

| Id | GIVEN / WHEN / THEN | Proof | Result |
|----|---------------------|-------|--------|
| V-64 | a clock that goes back, or a record dated later than the pass / a pass / `unknown-state` | rules | passed: `test_what_is_unknown_is_an_alarm`; no test of a record dated in the future |
| V-65 | every combination of supervisor in a turn, at rest with and without watcher, on guard, relayed, absent, at each age / the party of D6 | rules, wiring | passed: `test_who_is_told`; rows of sessions |
| V-66 | a project divided in parts / a hung session of one part / the supervisor of that part is told | wiring | no test of its own |
| V-67 | two passes at once, the timer and a watcher / both end / one file, whole | pass | passed: `test_two_passes_at_once_and_only_one_writes` |
| V-68 | compaction of the context, a slow start, a healthy long run, a session that waits for a person / a pass / no alarm, or the reason of its wait | sources, rules | partial, passed: `test_compaction_does_not_open_a_turn`, `test_a_dialog_has_an_hour` |
| V-69 | a pass over a real machine, state in a temporary folder / within `pass_budget_s`, every alarm explained | live, read only | passed for one remembered pass, shadow, temporary state, 59 rows: 3.4 s wall and 2.4 s of user processor time, under `pass_budget_s`. Two alarms, both as specified: a question to the owner open for more than its hour, and the `unread` (from the second pass) of a supervision whose session has no conversation and that nobody declared asleep |
| V-70 | 48 hours in shadow / the conditions of D9, judged by another | live | open: live, after installation, judged by another |
| V-71 | a hung session, helper, command and supervisor planted, one project `on` / nobody helps / told at the times of D6; then seven days of normal work with a restart | live, by somebody else | open: live, after installation, judged by another |
| V-72 | `skill-lint`, `validate-toolkit`, `privacy-check`, `behavior_check` | commands | passed on 2027-01-01: `skill-lint` ok (3 deadlines without detector, as before), `validate-toolkit` 0/0, `privacy-check` 0 findings over the range, `behavior_check` GREEN (13 contracts, 210 behaviours) |
| V-73 | full suite in the cloud | the supervisor | open: cloud |
| V-74 | a watcher at rest: N passes over an unchanged state (`test_watcher_rest`) / no record read again, one listing per folder and pass; measured before and after (design D16) | test, live, read only | passed on 2027-01-01; 51.3 % of one core before and 17.1 % after; the target of 5 % is not reached |

## Not proven

Run on 2027-01-01, focused files only, on this machine under load; the full suite is the cloud run (V-73).

No test executes: V-02, V-42, V-43, V-51, V-54, V-55, V-66, V-70, V-71, V-73, what is behind the border (V-03 to V-10, V-17,
V-19, V-29, V-46 to V-48) and what is not built (V-59).
