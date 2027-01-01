# Proposal — supervision-hierarchy

## Why

The purpose of supervising is that what was specified gets resolved **unattended**. Two faults break it: nobody answers for
the whole project, and sessions stop to ask what they could decide.

A project can have several supervisor sessions and none of them is responsible for the others. The main one is written and
programmed to ignore the rest, every supervisor stays for ever by design, and nothing on disk says what a session was
opened for, who answers for it or when it ends. Sessions pile up, unsolved, spending memory and tokens.

Causes, each checked in the text and the code (`design.md`, «Facts»):

1. Scopes are isolated siblings. The census, closing, watcher and end-of-turn control of the main supervisor leave out
   the supervisors of other scopes, also when they finished. A scope whose supervisor is gone is watched by nobody.
2. Permanence is the default for every supervisor and helper: guard duty, a lock that is never released, a forced
   watcher, «never archived».
3. Mission, owner, finish and deadline are not data, so no control can look at them.
4. The supervisor works instead of supervising: it integrates, deploys, prepares changes and launches implementers.
5. The role control asks only a work session, only when it writes, and only whether it carries a feature. It forbids that
   session the integration and the deployment of its own feature, so nobody can carry a feature to its end alone.
6. He is interrupted by design. The rules order a question for each decision already taken: 139 of 233 needless questions
   in two weeks. And no control reads why something is asked: the questions session passes always, and a denied dialog
   passes when it is repeated. One interruption in three had nothing that needed him.

## What Changes

- **Unattended first.** The first principle of the skill. A question to the developer needs one of six reasons with its
  proof and what was tried; being present is not one. The control that allows or denies dialogs checks it, in every
  session, and so does a reader who did not write it. If the control fails, no dialog opens.
- **What was decided is told, not asked**, on one page that starts with what is dear to undo. The final batch keeps only
  what he alone can answer.
- **One root per project.** It is the only permanent session. It executes nothing: it audits, directs, judges and closes.
- **A mission supervisor per feature.** The `feature` role becomes that: one change, the whole flow, its own integration
  and deployment in a turn the root grants, then it ends and is archived.
- **Every session has a readable role, an owner, a mission, a finish and a deadline**, root and helpers included.
- **Missions are records on disk**, apart from whoever carries them. A mission can change hands, and it survives the death
  of the process that launched its carrier.
- **Progress is what changed on disk**, never what a session says. A mission without progress goes up a ladder that the
  root cannot skip or ignore: ask, order, reassign, close and archive.
- **What nobody specified is a finding** that the root has to settle.
- **Every mission has a budget** of calls, time and tokens, a limit of subagents, a stop for loops, a check it cannot change
  and an end it has to declare.
- **The text is tried with agents**, over invented projects, before it is installed.
- **The controls enforce it**: whole-project census, two signals, the end of the root's turn, no guard for anybody else,
  no product change, integration or deployment by the root.
- **The skill is rewritten** around that hierarchy and gets shorter, with a size limit per delivery that a lint checks.

## Impact

- New capabilities `supervision-hierarchy` and `interruption-control`.
- Modifies `supervised-session-roles` (SR1, SR13, SR24), `subproject-membership`, `subproject-work` (one requirement each)
  and `unattended-questions` (two). They belong to changes not archived yet: those are archived first.
- Code: `global/scripts/lib/supervisor/` (new modules in `design.md`, D2), `supervised-skills-gate`, the configuration of
  `supervision`, the supervision skill, and the texts of `run-spec` and `multiagente` that say who deploys.
- A machine whose private overlay replaces files of the skill keeps its old text until that overlay is cut down
  (`design.md`, «Migration»). Merging alone reaches nobody there.

## Out of scope

- Other projects: the root never looks at them.
- Finding hung sessions, processes, containers and cloud runs of the machine: that is `supervision-inventory`.
- Any new permission. Integrating, pushing, deploying and archiving need the written authorization they need today.
- Restructuring modules this change does not need (`design.md`, D12).

## Deliveries

1. Two parts, each usable alone: (A) the control of interruptions and its texts; (B) the hierarchy and its controls, with
   the questions session archived when it has nothing to ask.
2. Findings beyond sessions, and cost as evidence.
3. The rest of the text down to its final size, and the retirement of what the hierarchy replaces.
