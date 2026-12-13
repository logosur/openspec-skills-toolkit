# Design: a credit outage counts once

## D1 — What "already counted" means

When the runner decides the outcome of a run refused for credit, it reads the stored state before anything writes the
new latch. If `provider_latch` is there with the reason `credit_refused`, whatever its `until`, the refusal belongs to
an outage that some run already counted: `attempts` stays as it was. Otherwise the refusal starts an outage and
`attempts` grows by one, as today.

The read needs no lock shared with the write of the latch. Two runs refused in the same instant at the start of an
outage may both count it; that is bounded by `runs.max_parallel` and harmless.

With a chain of providers the latch that counts is the one of the last provider that refused the run, since the run
only comes back to the queue when no other one is left. A refusal that is passed on to the next provider is never an
attempt, as before.

## D2 — Everything else stays

- The run goes back to `pending` with the reason `credit_refused`, and `record_end` starts the latch again from the
  new refusal. Signals, notices and `run list` do not change.
- A run ends `failed credit_refused` exactly when its `attempts` reaches `runs.max_attempts`, which now takes that
  many separate outages.
- A `failed_runs` latch is not a credit outage: a refusal for credit recorded under it counts.

## D3 — No readable state

With no fresh stored state (missing, stale or unreadable) the runner cannot know that an outage is open. It counts the
refusal, which is today's behaviour, instead of guessing.

## D4 — Rejected

- **No cap at all.** A run that is refused across outage after outage would never surface as failed.
- **A cap in hours.** A second knob for the same question; an outage has no known length, and waiting is the rule.
- **Reading the provider's "resets in …" text to set the latch.** It is free text of a third party and may be wrong
  or change; the probe is one cheap request per interval and notices at once when the quota is back.
