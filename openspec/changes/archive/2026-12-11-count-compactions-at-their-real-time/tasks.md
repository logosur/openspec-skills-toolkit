# Tasks — count-compactions-at-their-real-time

One implementer, in order; each task has its own check before the next one starts. Tests run with a throwaway
`SUPERVISOR_LOCK_HOME` (or `HOME`) and synthetic transcripts; at most 5 test files per command and no full suite (the
cloud runs it). `CT` means `python3 -m unittest scripts.toolkit.tests.pieces.test_ctxread_compaction_time`.
`RECYCLE3` means `python3 -m unittest scripts.toolkit.tests.pieces.test_session_recycling_config
scripts.toolkit.tests.pieces.test_session_recycling_detector scripts.toolkit.tests.pieces.test_session_recycling_review`.

## 0. Ground truth

- [x] 0.1 Survey what the app writes around a compaction (design F13). Check: `evidence/compaction_survey.py` prints
      aggregates only and its output is the one in `evidence/compaction-survey.md`.
- [x] 0.2 Re-run the survey on the day of the apply. Check: still no summary without a boundary before it, no
      summary newer than its boundary, no record before a boundary newer than it, no assistant record between a
      boundary and its summary. If any count is not 0, stop and
      revise D1 before task 2.1.
      Evidence: `evidence/before-after.txt` (all four counts 0; the aggregates are the ones of the first survey).

## 1. Tests first (every requirement of `specs/compaction-time/spec.md`)

- [x] 1.1 `CT` with the scenarios of «A compaction is counted at the moment it happened» and «The reader also returns
      each summary's own stamp», driving `ctxread.read_info` on synthetic transcripts. Check: on the current code the
      scenarios whose expected time differs from the summary's stamp fail (summary before its boundary, two reads, two
      chunks, no boundary with an assistant before, two compactions, summary without a stamp, both lists), and the
      ones that expect the summary's stamp pass (window after the boundary, what does not count, summary later than
      its boundary).
      Evidence: `evidence/before-after.txt`: on the unfixed code 9 of the 12 tests of the two requirements fail (2 with
      `KeyError: 'compaction_stamps'`) and the 3 that expect the summary's stamp pass.
- [x] 1.2 `CT` with the scenarios of «The episode keys of T4 and T5 stay the summary's stamp» and «A compaction after
      the baseline counts», through `recycle.evaluate` with recycling on (the fixtures of
      `test_session_recycling_detector.Base`). Check: on the current code «Same transcript after a declined recycle»
      and «T5 after the baseline» fail; «A served compaction is not announced again», «The key of a new episode»,
      «A compaction before the baseline stays out» and «Never recycled» pass.
      Evidence: `evidence/before-after.txt`: `test_the_same_transcript_after_a_declined_recycle_counts_both_compactions`
      fails (`'T4' not found in []`), `test_t5_after_the_baseline` fails (`['T5']` expected, `[]` got) and the other 4 pass.
- [x] 1.3 `CT` with the scenarios of «A cache written before this change is not used». Check: «Old cache» fails on
      the current code; «Old cache of a big transcript» fails on it too (the old cache is used and keeps three
      compactions).
      Evidence: `evidence/before-after.txt`: `test_old_cache` fails (`[1796461800.0] != [1796464800.0]`),
      `test_old_cache_of_a_big_transcript` fails (three compactions and `partial` false instead of one and true); the extra
      `test_a_cache_of_another_version_is_read_cold` (a written cache edited to version 1) fails too (0 bytes read, not 445).
- [x] 1.4 `CT` with «Off» and «Cost». Check: both pass on the current code (they guard what must not change).
      Evidence: `OffTest` and the bounds half of `CostTest` pass on the unfixed code. The «Cost» scenario also says the
      compaction is counted at the boundary's stamp, which cannot hold on the unfixed code: that assertion is its own
      test, `test_that_compaction_is_counted_at_the_boundary_stamp`, which fails there (`[1796461800.0] != [1796464800.0]`)
      and is part of 2.1's check, not 1.4's.

## 2. The reader (requirements: counted at the moment; both lists; cache format)

