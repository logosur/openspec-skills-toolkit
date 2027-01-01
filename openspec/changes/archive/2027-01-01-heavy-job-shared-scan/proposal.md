# Proposal — heavy-job-shared-scan

## Why

On a saturated 8-core machine with 13 jobs queued, the waiters themselves used about three cores: each one walked
/proc and classified every process on its own. The CPU was not an admission rule, so nothing in the queue reacted to it,
and one Playwright spec counted as light although it starts browsers.

## What Changes

- The waiters share one process scan and the classifier's verdicts through a private file in the state directory. The
  job about to start always looks again.
- New rule `cpu-pressure` for the compile-and-test queue, off by default, with an escape.
- Every `playwright test` that runs something is heavy (`browser`), and a targeted one can use the short lane.

## Impact

`global/scripts/heavy-job`, `heavy_job_classifier.py`, the config piece, the rule and the behaviour contract.
