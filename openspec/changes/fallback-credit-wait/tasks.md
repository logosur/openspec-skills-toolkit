# Tasks: a credit outage counts once

## 1. Runner

- [x] 1.1 In `runner.py`, where a refused run gets its outcome, leave `attempts` as it was when the stored state has a
      `credit_refused` latch (D1), and count the refusal when it has none, another kind of latch or no fresh state
      (D2, D3).
- [x] 1.2 In `config.py`, make the comment of `runs.max_attempts` say that it counts separate credit outages.

## 2. Tests (`RunLatchTests`, names starting with `test_run_latch_`)

- [x] 2.1 A probe refused inside an outage keeps its `attempts` and the latch starts again.
- [x] 2.2 An outage with more refused probes than `runs.max_attempts` leaves the run `pending` and no run `failed`.
- [x] 2.3 Separate outages add up: refused, the latch cleared by a run that answered, refused again, with
      `runs.max_attempts` 2, ends `failed credit_refused` (this replaces what
      `test_run_latch_too_many_attempts_end_the_run_failed` checked).
- [x] 2.4 A refusal for credit under a `failed_runs` latch counts.
- [x] 2.4b With a chain, the latch looked at is the one of the last provider that refused: an outage of every provider
      longer than the cap leaves the run `pending` (`ProviderChainRunTests`).
- [ ] 2.5 `python3 -B -m unittest -k run_latch scripts/toolkit/tests/pieces/test_fallback_mode.py` passes.

## 3. Verification on a machine

- [ ] 3.1 [prod-verify] With the reserve provider out of quota for longer than `runs.max_attempts` ×
      `runs.credit_retry_min`, the oldest pending run is still `pending credit_refused` with `attempts` 1.
