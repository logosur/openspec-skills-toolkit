# Tasks — heavy-job-queue-fairness

Rules for every task:

- Implementer: Sonnet. Write the named test first; watch it fail for the right reason; then the code.
- Run only the light checks named in each task. They are one test file, or a class or id with `-k`, through
  `python3 -m unittest`. Never the whole suite on the machine: task 14a runs it in the cloud.
- Every new test file goes under `scripts/toolkit/tests/pieces/`.
- Every test sets its thresholds in seconds through `<tmp>/config/heavy-job.json` and `CLAUDE_TOOLKIT_CONFIG_DIR`, as
  `test_heavy_job_yield.py` does (`YieldCase.configure`). Fractions of a minute are allowed (design D8).
- No existing test is edited to make it pass. If one breaks, the code is wrong, or the spec is: stop and say which.
- `H` stands for `global/scripts/heavy-job`; `T` for `scripts/toolkit/tests/pieces/`.

Parallel groups:

- **P1** = tasks 2, 3 and 4. They touch disjoint files and may run at the same time.
- Tasks 5 to 13 all edit `H`, so they run **one after another**, in order.
- **P2** = tasks 14a and 14b. They may run together after task 13.

## 0. Base

- [x] 0.1 Read the design and `H` (lines cited in design «Facts»). Record in this file any line that moved.
  - Files: none.
  - Check: none.
  - Result (2026-12-12): every cited anchor was read in `H` (4618 lines) and none moved: `pool_spec` 456, `probe_slots`
    527, `read_queue` 579, `waiters_ahead` 678, `developer_ordered_here` 732, `move_to_front` 791, `admission_block`
    1580, `pressure_block` 1737 (called at 3233), `cmd_memory` 3097, `acquire` 3161, `wait_for_turn` 3188, `project_of`
    3285, `waiter_info` 3316, `claim_slots` 3338, `stopped_while_waiting` 3410, `nested_job` 3492, `repo_key` 3505,
    `wait_for_exit` 3545, `cmd_run` 3948 (`release` 3989, called 4062), `cmd_hold` 4070 (exec 4102), `prune_detached`
    4265, `cmd_detached_runner` 4380 (calls `cmd_run` 4411), `cmd_stop` 4468, `DETACHED_KEEP_DAYS` 354,
    `watch_setting` 310. The job id of `cmd_run` and `cmd_hold` is created at 3970 and 4088.

## 1. Test sandbox (sequential, first)

- [x] 1.1 Add `setdefault` lines to `scripts/toolkit/tests/__init__.py`:
  - `HEAVY_JOB_HISTORY` points into a `tempfile.mkdtemp(prefix='heavy-job-history-')` directory, so no test writes the
    real ledger;
  - `HEAVY_JOB_JOURNAL_FILE` points to a nonexistent path, so no test reads the real journal.

  Add both names to the list that `LooseScriptProtectionTest` (`T/test_heavy_job_scope.py`) checks.
  - Files: `scripts/toolkit/tests/__init__.py`, `T/test_heavy_job_scope.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_scope -k LooseScriptProtectionTest`.

## 2. The developer's priority gets its first test (P1)

- [x] 2.1 Write the new file `T/test_heavy_job_dev_priority.py`.
  - `DeveloperPriorityTest::test_priority_order_moves_a_waiter_to_the_front`:
    - three waiters on a 1-slot pool;
    - `heavy-job priority <pid of the third> --order '<text>'`, with the presence check satisfied the way
      `developer_ordered_here` reads it (fake transcript in the sandbox);
    - the third starts before the first.
  - `::test_priority_without_presence_is_refused`: no transcript, so the command is refused and the order is unchanged.
  - The code already exists. These tests must pass with no change to `H`; if one fails, report it and do not touch `H`.
  - Files: `T/test_heavy_job_dev_priority.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_dev_priority`.

## 3. Policy module and simulator (P1)

