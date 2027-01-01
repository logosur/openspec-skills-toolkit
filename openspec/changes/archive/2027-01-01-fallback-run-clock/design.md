# Design: a reserve run ends at the hour it ends

## D1. One clock, read again after each attempt

`execute(run_id, cfg, now, clock=None)`. `now` is still the hour of the start. `clock` is a function that gives the
current hour; without one it is `paths.now`, which honours `FALLBACK_MODE_NOW`, so a simulated clock stays simulated.

Inside the loop over the providers, right after an attempt ends (model, import and check) and before anything is decided
with the hour, `now = max(now, clock())`. `max` keeps the hour from going back if the machine's clock is set back during
a run. Nothing else in the function changes its name or its order.

`started_at` is written before the loop and does not move.

## D2. Tests that call `execute` directly

They pass `NOW` by hand and compare exact hours. They get `clock=lambda: NOW`, so they do not depend on the real date.

## Limits

- The hour is read once per attempt, after its check. The few seconds until the result is written are not counted.
