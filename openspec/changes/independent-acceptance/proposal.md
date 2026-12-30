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
- **Two critics** for a feature and for an order that came back. They write their own cases before they see the verdict, then
  try to prove it wrong. When the three do not agree they discuss it once, each with the reasons of the others in sight;
  then the majority decides and who disagreed stays written.
- **An order without a commit is accepted too**, against what was delivered: a text, a state, and the evidence named.
- **A small fix goes direct** and has one short check afterwards. Until then it cannot be told as done.
- **A narrow exemption** for trivial changes, recorded, counted and capped.
- Two neighbours carry the rest: `test-strength` (red first and the three figures) and `order-ledger` (what stays open, late
  checks, orders without a commit). `steps-whoever-launches` and `feature-or-fix-by-vote` say what a piece owes before.

## Impact

- Affected specs: `independent-acceptance` (new).
- Affected code: `global/scripts/acceptance`, `global/scripts/lib/acceptance/`, `global/config/acceptance.json`,
  `global/contracts/acceptance.yaml`, `global/modules/supervision.yaml`, `global/hooks/supervised-skills-gate` (a third
  control, no new registration), `supervisor/integration.py`, `supervisor/lock.py` (release); the flow texts in both trees and one reference of the supervision
  skill.
- After installation, a branch already in progress needs an acceptance before it is integrated. What was integrated before
  does not.

## Out of scope

- Proving that a change has no faults. No text of this change says so; it says what was proven and what was not.
- Judging the quality of an acceptor's judgement beyond the facts it leaves.

## Risks

- Cost: one agent for a small fix, three for a feature, one more round when they disagree. It is by ordered piece, not by task.
- After the discussion two can outvote one that is right. Its reason stays in the record and in every listing.
- The gate stops everything if it is broken. It refuses only on the commands that close work, and says how to go on.

## Source of truth

What he said: his messages, in the transcripts. What was done: git. Who did what: the transcripts of the agents. How strong
the tests are: the reports of the project's tools. Everything else, the text of a record included, is a claim.
