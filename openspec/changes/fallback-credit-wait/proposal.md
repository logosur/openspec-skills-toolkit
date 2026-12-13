# Change: a credit outage counts once for a waiting reserve run

## Why

A reserve run refused for lack of credit goes back to the queue and the provider is latched. When `credit_retry_min`
has passed, the dispatcher releases the oldest pending run as a probe. Every refused probe adds one to that run's
`attempts`, so with the defaults (5 attempts, 60 minutes) the probe ends `failed credit_refused` five hours into an
outage; the next oldest run takes its place and ends the same way five hours later.

A quota that takes a day or more to come back therefore empties the queue one run at a time, although the module's
rule says that without credit in the reserve provider "the work waits". The only way out today is to raise
`runs.max_attempts` by hand before the outage is that long.

## What changes

- A refusal for credit recorded while the `credit_refused` provider latch is already set no longer increases the run's
  `attempts`. The run still goes back to `pending credit_refused` and the latch still starts again.
- `attempts` grows only with a refusal recorded when no `credit_refused` latch is set. `runs.max_attempts` therefore
  bounds how many separate outages a run sits through, not how long one outage lasts.
- The comment of `runs.max_attempts` in the config defaults says so.

## Impact

- `global/scripts/lib/fallback_mode/runner.py`: the outcome of a refused run.
- `global/scripts/lib/fallback_mode/config.py`: one comment.
- `scripts/toolkit/tests/pieces/test_fallback_mode.py`: `RunLatchTests`.
- No config key is added, renamed or removed, and stored runs need no migration.
- Supersedes two scenarios of `reserve-provider-relay` ("One probe per interval", "Too many attempts"); see the spec.