- [x] 2.1 `ctxread._take`: the prefilter also lets `"compact_boundary"` through; a main-chain record of type `system`,
      subtype `compact_boundary`, with a readable stamp, and every main-chain assistant record with usable `usage`,
      raise `seen_ts`; a summary appends `max(own stamp, seen_ts)` to `compactions` and its own stamp to
      `compaction_stamps` (design D1, D2, D3). Check: `CT` tests of 1.1 pass; `python3 -m unittest
      scripts.toolkit.tests.pieces.test_session_recycling_config` passes unchanged.
      Evidence: `CT` 22 of 24 pass; the 2 left are the episode-key tests of 3.1, which need the detector change. Of
      `test_session_recycling_config.ReaderTest` 5 tests ran (`test_one_compaction_gives_the_post_compaction_context`,
      `test_three_compactions_are_counted_and_the_latest_sets_the_post_context`,
      `test_compactions_since_a_moment_ignore_the_older_ones`,
      `test_a_growing_file_is_read_incrementally_and_a_half_line_waits`,
      `test_a_rewritten_shorter_file_is_scanned_again`): OK. The whole file was not run locally (the rule of this apply: at
      most 5 tests per command, no class over 5); the cloud suite covers it.
- [x] 2.2 `_fresh` holds `seen_ts` and `compaction_stamps`; the cached document carries `"v": 2` and `_cache_load`
      refuses any other; `read_info` returns `compaction_stamps` (design D3, D5). Check: `CT` tests of 1.3 pass, and a
      test that hand-edits the version of a written cache to 1 sees a cold read.
      Evidence: `OldCacheTest` 3 tests OK (`test_old_cache`, `test_old_cache_of_a_big_transcript`,
      `test_a_cache_of_another_version_is_read_cold`).

## 3. The detector (requirements: keys; after the baseline)

- [x] 3.1 `recycle.fired_triggers` builds the T4 and T5 key from `max(info['compaction_stamps'])` (design D4).
      Check: `CT` tests of 1.2 pass; a mutation that builds the key from `compactions` again fails «A served
      compaction is not announced again».
      Evidence: `CT` 24 of 24 OK. Mutation (the key built from `info['compactions']` again): `EpisodeKeyTest` fails 2 of 2,
      `test_a_served_compaction_is_not_announced_again` (`'T4' unexpectedly found in ['T4']`) and
      `test_the_key_of_a_new_episode_is_the_summary_stamp` (`compact:1796461800` instead of `compact:1796464800`);
      reverted, they pass again.
- [x] 3.2 Callers still pass. Check: `RECYCLE3` passes unchanged, and so do
      `scripts.toolkit.tests.pieces.test_session_recycling_signals` and
      `scripts.toolkit.tests.pieces.test_session_recycling_hook` (the «option off» tests).
      Evidence: the whole `RECYCLE3` files and the whole signals and hook files were not run locally (at most 5 tests per
      command, no class over 5; the cloud suite runs them). Two commands of 5 tests each, all OK. `RECYCLE3`
      representatives, the only existing tests that read a compaction through the detector or the bounded reader:
      `test_session_recycling_detector.TriggerTest.test_compactions_and_a_big_post_compaction_context_fire_t4_and_t5`,
      `...TriggerTest.test_one_compaction_is_not_t4`,
      `test_session_recycling_review.BoundedReadTest.test_a_cold_read_of_a_300_mb_transcript_takes_the_tail_only`,
      `...BoundedReadTest.test_the_next_process_reads_only_what_was_appended`,
      `...BoundedReadTest.test_a_scan_over_its_budget_is_no_data_with_its_reason`. Option off:
      `test_session_recycling_signals.BeatTest.test_with_the_option_off_beat_is_unchanged`,
      `...WaitTest.test_with_the_option_off_wait_does_not_signal`, `...StopGateTest.test_the_option_off_never_blocks`,
      `test_session_recycling_hook.ExemptStopTest.test_without_a_marker_or_with_the_option_off_nothing_is_exempt`,
      `...SkillProofTest.test_with_the_option_off_the_proof_is_not_asked`.

