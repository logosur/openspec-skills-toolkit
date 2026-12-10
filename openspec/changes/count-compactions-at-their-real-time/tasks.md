# Tasks — count-compactions-at-their-real-time

One implementer, in order; each task has its own check before the next one starts. Tests run with a throwaway
`SUPERVISOR_LOCK_HOME` (or `HOME`) and synthetic transcripts; at most 5 test files per command and no full suite (the
cloud runs it). `CT` means `python3 -m unittest scripts.toolkit.tests.pieces.test_ctxread_compaction_time`.
`RECYCLE3` means `python3 -m unittest scripts.toolkit.tests.pieces.test_session_recycling_config
scripts.toolkit.tests.pieces.test_session_recycling_detector scripts.toolkit.tests.pieces.test_session_recycling_review`.

## 0. Ground truth

- [x] 0.1 Survey what the app writes around a compaction (design F13). Check: `evidence/compaction_survey.py` prints
      aggregates only and its output is the one in `evidence/compaction-survey.md`.
- [ ] 0.2 Re-run the survey on the day of the apply. Check: still no summary without a boundary before it, no
      summary newer than its boundary, no record before a boundary newer than it, no assistant record between a
      boundary and its summary. If any count is not 0, stop and
      revise D1 before task 2.1.

## 1. Tests first (every requirement of `specs/compaction-time/spec.md`)

- [ ] 1.1 `CT` with the scenarios of «A compaction is counted at the moment it happened» and «The reader also returns
      each summary's own stamp», driving `ctxread.read_info` on synthetic transcripts. Check: on the current code the
      scenarios whose expected time differs from the summary's stamp fail (summary before its boundary, two reads, two
      chunks, no boundary with an assistant before, two compactions, summary without a stamp, both lists), and the
      ones that expect the summary's stamp pass (window after the boundary, what does not count, summary later than
      its boundary).
- [ ] 1.2 `CT` with the scenarios of «The episode keys of T4 and T5 stay the summary's stamp» and «A compaction after
      the baseline counts», through `recycle.evaluate` with recycling on (the fixtures of
      `test_session_recycling_detector.Base`). Check: on the current code «Same transcript after a declined recycle»
      and «T5 after the baseline» fail; «A served compaction is not announced again», «The key of a new episode»,
      «A compaction before the baseline stays out» and «Never recycled» pass.
- [ ] 1.3 `CT` with the scenarios of «A cache written before this change is not used». Check: «Old cache» fails on
      the current code; «Old cache of a big transcript» fails on it too (the old cache is used and keeps three
      compactions).
- [ ] 1.4 `CT` with «Off» and «Cost». Check: both pass on the current code (they guard what must not change).

## 2. The reader (requirements: counted at the moment; both lists; cache format)

- [ ] 2.1 `ctxread._take`: the prefilter also lets `"compact_boundary"` through; a main-chain record of type `system`,
      subtype `compact_boundary`, with a readable stamp, and every main-chain assistant record with usable `usage`,
      raise `seen_ts`; a summary appends `max(own stamp, seen_ts)` to `compactions` and its own stamp to
      `compaction_stamps` (design D1, D2, D3). Check: `CT` tests of 1.1 pass; `python3 -m unittest
      scripts.toolkit.tests.pieces.test_session_recycling_config` passes unchanged.
- [ ] 2.2 `_fresh` holds `seen_ts` and `compaction_stamps`; the cached document carries `"v": 2` and `_cache_load`
      refuses any other; `read_info` returns `compaction_stamps` (design D3, D5). Check: `CT` tests of 1.3 pass, and a
      test that hand-edits the version of a written cache to 1 sees a cold read.

## 3. The detector (requirements: keys; after the baseline)

- [ ] 3.1 `recycle.fired_triggers` builds the T4 and T5 key from `max(info['compaction_stamps'])` (design D4).
      Check: `CT` tests of 1.2 pass; a mutation that builds the key from `compactions` again fails «A served
      compaction is not announced again».
- [ ] 3.2 Callers still pass. Check: `RECYCLE3` passes unchanged, and so do
      `scripts.toolkit.tests.pieces.test_session_recycling_signals` and
      `scripts.toolkit.tests.pieces.test_session_recycling_hook` (the «option off» tests).

## 4. Docs and catalog checks

- [ ] 4.1 Session-recycling's design D15.22 gets one sentence: a compaction is counted at its boundary's stamp
      (this change), and the T4/T5 key is still the summary's stamp. Check: the sentence names this change.
- [ ] 4.2 An entry in `global/skills/supervisa-sesiones/reference/cambios.md` only if a running supervisor must do
      something once (expected: nothing, so no entry). Check: the decision is written in this task.
- [ ] 4.3 `python3 -m unittest scripts/test_validate_toolkit.py`, `python3 scripts/validate-toolkit.py`,
      `python3 scripts/privacy-check.py --staged --require-private`,
      `openspec validate count-compactions-at-their-real-time --strict`. Check: all exit 0.

## 5. Integration (the supervisor's)

- [ ] 5.1 The `full` cloud suite on the pushed branch. Check: a green `cloud-tests result <run>` for the branch head.
- [ ] 5.2 Integration into develop and main. Check: the merge commits name the branch head of 5.1.
