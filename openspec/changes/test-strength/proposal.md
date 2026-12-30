# Proposal — test-strength

## Why

A suite in green was taken as proof that a control worked. In a sample of 14 faults injected in it, its tests noticed 6.
Specification, tests and code arrived in one commit, so nothing shows that a test ever failed. No text of the flow asks for
either thing (`independent-acceptance`, design, F6).

## What Changes

- The failing run is recorded by a tool before the code, with the scenarios of failure and the combined ones in it. A small
  fix that changes behaviour has it too.
- The tests and the specification say the same: a scenario without a test and a test without a scenario are both named.
- Where several conditions meet, their combinations are listed, and each has a test or a reason that the acceptor accepts.
- Three figures on what changed: listed situations exercised (100 %), changed lines and branches run (95 %), injected faults
  noticed (95 %, each survivor explained and answered).
- A project declares one command. Without it, a requirement is missing and it is said; the first figure is due all the same.
- This repository declares its own, with coverage.py and cosmic-ray, scripts run as processes included.

## Impact

- Affected code: `global/scripts/lib/acceptance/strength.py`, `project_override.py` (piece `acceptance`), `scripts/strength/`,
  `.claude/cloud-tests.json`, `.claude/toolkit-override/acceptance.json`, and the texts that ask only for the narrowest check.
- Used by `independent-acceptance`. It accepts nothing by itself.

## Scope

- In: when tests are written, whether they notice faults, and what they leave out.
- Out: the whole suite of a project (each change measures what it changed), and choosing the tool of another project.

## Risks

- The figures cost time. Only the changed lines are measured, and the heavy part runs where the project runs its heavy work.
- All the combinations of many conditions cannot be run. The rule is that each is listed and that none is left out in silence.