- [x] 3.1 Tests first, in the new file `T/test_heavy_job_policy.py`. They use pure data, with no processes and no files:
  - `PassableTest`:
    - `test_a_fresh_waiter_passes_nobody`;
    - `test_a_long_waiter_passes_a_head_whose_weight_does_not_fit`;
    - `test_a_long_waiter_passes_a_head_blocked_by_its_memory`;
    - `test_a_long_waiter_passes_a_full_pool_head_that_could_start`;
    - `test_a_reserved_ticket_is_never_passed`;
    - `test_a_priority_ticket_is_never_passed`;
    - `test_order_is_kept_among_tickets_that_can_start`;
    - `test_the_light_and_short_pools_stay_fifo`;
    - `test_off_when_pass_after_is_zero`.
  - `SettingsTest`:
    - `test_reserve_not_above_pass_falls_back_with_one_line`;
    - `test_wrong_type_and_negative_fall_back`;
    - `test_fractions_are_accepted`.
  - `SimulationTest`, on the deterministic workload of design D7, built in the test from a fixed seed:
    - `test_old_policy_reproduces_a_real_queue` (old non-ML median ≥ 15 min);
    - `test_new_policy_halves_the_non_ml_median_wait` (new ≤ 0.5 × old);
    - `test_a_full_pool_job_waits_at_most_reserve_plus_longest_run`;
    - `test_short_jobs_over_the_limit_are_stopped_in_the_simulation`.
- [x] 3.2 Write the new file `global/scripts/lib/heavy_job_policy.py`. It holds:
  - `Ticket` (dataclass: `ts`, `weight`, `pool`, `priority`, `need`, `repo`, `short`);
  - `settings(raw) -> Settings` (defaults and fallbacks of design D8, with a list of warnings);
  - `reserved(t, now, s)`;
  - `passable(a, w, now, s, can_start)`;
  - `may_probe(w, ahead, now, s, can_start)`;
  - `defer_full_pool(head, behind, now, s, can_start)`;
  - `simulate(trace, policy, s) -> list[JobResult]`, a discrete-event replay with slots, the short lane, overstays and
    demotion.

  It uses only the standard library and no I/O. If `test_new_policy_halves…` fails, tune only the defaults, inside the
  meaning design D8 gives them. Record the values in design D8 and say so in the report; never change 0.5.
  - Files: `global/scripts/lib/heavy_job_policy.py`, `T/test_heavy_job_policy.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_policy`.

## 4. History ledger module (P1)

- [x] 4.1 Tests first, in the new file `T/test_heavy_job_history.py`:
  - `LedgerTest`:
    - `test_append_writes_one_json_line_with_mode_0600`;
    - `test_concurrent_appends_do_not_interleave` (two processes, 200 lines each);
    - `test_rotation_keeps_the_old_lines_in_dot_one`;
    - `test_an_unwritable_ledger_never_raises_and_warns_once`;
    - `test_read_merges_dot_one_and_the_current_file`.
  - `JobsTest`:
    - `test_events_fold_into_one_job_record`;
    - `test_detached_directories_fill_the_gap_and_the_ledger_wins` (fake `job.json`, `runner.json` and `exit.json`
      under `HEAVY_JOB_DETACHED_DIR`);
    - `test_oom_lines_map_service_and_scope_names` (fake journal file with both forms);
    - `test_unreadable_journal_is_unknown`.
- [x] 4.2 Write the new file `global/scripts/lib/heavy_job_history.py`. It holds:
  - `ledger_path()`;
  - `append(event: dict)`;
  - `read(since)`;
  - `fold(events, detached_dir) -> dict[job_id, JobRecord]`;
  - `oom_kills(since, timeout)` (journal or `$HEAVY_JOB_JOURNAL_FILE`);
  - `percentiles(values)`.

  It uses only the standard library.
  - Files: `global/scripts/lib/heavy_job_history.py`, `T/test_heavy_job_history.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_history`.

## 5. Settings and ledger wiring (sequential)