## 4. Docs and catalog checks

- [x] 4.1 Session-recycling's design D15.22 gets one sentence: a compaction is counted at its boundary's stamp
      (this change), and the T4/T5 key is still the summary's stamp. Check: the sentence names this change.
      Evidence: `openspec/changes/session-recycling/design.md`, item 22 of D15, after the sentence on unknown compactions.
- [x] 4.2 An entry in `global/skills/supervisa-sesiones/reference/cambios.md` only if a running supervisor must do
      something once. Check: the decision is written in this task and, if there is an entry, `supervisor-lock
      skill-lint` accepts it.
      Decision: an entry, 2026-12-11, for a supervisor whose recycling was **on when this change is installed**
      (INFERENCE from reading the old and the new reader; no old watcher was run). `settings.RECYCLE` is read once, at
      import (`settings.py:404`), so a `wait` watcher armed with recycling off stays off for its whole life and the
      change touches nothing in it. A watcher armed with recycling on keeps the old reader in memory: it loads the
      version 2 cache because the old `_cache_load` has no version check, takes the boundary times as compaction times
      and builds `compact:<boundary stamp>`, which differs from a `served` key, so an episode already served can be
      announced again, and the Stop hook gets fresh blocks. Stopping that watcher and arming a new one is the remedy,
      and it is the supervisor's, once, at the reload: nobody has to rearm anything when recycling is turned on later,
      because the watcher armed after the install already runs the new reader.

- [x] 4.3 Review fix: every `CT` test that reads in this process does it with a throwaway `SUPERVISOR_LOCK_HOME`.
      Check: each class run with `HOME` set to an empty folder creates no `.claude/` under it.
      Evidence: `DetectorBase.setUp` patches `SUPERVISOR_LOCK_HOME` for its own process (`self.env` covers only the
      subprocesses). Before: `AfterTheBaselineTest.test_a_compaction_before_the_baseline_stays_out` left
      `.claude/supervisor/ctxcache/<hash>.json` under the empty `HOME`; after, every class of the file left nothing.
- [x] 4.4 Review fix: the T5 episode key has its own tests (`EpisodeKeyTest.test_a_served_t5_compaction_is_not_announced_again`
      and `...test_the_t5_key_of_a_new_episode_is_the_summary_stamp`). Check: both fail when only the T5 key is built from
      `compactions`. Evidence: with `max(info["compactions"])` in the T5 line of `recycle.fired_triggers`, both fail
      (`['T5'] != []`; `compact:1796464800` instead of `compact:1796461800`); reverted, they pass.
- [x] 4.5 Review fix: the `compact_boundary` subtype is tested (`BoundarySubtypeTest`). Check: the test fails when the
      subtype filter in `ctxread._take` is replaced by `if True:`. Evidence: it fails
      (`[1796466600.0] != [1796464740.0]`); reverted, it passes.

## 5. Integration (the supervisor's)

- [x] 5.1 The `full` cloud suite on the pushed branch. Check: a green `cloud-tests result <run>` for the branch head.
      Evidence: cloud run `20261211-022545-489a`, sha `c5d4feed8e58`, tree `365027f61d96`: "full-suite: tests=4828 failures=0
      errors=0 steps_failed=0", in 2029 s. The run before it, `20261211-012757-5afa` on `4594caf`, was red (4828 tests,
      1 failure, 1 error): `ReserveChangeLogTest` looked for the reserve-mode entry as the first one of `cambios.md`,
      and this change's entry (4.2) is now the first. Fixed in `c5d4fee`, where the test finds the entry by its title;
      no assertion was touched.
- [x] 5.2 Integration into develop and main. Check: the merge commits name the branch head of 5.1.
      Evidence: PR 188 merged into develop as `7da1966`, whose second parent is `c5d4fee`, the head of 5.1; PR 189 merged
      into main as `a98b2ae`. Both trees are `365027f61d96`, the one the cloud proved. Installed on the machine on
      2026-12-11 at 03:01: `install.sh drift` reports in-sync 441, `skill-lint` reports ok 0, and `cmp` matches on
      `ctxread.py` and `recycle.py`.
