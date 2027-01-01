# Proposal — supervision-hierarchy

First of three deliveries. The other two are `supervision-hierarchy-carriers` and `supervision-hierarchy-limits`.

## Why

The purpose of supervising is that what was specified gets resolved **unattended**. Two faults break it: nobody answers for
the whole project, and sessions stop to ask what they could decide.

Causes, each checked in the text and the code (`design.md`, «Facts»):

1. Scopes are isolated siblings. The census, closing, watcher and end-of-turn control of the main supervisor leave out
   the supervisors of other scopes, also when they finished. A scope whose supervisor is gone is watched by nobody.
2. Permanence is the default for every supervisor and helper: guard duty, a lock that is never released, a forced
   watcher, «never archived».
3. Mission, owner, finish and deadline are not data, so no control can look at them.
4. The supervisor works instead of supervising: 212 pieces of work in a week over nine of them. And the session that carries
   a feature is forbidden to integrate and deploy it, so nobody can finish one alone.
5. Six turns in ten did nothing that can be seen: outside guard the watcher wakes for the end of any turn.
6. The developer is interrupted by design. The rules order a question for each decision already taken, and no control reads
   why something is asked. One interruption in three had nothing that needed him.

## What Changes

- **The root answers for everything and executes nothing.** Certain cases are denied (product files, merges, the main
  branch, pull requests, workflows, releases, deployments, installations); the doubtful ones are counted. Switched on first
  in one project.
- **It sees the whole project and closes what ended**: supervisors of scopes, replaced ones, helpers, and the questions
  session when there is nothing to ask. Only the root is permanent.
- **Work has a mission**: goal, source, finish, owner. One line to open. The session of a feature takes it to the end,
  deployment included; when the developer is away, a subagent does.
- **Two steps when nothing advances on disk**: an order with an hour, then another carrier or the end.
- **It wakes only to decide something.**
- **A question needs one of six reasons with its proof**; being present is not one, and a broken control opens no dialog.
  What was decided is told on a page put in front of him, not asked.
- **The text** opens with that purpose, has one file for each role, and goes from 248 784 characters to 205 000 at most.

## Impact

- New capabilities `supervision-hierarchy` and `interruption-control`.
- Modifies requirements of `supervised-session-roles` (3), `subproject-membership` (3), `subproject-work` (1),
  `unattended-questions` (2), `developer-question-batches` (2) and `questions-session-top-level` (1). The first four belong to
  changes that are archived before this one.
- Code: `global/scripts/lib/supervisor/` (new modules in `design.md`, D2), `ask-queue`, three hooks, the supervision skill,
  and the texts of `run-spec` and `multiagente` that say who deploys.
- Cost: some 30 pieces a day go from the roots to carriers, 1.1 to 1.9 million new tokens; the watcher that
  wakes less goes in first to pay for it, by an amount not measured yet.
- A machine with a private overlay or its own rules keeps the old behaviour until both are changed (`design.md`, «Migration»).

## Out of scope

- Other projects: the root never looks at them.
- Hung sessions, processes and containers of the machine: `supervision-inventory`.
- Any new permission. Integrating, pushing, deploying and archiving need the written authorization they need today.
- Budgets, loops, limits of subagents, a second reader of the questions, and whether a carrier died: later deliveries.
