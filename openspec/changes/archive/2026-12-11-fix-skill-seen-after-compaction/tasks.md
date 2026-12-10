# Tasks — fix-skill-seen-after-compaction

One implementer, in order; each task has its own check before the next one starts. Tests run with a throwaway `HOME` and
synthetic transcripts; at most 5 test files per command and no full suite (the cloud runs it). `COMPACTION` means
`python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_transcript_compaction`.

## 1. Reproduce (requirement: a compaction does not hide a skill load)

- [x] 1.1 Replay the incident on a scratch copy of the real transcript, cut just before the second `Skill` call, with the
      floor at the moment the first beat was refused. Check: `skill_load_after` returns None.
      Evidence: `evidence/before-after.txt` (section «real transcript»).
- [x] 1.2 Write the tests first and run them on the unfixed code. Check: `COMPACTION` fails 7 of 14 (every case that needs
      the scan to cross the summary) and the 7 guard cases pass; the self-test fails exactly the 2 new checks that cross the
      summary and passes the 2 new refusal checks.
      Evidence: `evidence/before-after.txt`.

## 2. The shared cut (requirements: both scans; cost bounded)

- [x] 2.1 `human_turns.Horizon` and `STALE_RUN_STOP`; `transcripts.skill_load_after`, `human_turns.last_human_input`,
      `human_turns.last_dialog_answer` and `answered.answered_questions` use it (design D3, D4).
      Check: `COMPACTION` 14 tests OK; the same replay of 1.1 returns the call written at 10:49:07 UTC.
- [x] 2.2 Callers of the touched scans still pass. Check: `test_ask_gate_dialog_presence` plus the classes
      `AnsweredWatchTest`, `AskGateDetachOnceTest` and `AskDueTest` of `test_supervisor_lock` OK (75 tests).
- [x] 2.3 `supervisor-lock self-test` in a throwaway `HOME`. Check: 0 failed, 4 new checks in section 9b.
      Evidence: `evidence/before-after.txt`.

## 3. Docs and catalog checks

- [x] 3.1 Entry 2026-12-10 (3) in `global/skills/supervisa-sesiones/reference/cambios.md` (no manual step).
- [x] 3.2 `python3 -m unittest scripts/test_validate_toolkit.py`, `python3 scripts/validate-toolkit.py`,
      `python3 scripts/privacy-check.py`, `openspec validate fix-skill-seen-after-compaction --strict`.
      Evidence: `evidence/before-after.txt`.

## 4. Review follow-ups (2026-12-10)

- [x] 4.1 The message gate finds a yes written before a compaction (`prior_dialog` uses a copy of `Horizon`, design D7).
      Check: `PriorApprovalAfterCompactionTest` fails 4 of 6 on the hook of 8da12c9 (the 4 that need the scan to cross
      the summary; the 2 guards pass) and passes on the fix. Evidence: `evidence/review-followups.txt`.
- [x] 4.2 The copy cannot drift. Check: `HorizonParityTest` (3 tests) fails when any of the count, the reset, the summary
      exemption, the byte cap or the head edge of the hook's copy is changed. Evidence: `evidence/review-followups.txt`.
- [x] 4.3 The run is capped at 8 MB and the summary test searches the edges of the line. Check: the 2 MB case no longer
      raises, and 20 stale 1 MB records are read at most 10 lines deep. Evidence: `evidence/review-followups.txt`.
- [x] 4.4 The edges of the run have tests that fail when what they protect is broken (`StaleRunTest`, 9 tests): 63 stale
      read past, 64 stop, restart by a recent record, summary not counted and not restarting, summary of 1 MB, 7 MB read
      past, 9 MB stop, no raise on 2 MB records. Evidence: `evidence/review-followups.txt` (mutations).
- [x] 4.5 Unstamped bytes after a stale record count toward the 8 MB cap (design D7), found by the cloud run
      20261210-123834-b791: `BoundedReadTest.test_the_stop_block_with_twelve_sessions_reads_only_its_own_transcript` got
      '' (B2 held by a presence scan over budget, 207 MB read). Check: that class passes (6 tests, whole
      `test_session_recycling_review` 47 OK); `StaleRunTest` has 2 new tests, the first fails on both scans without the
      fix (human and skill) and passes with it.

## 5. Not done here

- [x] ~~5.1 `ctxread` counts a compaction at its summary's stale stamp (design D6). Own change; it alters when sessions are
      recycled.~~ *(moved to change `count-compactions-at-their-real-time` on 2026-12-11)*
- [x] 5.2 Run in the cloud and integration into the main branch: the supervisor's.
      Evidence: cloud suite `5b45` green, 4507 tests, 0 failures (tree `6a45390`); merged by #178 into develop
      (`721d9a1`) and #179 into main (`70dfc7b`).