- [x] 5.1 In `global/config/heavy-job.json`, add the keys of design D8 with their defaults.

  In `H`, add a `fairness_settings()` helper that reads them through `heavy_job_policy.settings`, printing each
  warning once. Then make `H` append the ledger events of design D6:
  - `queued` in `acquire`;
  - `admitted` after `claim_slots`;
  - `cancelled` in `stopped_while_waiting`, in the `--max-wait` exit and in the `read_queue` pruning;
  - `ended` at the end of `cmd_run`, and in the `hold` guard when it watches the command.

  The job id goes into the ticket json (`waiter_info`) before `acquire`.

  Tests first, in `T/test_heavy_job_fairness.py`:
  - `LedgerWiringTest`:
    - `test_one_attached_run_writes_queued_admitted_ended`;
    - `test_a_signalled_waiter_writes_cancelled_signal`;
    - `test_a_detached_job_uses_its_detached_id`;
    - `test_an_unwritable_ledger_does_not_change_the_exit_code`.
  - `SettingsWiringTest::test_a_wrong_value_falls_back_with_one_stderr_line`.
  - Files: `H`, `global/config/heavy-job.json`, `T/test_heavy_job_fairness.py`.
  - Check:
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_fairness -k LedgerWiringTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_fairness -k SettingsWiringTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k QueueTest`.

## 6. R1: memory need outside the slot

- [x] 6.1 Tests first, in `T/test_heavy_job_memory.py`:
  - `NeedMemoryTest`:
    - `test_the_job_waits_in_the_queue_holding_no_slot`;
    - `test_nothing_else_running_does_not_waive_the_need`;
    - `test_detached_keeps_need_memory_in_job_json`;
    - `test_a_reserved_head_times_out_with_75_and_no_tombstone`.
  - `InSlotWaitTest`:
    - `test_wait_inside_a_live_job_answers_once_with_75`;
    - `test_wait_inside_a_live_job_exits_0_on_go`.

  The test fakes memory through the `MemoryCase` meminfo override already in that file.
  `WaitTest` and `BriefAndDocsTest::test_the_gate_treats_the_memory_check_as_light` must stay green unchanged.
- [x] 6.2 In `H`:
  - add `--need-memory` to `run` and `hold`, and pass it through `job.json` and the runner's Namespace;
  - add the need rule to the admission sequence in `wait_for_turn` (reason `need-memory`);
  - add the reserved-head bound (`need_memory_max_wait_min`, exit 75, cancel reason `need-timeout`);
  - make `cmd_memory --wait` answer once inside a live job.
- [x] 6.3 In `global/hooks/heavy-job-gate`, deny a wrapped `heavy-job memory … --wait` (design D1.4), failing open.

  Tests in `T/test_heavy_job_gate.py`:
  - `MemoryWaitInSlotTest::test_a_wrapped_memory_wait_is_denied_naming_need_memory`;
  - `::test_need_memory_form_is_allowed`;
  - `::test_a_standalone_memory_wait_is_allowed`.
  - Files: `H`, `global/hooks/heavy-job-gate`, `T/test_heavy_job_memory.py`, `T/test_heavy_job_gate.py`.
  - Check:
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_memory`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_gate -k MemoryWaitInSlotTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k AdmissionTest`.

## 7. R3: pass-by and reservation in the live queue

- [x] 7.1 Tests first, in `T/test_heavy_job_fairness.py`:
  - `PassByTest`:
    - `test_a_long_waiting_job_uses_the_slot_a_weight_two_head_cannot_use`;
    - `test_a_fresh_arrival_does_not_pass`;
    - `test_a_full_pool_head_does_not_enter_over_a_long_waiting_backlog`;
    - `test_order_is_kept_among_jobs_that_can_start`;
    - `test_a_passing_job_still_needs_its_own_admission`;
    - `test_the_live_queue_takes_its_decision_from_the_policy`: copy `H` and its `lib/` into the test's tmp dir, make
      the copy's `passable` always return False, run the first scenario with the copy, and check that W does not
      start. No test-only switch goes into the shipped code.
  - `ReservationTest`:
    - `test_a_reserved_head_is_not_passed`;
    - `test_a_priority_ticket_is_never_passed`;
    - `test_wrong_bounds_fall_back`.

  Use pass and reserve values of 1 to 3 s.
- [x] 7.2 In `H`:
  - `waiters_ahead` returns the tickets ahead;
  - `wait_for_turn` calls `heavy_job_policy.may_probe` with a `can_start` callback built from `probe_slots`
    (non-blocking), `admission_block` and the need rule;
  - a full-pool head calls `defer_full_pool` before `claim_slots`;
  - `status` shows the reason `passable`, or `reserved` with the time.

  The light pool is unchanged.
  - Files: `H`, `T/test_heavy_job_fairness.py`.
  - Check:
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_fairness -k PassByTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_fairness -k ReservationTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k QueueTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k PausedProjectPriorityTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_dev_priority`.

