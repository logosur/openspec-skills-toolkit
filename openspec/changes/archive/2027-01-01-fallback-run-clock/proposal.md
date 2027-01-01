# Proposal: a reserve run ends at the hour it ends

## Why

`runner.execute` receives `now` when the run starts and uses that same value until it finishes, hours later if the run is
long. Read in the code (`global/scripts/lib/fallback_mode/runner.py`) and seen in real runs:

- `ended_at` equals the start, so `run result` and any report of durations are false.
- A refusal for credit at the end of a run opens the wait from the start of the run: the provider is tried again early.
- `record_end` reads the stored state with that old hour. Past `state_max_age_s` (600 s) the state, refreshed meanwhile by
  the tick, looks written in the future and is discarded: the end of a run of more than ten minutes is not recorded (no
  latch after a refusal, no latch cleared after an answer).
- Below that, `S.write` stores the old hour as `written_at`, and the next reader may find a fresh state stale, which
  reads as «not in fallback mode».

## What changes

- The runner looks at the clock again each time the model ends, and uses that hour for everything that follows.

## Out of scope

- The wait itself, the count of attempts and the order of the chain do not change.
