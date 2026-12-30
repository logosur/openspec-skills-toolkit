# Proposal — independent-acceptance

## Why

The one who writes a change also writes its specification and its tests, says that it is finished, and nothing disagrees.
A control was closed that way with a green suite and failed in real use. Checked in the repository and on one machine:

1. Specification, tests and code of that control arrived in one commit. Nothing shows that a test ever failed without the
   code.
2. In a sample of 14 faults injected in it, its own tests noticed 6.
3. Its check «seen in a real child session» was left pending when the change was closed. Nothing raised it for days.
4. Of 1215 recorded reviews of background work, 1170 were approved by the session that had launched it. A written verdict
   was taken as proof.
5. A rule for the texts of the agents was closed with one test: that the installer lists the file.
6. No text of the flow asks whether the tests would notice a fault, and none makes somebody else accept the work before it
   is integrated (`design.md`, «Facts»).

## What Changes

- **A role, the acceptor.** A fresh subagent that receives the literal order and the finished commit, and nothing else. It
  writes its cases before it can see the author's tests, uses the result for real, and answers item by item. It can reject.
- **A chain with an owner at every level**, on top of the roles that exist, that also covers the supervisor's own commits.
- **A gate that reads facts.** `acceptance check` decides from git, from the transcripts and from the reports of the
  project's own tools. What a record says of itself never counts. It is asked where work closes: `supervisor-lock
  integrate`, whatever else moves an integration branch, the archive of a change, and the release of a supervision.
- **Test strength on what changed**, with three figures: ordered scenarios exercised, changed lines and branches run, and
  injected faults noticed.
- **A pending real-use check has a deadline**, is raised, and keeps its order open.
- **A narrow exemption** for trivial changes, recorded, counted and capped.
- **Stack-agnostic.** A project declares its commands and gets back what its tools report in two common formats. This
  repository declares its own with coverage.py and cosmic-ray.

## Impact

- Affected specs: `independent-acceptance` (new).
- Affected code: `global/scripts/acceptance`, `global/scripts/lib/acceptance/`, `global/config/acceptance.json`,
  `global/contracts/acceptance.yaml`, `global/modules/supervision.yaml`, `global/hooks/supervised-skills-gate` (a third
  control, no new registration), `supervisor/integration.py`, `supervisor/lock.py` (release), `project_override.py`,
  `scripts/strength/` and `.claude/cloud-tests.json`; the flow texts in both trees and one reference of the supervision
  skill.
- After installation, a branch already in progress needs an acceptance before it is integrated. What was integrated before
  does not.
- Beside it, two changes it leans on: `steps-whoever-launches` and `feature-or-fix-by-vote`. A small fix needs no steps and
  needs its acceptance.

## Out of scope

- Proving that a change has no faults. No text of this change says so; it says what was proven and what was not.
- Judging the quality of an acceptor's judgement beyond the facts it leaves.