## 8. R3: demotion of a full-pool run

- [x] 8.1 Tests first, in `T/test_heavy_job_fairness.py`:
  - `DemotionTest`:
    - `test_a_full_pool_run_gives_back_all_but_one_slot_while_someone_waits`;
    - `test_nobody_waits_nothing_changes`;
    - `test_a_detached_run_is_demoted_too`;
    - `test_a_hold_is_never_demoted_and_status_says_no_demote`;
    - `test_status_does_not_list_the_demoted_job_on_a_released_slot`;
    - `test_demotion_happens_once_and_is_in_the_ledger`.

  Use `$HEAVY_JOB_DEMOTE_POLL` = 0.2.
- [x] 8.2 In `H`:
  - add the demotion check to `wait_for_exit`, with `flock(LOCK_UN)`, closing the fd, removing the json, rewriting the
    first slot's json, and writing the ledger and the interventions log;
  - filter `fd_holders` by job mark;
  - mark a full-pool `hold` as `no-demote` in `status`.

  `WeightTest::test_hold_weight_two_keeps_both_slots` stays green unchanged.
  - Files: `H`, `T/test_heavy_job_fairness.py`.
  - Check:
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_fairness -k DemotionTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k WeightTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_yield`.

## 9. R2: the short lane

- [x] 9.1 Tests first, in the new file `T/test_heavy_job_short.py`:
  - `ShortLaneTest`:
    - `test_a_short_job_runs_while_both_cpu_slots_are_held`;
    - `test_lane_off_sends_it_to_the_cpu_queue`;
    - `test_hold_short_and_weight_two_short_exit_2`;
    - `test_an_excluded_kind_exits_2`;
    - `test_a_light_command_ignores_short`;
    - `test_short_admission_applies_the_cpu_memory_rule`;
    - `test_cpu_admission_counts_short_holders`;
    - `test_a_reserved_cpu_head_blocked_by_memory_holds_the_lane`;
    - `test_a_nested_run_inside_a_short_job_does_not_queue_again`;
    - `test_one_short_slot_per_repository`;
    - `test_env_has_heavy_job_slot_and_pool_short`.
  - `OverstayTest`:
    - `test_overstay_exits_80_and_leaves_no_process`;
    - `test_overstay_is_in_the_ledger`;
    - `test_a_banned_key_runs_in_the_cpu_queue_with_a_note`;
    - `test_detached_wait_returns_80`.

  Use `short_max_s` = 1.
- [x] 9.2 In `H`:
  - add `pool_spec('short')` and `--short` (also through `job.json` and the runner Namespace);
  - add the eligibility checks (exit 2);
  - make `admission_inputs` count the cpu and short holders together;
  - add the per-repository cap and the reserved-head hold;
  - add the deadline in `wait_for_exit` with `reap_job`, exit 80, the ban files and the ledger `overstay`;
  - extend `nested_job` for a short parent;
  - show the short slots in `status`, after the light ones;
  - document exit 80 in the docstring's exit list and in `wait`.
  - Files: `H`, `T/test_heavy_job_short.py`.
  - Check:
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_short`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k LightPoolTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k NestedRunTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_orphans -k SweepTest`.

## 10. R4: kept turn

- [x] 10.1 Tests first, in `T/test_heavy_job_fairness.py`:
  - `KeepTurnTest`:
    - `test_a_cancelled_job_requested_again_gets_its_original_stamp`;
    - `test_another_label_is_the_same_job`;
    - `test_another_repository_is_another_job`;
    - `test_outside_the_window_is_stamped_now_and_logged_turn_lost`;
    - `test_two_takers_one_wins`;
    - `test_a_cloud_stop_leaves_no_tombstone`;
    - `test_no_wait_leaves_no_tombstone`;
    - `test_a_sigkilled_waiter_leaves_a_tombstone_when_pruned`;
    - `test_max_restores_is_respected`;
    - `test_priority_stays_first`;
    - `test_a_restored_ticket_never_lands_ahead_of_a_reserved_one`;
    - `test_the_key_ignores_options_before_the_command`;
    - `test_a_paused_project_still_waits_behind_active_ones`.
- [x] 10.2 In `H`:
  - add `job_key()`;
  - write tombstones in `stopped_while_waiting` (not for 76), at the `--max-wait` exit and in the `read_queue` pruning
    (only with full info);
  - consume a tombstone in `enqueue` by an atomic rename, stamping it no older than the newest live priority or
    reserved ticket + 1 ns;
  - add `kept_turn` to the ticket json;
  - add the ledger events `kept-turn` and `turn-lost`.
  - Files: `H`, `T/test_heavy_job_fairness.py`.
  - Check:
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_fairness -k KeepTurnTest`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_cloud_tests -k TestLocalGuard`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job -k PausedProjectPriorityTest`.

