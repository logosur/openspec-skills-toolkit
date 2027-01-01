# Tasks: a reserve run ends at the hour it ends

## 1. Runner

- [x] 1.1 `execute` takes `clock` and reads it after each attempt (D1).

## 2. Tests (`RunClockTests`, names starting with `test_run_clock_`)

- [x] 2.1 One test per scenario of R1. Each fails without 1.1.
- [x] 2.2 The tests that call `execute` directly pass a fixed clock (D2).
- [x] 2.3 `python3 -B -m unittest -k run_clock -k run_latch -k chain_run scripts/toolkit/tests/pieces/test_fallback_mode.py`
      passes (33 tests, 2026-12-13; they start processes that the run's own sandbox does not allow, so they
      were run outside it after the review).

## 3. Verification on a machine

- [x] 3.1 [prod-verify] A real run of more than ten minutes: its `ended_at` is later than its `started_at`, and the state
      is fresh right after it. Checked on 2026-12-22 in the run records: 29 runs of 10 to 59 minutes, all with `ended_at`
      later than `started_at`; in the chained ones the next run started within seconds to minutes of the previous end.
