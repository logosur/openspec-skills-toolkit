# Proposal — test-strength

## Why

A suite in green was taken as proof that a control worked. In a sample of 14 faults injected in it, its tests noticed 6.
Specification, tests and code arrived in one commit, so nothing shows that a test ever failed. No text of the flow asks for
either thing (`independent-acceptance`, design, F6).

## What Changes

- The failing run is recorded by a tool before the code, with the scenarios of failure and the combined ones in it.
- Three figures on what changed: listed situations exercised (100 %), changed lines and branches run (95 %), injected faults
  noticed (95 %, each survivor explained and answered).
- A project declares one command. Without it, a requirement is missing and it is said; the first figure is due all the same.
- This repository declares its own, with coverage.py and cosmic-ray, scripts run as processes included.

## Impact

- Affected code: `global/scripts/lib/acceptance/strength.py`, `project_override.py` (piece `acceptance`), `scripts/strength/`,
  `.claude/cloud-tests.json`, `.claude/toolkit-override/acceptance.json`, and the texts that ask only for the narrowest check.
- Used by `independent-acceptance`. It accepts nothing by itself.