## 11. R5: `heavy-job report`

- [x] 11.1 Tests first, in the new file `T/test_heavy_job_report.py`. Each test uses a fixture ledger and fake
  detached dirs:
  - `ReportTest`:
    - `test_percentiles_per_group`;
    - `test_slot_share_of_a_monopolist`;
    - `test_slot_hours_split_at_a_demotion`;
    - `test_cancelled_and_lost_queue_time_by_reason`;
    - `test_kept_and_lost_turns_and_overstays_are_counted`;
    - `test_oom_from_the_journal_file`;
    - `test_journal_unreadable_is_unknown`;
    - `test_mode_detached_counts_only_detached_jobs`;
    - `test_before_the_ledger_detached_directories_count`;
    - `test_report_is_read_only` (hash every file before and after);
    - `test_baseline_ratio_and_target_line`;
    - `test_json_output_parses_and_has_the_groups`.
  - `TraceTest`:
    - `test_trace_has_no_path_argv_or_project_name`;
    - `test_simulate_prints_old_and_new_medians_and_its_limits`.
- [x] 11.2 In `H`, add `cmd_report` and its parser. It uses `heavy_job_history` and `heavy_job_policy.simulate`, and
  writes nothing.
  - Files: `H`, `T/test_heavy_job_report.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_report`.

## 12. Docs, module and rule

- [x] 12.1 Update the docstring of `H`:
  - queue: pass-by, reservation, kept turn, demotion and the short lane;
  - `--need-memory`, `--short` and exit 80;
  - `report`.
- [x] 12.2 Update `global/rules/trabajos-pesados.md`, generic and in the rule's language:
  - `--short` for a single test under 5 min;
  - `--need-memory` instead of `heavy-job memory --wait` inside a job;
  - that a queued job cancelled and requested again keeps its turn for 60 min;
  - `heavy-job report`.

  The machine's detailed rule text (`~/.claude/rules-detail/`) is outside the repository and is not edited here.
