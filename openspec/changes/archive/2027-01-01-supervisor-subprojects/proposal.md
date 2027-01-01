# Proposal — supervisor-subprojects

> Documentation only: this change specifies behavior and verification; its author implements no product code.
> Synthetic examples use `demo-repo`, `app-web` and `marketing`. Real subproject declarations belong to the machine's
> private override, never to this public repository.

## Why

A repository can contain the existing product and newer, independently supervised areas such as an app/web subproject
and a marketing subproject. Each area needs an unattended supervisor alive at the same time, with its own sessions,
questions session, closer, backlog and registry.

Today `supervisor-lock` identifies the whole git repository and all its worktrees as one project. A live lock makes a
second `acquire` answer `HELD`, and the census assigns every session in every worktree to that one owner. Consequently a
second supervisor cannot run beside the first, even when the two work on disjoint directory trees and branches.

The requested behavior is configurable per machine: declaring two subprojects permits three concurrent supervisors in
that repository (the two declared areas and the unclaimed main area). Without declarations, every existing lock id,
title, ownership decision and output remains unchanged.

## What Changes

- **Configuration and one membership rule.** The `supervision` config piece gains an empty-by-default `subprojects`
  map. Each selected repository may declare kebab-case subprojects with required repository-relative `paths`, optional
  `branch_prefixes`, OpenSpec `changes` globs and a display `label`. A shared resolver applies explicit session
  assignment, then directory, then branch prefix, then main. Invalid declarations fail safe to the existing
  single-supervisor behavior with one warning.
- **Independent supervision locks.** Main retains the repository key. A declared subproject uses `<key>--<id>`.
  Acquisition, heartbeat, status, release, project inspection, helper registration and registries operate on that lock.
  Two declared subprojects therefore allow three live locks; a second supervisor for the same area still gets `HELD`.
- **Scoped sessions and helpers.** Census, open and closable lists, closing, watcher signals, cloud ownership, Stop and
  question gates use the same membership resolver. Explicit assignment wins over path and branch. An all-subprojects
  census exposes the resolved scope for diagnosis.
- **Titles and questions.** Main titles are unchanged. Subproject titles render `{project}` as `<project> · <label>`.
  Role detection compares exact scope rather than treating a subproject title as a prefix or whole-word match of main.
  Question entries carry a subproject, old entries mean main, and each questions session sees only its own entries.
- **Work partition and shared integration.** OpenSpec changes partition by containing declared path, then slug glob,
  then main. Backlog and parked state are per lock. A new `integrate` wrapper serializes authorized integration or
  deployment commands per repository while keeping lock ownership and branch/worktree scope checks.
- **Machine lifecycle.** Watchdog, revival, unattended work, nudges, account-switch resume and fallback hand-off treat
  each lock as a supervisor. A project pause still pauses and resumes the entire repository, including every lock.
  Supervisors of one repository remain same-project peers for the message gate.
- **Guidance and installation artifacts.** `supervisa-sesiones` gains a bounded pointer plus
  `reference/subproyectos.md` and a reload entry; both catalog copies of `multiagente` explain scope selection. The
  supervision manifest, contracts, README, full example override and shipped config describe the new surface.

## Capabilities

### New Capabilities

- `subproject-configuration`: override schema, project selection, safe validation and deterministic membership.
- `subproject-locks`: lock identity, coexistence, command scope, registry paths and empty-config compatibility.
- `subproject-membership`: explicit assignment, census, open/closable, closing, watcher, cloud and gate isolation.
- `subproject-titles-questions`: scoped titles, exact role recognition and question queue partitioning.
- `subproject-work`: backlog ownership and the per-repository integration lock.
- `subproject-lifecycle`: watchdog, revival, nudges, account switching, repository pause and fallback hand-off.

### Modified Capabilities

None under `openspec/specs/`: the current repository has no living specification for supervision. These ADDED delta
requirements describe modifications to the installed `supervision` and optional integrations without claiming that the
behavior already exists.

## Impact

- **Core supervision:** `global/scripts/supervisor-lock`; `global/scripts/lib/supervisor/projects.py`, `settings.py`,
  `lock.py`, `census.py`, `closable.py`, `closing.py`, `session_roles.py`, `titles.py`, `ask_gate.py`, `hook.py`,
  `backlog.py`, `watch.py`, `watchdog.py`, `revival.py`, `unattended.py`, `cloud.py`, `machine_queue.py`, `askdue.py`,
  `questions_wake.py`, `cli.py`, `selftest.py`; a new focused subproject resolver and integration module.
- **Other installed pieces:** `global/scripts/ask-queue`, `project-pause`, `account-switch`, `session-nudge`;
  `global/hooks/ask-queue-prompt`, `cross-project-message-gate`, `fallback-gate`; fallback run metadata is classified by
  its existing worktree rather than duplicated into a second ownership rule.
- **Tests:** focused unittest classes in `scripts/toolkit/tests/pieces/`, installer contract tests and named cases in
  the package's `selftest.py`, all with a temporary `HOME` and synthetic values. No full suite is required to author
  this proposal.
- **Documentation/config:** `global/config/supervision.json`, `global/modules/supervision.yaml`,
  `global/contracts/supervisor-lock.yaml`, `global/skills/supervisa-sesiones/`, both catalog copies of `multiagente`,
  `README.md` and `examples/override-full/`.
- **Catalog parity:** `multiagente` changes identically under `.claude/` and `.cursor/`; the global-only supervision
  skill does not create a new catalog asymmetry.

## Non-goals

- Nested subprojects or a subproject spanning repositories.
- Automatically moving a running session when its directory, branch or configuration changes; explicit `assign` is the
  deliberate operation.
- Changing heavy-job pools, priorities or slot counts.
- Granting commit, integration, push, deployment, archive, pause or question permissions. Existing authorization and
  hard limits remain outside this change.
- Storing real subproject declarations in the repository, or changing behavior when the override has no declarations.