- [x] 12.3 Add `lib/heavy_job_policy.py` and `lib/heavy_job_history.py` to `files:` in
  `global/modules/heavy-jobs.yaml`.
  - Files: `H`, `global/rules/trabajos-pesados.md`, `global/modules/heavy-jobs.yaml`.
  - Check:
    - `timeout 120 python3 scripts/validate-toolkit.py`;
    - `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_memory -k BriefAndDocsTest`.

## 13. Behaviour registry

- [x] 13.1 Write the new file `scripts/toolkit/behaviors/heavy-jobs.yaml` with the contract, paths and entries of
  design D10. Each new id names the tests written in tasks 2 to 11:
  - `HJ-PRIORITY-BY-ORDER`: task 2;
  - `HJ-NEED-MEMORY-OUTSIDE-SLOT`: `NeedMemoryTest`;
  - `HJ-MEMORY-WAIT-IN-SLOT`: `InSlotWaitTest` and `MemoryWaitInSlotTest`;
  - `HJ-SHORT-LANE`: `ShortLaneTest`;
  - `HJ-SHORT-OVERSTAY`: `OverstayTest`;
  - `HJ-PASS-BY-BOUNDED`: `PassByTest` and `PassableTest`;
  - `HJ-RESERVED-NOT-PASSED`: `ReservationTest`;
  - `HJ-FULL-POOL-DEMOTED`: `DemotionTest`;
  - `HJ-KEEP-TURN`: `KeepTurnTest`;
  - `HJ-LEDGER`: `LedgerTest` and `LedgerWiringTest`;
  - `HJ-REPORT`: `ReportTest` and `TraceTest`;
  - `HJ-SIMULATED-TARGET`: `SimulationTest::test_new_policy_halves_the_non_ml_median_wait` and
    `::test_a_full_pool_job_waits_at_most_reserve_plus_longest_run`.

  `since` is the merge commit and date.
  - Files: `scripts/toolkit/behaviors/heavy-jobs.yaml`.
  - Check: `python3 -m scripts.toolkit.behavior_check check --base origin/main`.

## 14. Verification (P2, after 13)

- [x] 14a Run the whole suite in the cloud (`cloud-tests request`, then `cloud-tests wait <run> --timeout <s>`).
  - It must be green, with `behavior_check` and the suite ratchet green.
  - Check: the cloud result.
  - Result (2026-12-12): full cloud pass `20261212-054913-1662` on tree `3f7c66f93b3a`: exit 0, 5658 tests, 0
    failures, 1114 s.
- [x] 14b Run the real-trace calibration once on the machine. It is light: a read-only report.
  - Run `heavy-job report --mode detached --hours 72 --simulate`, plus `--baseline-wait-min 27.2` to put on record
    today's figure against the audit baseline.
  - Write in design D7 the simulator's old-policy median against the measured one. The simulator's old-policy median
    should be within ±30 % of the measured one (evidence, not a gate).
  - Files: `openspec/changes/heavy-job-queue-fairness/design.md`.
  - Check: the two numbers are in design D7.
  - Result (2026-12-12): the figures are written in design D7, «Fidelity check on the machine (2026-12-12)»: measured
    non-ML median 22.71 min (n=167); simulated old policy with 2 slots 9.7 min (new 0.0 min), and with the live
    1-slot configuration 69.48 min (new 48.27 min). Neither simulated old median falls within ±30 % of the measured
    one; recorded as evidence, not a gate.

## 15. Acceptance on the real workload (after install)

- [x] 15.1 After install and at least 48 h of normal use, run
  `heavy-job report --mode detached --hours 48 --baseline-wait-min 27.2`.
  - Record the non-ML median and the ratio in the project's status notes.
  - A ratio above 50 % is reported as a miss, with the report's top slot shares. The target is not relaxed.
  - Files: none in the repository.
  - Check: the report line.
  - Evidence (2026-12-14 08:17, 48 h window, 17 detached jobs): non-ML median wait 0.0 min (n=15) against the
    27.2 min baseline, ratio 0, target of 0.5 or less met. CPU group p90 26.63 min, 2 jobs cancelled while queued.
    Small sample taken over a weekend.
