# Design — supervisor-subprojects

Labels: **FACT** means the cited source was opened while writing this change; **INFERENCE** follows from those facts;
**UNKNOWN** is not silently turned into behavior. The numbered decisions D1–D11 are fixed by the supervisor. The
implementation details below make them testable; they do not replace those decisions.

## Context and evidence

| # | Statement | Label | Source |
|---|-----------|-------|--------|
| E1 | `projects.resolve()` gives a repository and all its worktrees one `key` derived from its name and git common directory, and one registry directory. | FACT | `global/scripts/lib/supervisor/projects.py`, `resolve`, `common_dir_of` |
| E2 | A lock lives at `locks/<key>.json`; `cmd_acquire` reads only that key and reports a live owner as `HELD`. | FACT | `global/scripts/lib/supervisor/lock.py`, `Store`, `cmd_acquire`, `report_held` |
| E3 | `collect_sessions` selects by repository/common directory; `open_sessions`, `closable_report` and the watcher consume that repository-wide census. | FACT | `census.py`, `collect_sessions`, `open_sessions`; `closable.py`, `closable_report`; `watch.py`, `wait_events` |
| E4 | `session_role` and `lock_containing` choose one repository lock; `hook_decide` and `ask_gate_decide` rely on that role. | FACT | `lock.py`, `lock_containing`; `session_roles.py`, `session_role`; `hook.py`, `hook_decide`; `ask_gate.py`, `ask_gate_decide` |
| E5 | Title templates are loaded through `settings.CONFIG`; `expected_titles` renders them from only `lock.project`. | FACT | `settings.py`, `DEFAULTS`, `supervisor_title`, `questions_title`, `closer_title`; `titles.py`, `expected_titles` |
| E6 | `title_names_project` is a whole-word search, so a main project name also occurs in `<project> · <label>`; mailbox title recognition is substring-based before scope checks. | FACT | `session_roles.py`, `title_names_project`, `mailbox_title_in_scope`, `is_mailbox_session` |
| E7 | The queue has one repository file, and its existing tests prove checkout/worktree folding. `askdue` and `questions_wake` read that repository-wide queue. | FACT | `scripts/toolkit/tests/pieces/test_ask_queue.py`, `test_worktree_maps_to_main_checkout`; `askdue.py`, `askdue_state`; `questions_wake.py`, `queue_source`, `recent_answers` |
| E8 | Backlog discovery reads root OpenSpec changes, or direct child repositories for a workspace, and stores parks by `project.key`. | FACT | `backlog.py`, `_base_changes`, `backlog_items`, `backlog_path`, `backlog_state`, `cmd_backlog` |
| E9 | Watchdog, revival and unattended supervision already iterate lock files individually. Once keys are scoped, grouping them again by repository would lose supervisors. | FACT | `watchdog.py`, `cmd_watchdog`; `revival.py`, `dead_supervisors`, `cmd_revive`; `unattended.py`, `unattended_supervisors` |
| E10 | Pause state stores one `supervisor`; `to_wake` and `cmd_free` use that single record. | FACT | `global/scripts/project-pause`, `snapshot`, `cmd_pause`, `cmd_free`, `to_wake`, `cmd_resume` |
| E11 | Account switching derives owner/closer/mailbox roles from every lock it reads; its resume text distinguishes watcher and questions sessions. | FACT | `global/scripts/account-switch`, `supervisor_locks`, `lock_roles`, `mailbox_ids`, `stopped_sessions`, `pending_sessions` |
| E12 | Fallback end details currently select runs by repository checkout and held sessions without subproject filtering. | FACT | `watch.py`, `fallback_end_details`, `hold_while_fallback`; `global/scripts/lib/fallback_mode/runs.py`, `worktree_of`, `add` |
| E13 | The message gate's `project_root` already resolves the main repository of a worktree and `same_project` permits that same root. | FACT | `global/hooks/cross-project-message-gate`, `project_root`, `same_project`, `main` |
| E14 | Supervision `excluded_projects` is exposed by `settings.py` but has no matcher there; the comparable fallback exclusion matches an exact repository basename or real path. `project_names` additionally knows worktree folder names and `project_dir_matcher` knows repository directories. | FACT | `settings.py`, `EXCLUDED_PROJECTS`; `global/scripts/lib/fallback_mode/runs.py`, `excluded`; `projects.py`, `project_names`, `project_dir_matcher` |
| E15 | The skill core has a measured byte/character ceiling and validates every `reference/*.md` link. | FACT | `global/scripts/lib/supervisor/lint.py`, `skill_lint`; `global/skills/supervisa-sesiones/SKILL.md`, «Núcleo y referencias» |

## Common model

A new `global/scripts/lib/supervisor/subprojects.py` owns declaration validation and membership. A scoped project view
contains the ordinary repository fields plus `base_key`, `subproject` (the id, or `None` for main), its validated
declaration and a scoped `registry_dir`. For main, `key == base_key`; for a declared subproject,
`key == base_key + '--' + id`. The original `projects.resolve()` remains the unscoped repository resolver.
`projects.resolve_supervision(directory, subproject=None, session=None)` produces the scoped view.

The distinction between an unscoped view and scoped main is the presence of the `subproject` key, not its null value.
That lets `sessions --all-subprojects` use repository membership without filtering while an ordinary configured main
census keeps only main sessions.

Explicit assignments live in supervision state keyed by `base_key`, accept either a local or CLI session id, and are
read through one resolver. Assignments never make a session from another repository eligible. The on-disk lock record
stores `subproject: null` for main and the id otherwise. Output compatibility is handled separately: on a repository
with no valid declarations, existing commands do not suddenly print new `subproject`/`base_key` fields; the internal
null field and the new explicit `--all-subprojects` view do not change legacy output.

## D1. Config: declared subprojects plus an implicit main

**Decision.** Add `subprojects` to the `supervision` config piece and `settings.DEFAULTS`, shipped as `{}`. It maps a
project selector to an object keyed by subproject id:

```json
{
  "subprojects": {
    "demo-repo": {
      "app-web": {
        "paths": ["app", "web"],
        "branch_prefixes": ["app-web/"],
        "changes": ["app-web-*"],
        "label": "App and web"
      },
      "marketing": {
        "paths": ["marketing"],
        "branch_prefixes": ["marketing/"],
        "changes": ["marketing-*"]
      }
    }
  }
}
```

A selector is exact: a repository/worktree name known by `project_names`, or a repository path recognised by
`project_dir_matcher`; this also agrees with the exact basename/real-path behavior in fallback's `excluded`. A selector
for a repository not being resolved is inert. No selector globbing is introduced.

Each id matches kebab-case and `main` is reserved for the implicit scope. `paths` is a non-empty list of relative,
normalized directories inside the repository. Existing symlinks may not resolve outside it; lexical `..` escape is
invalid too. Paths claimed by two different subprojects may not be equal or nested. `branch_prefixes`, `changes` and
`label` have the types described in D1 of the brief; a missing label is the id. An invalid id, absolute/escaping path,
overlap, or malformed optional field invalidates that project's whole entry. Resolution emits exactly one warning line
for that entry and grants only main.

Everything unclaimed is main. N valid declarations permit at most N+1 locks, with no separate maximum. Empty, missing,
corrupt or invalid configuration never grants extra locks.

**Why.** Directory ownership is explicit and machine-local; main preserves the current product without forcing a
synthetic id. Fail-safe validation is preferable to accidentally letting overlapping supervisors claim the same work.

**Rejected alternative.** A list of supervisor sessions or a configurable maximum would duplicate ownership policy and
could create locks with no work membership. An implicit main also avoids a migration of today's repository.

## D2. One lock per subproject

**Decision.** `acquire` and `reclaim` accept `--subproject <id|main>`. Without the option, scope comes from D3 (including
an existing session assignment), then the directory. Only the live lock of that same scope answers `HELD`; another
subproject's lock does not block acquisition. Main retains today's file and registry paths; a subproject uses
`<key>--<id>` and `<checkout>/.claude/context/supervisor/<id>/`.

`status`, `list`, `beat`, `release`, `project`, `registry-dir`, `open`, `closable`, `hold`, cloud actions, backlog and
watchers resolve the same scoped key. `list` shows every lock and its subproject when configured. A helper id already
registered as `mailbox` or `closer` identifies its lock before a root-directory fallback. An unknown id exits 2 and lists
`main` plus valid ids. Existing lock records without `subproject` read as main.

**Why.** Independent locks are the minimum ownership boundary; per-scope registries prevent one supervisor's state from
overwriting another's. Retaining main paths makes existing installations readable.

**Rejected alternative.** Separate repository clones would isolate locks but contradict one-repository subprojects and
lose shared history. One lock with several owner fields would make heartbeat, release and helper ownership ambiguous.

## D3. One membership function, with explicit assignment first

**Decision.** A pure `resolve_membership(declaration, relative_directory, branch, explicit_assignment)` applies:

1. explicit `assign --session <id> --subproject <id|main>` state;
1b. the scope of the lock that registers the session as its owner or as its questions, closing or reports session (the
   census counterpart of the registered-helper lookup in `resolve_supervision`);
2. session directory relative to its own checkout/worktree inside a declared path;
3. current worktree branch starting with a declared prefix;
4. main.

The I/O wrapper `session_subproject` resolves the checkout, reads assignment and branch, and supplies those values to the
pure function. `assign` records the caller's deliberate choice; no watcher rewrites it when the session later moves.
`beat --mailbox` and `beat --closer` implicitly assign the registered helper to the beaten lock. The owner itself is
not assigned by `acquire`: step 1b covers it, so a supervisor opened at the repository root never reads as main. As a
second line of defence `closable` and the idle-block check also skip every session that owns or ever owned a lock of
another scope (live, stale or in the release history) and every session titled as a supervisor of the repository that
no lock registers: closing a supervisor is the business of itself and the developer, never of a sibling scope. The title
rule skips the caller's own scope, so a superseded supervisor of that scope stays a candidate and `release` can finish.
Limits: the release history is read only in its last 256 KiB (a very old supervisor may become a candidate again) and
records only the owner and the questions session (a closing or reports session of a released lock is not covered). A
session two locks register resolves to the live one.

`collect_sessions`, `open`, `closable`, closer operations, watcher signals, Stop and ask gates and cloud ownership all
use this resolver. `sessions --all-subprojects` lists all repository sessions with a `subproject` column/field; a
normal scoped census contains only its own. Cloud sessions have no local cwd: an explicit assignment wins, otherwise
their advertised branches use the prefix rule, otherwise main.

**Why.** One precedence rule prevents the census and hooks from disagreeing about who owns a session. Explicit
assignment covers a supervisor/helper deliberately opened at repository root and a worktree whose directory or branch
is not distinctive.

**Rejected alternative.** Independent heuristics in each hook would drift. Path-only membership cannot classify a linked
worktree created outside the declared directory; branch-only membership cannot classify existing sessions on shared
branch conventions.

## D4. Scoped titles and exact recognition

**Decision.** Main uses the existing templates unchanged. For a subproject, `settings.supervisor_title`,
`questions_title`, `closer_title` and `worker_title` render `{project}` as `<project> · <label>`; `{task}` keeps its
current meaning. `titles.expected_titles` and lock title repair use the lock's scope and label.

Recognition compares normalized complete titles for the expected project/scope. `title_names_project` gains an optional
scope and no longer treats `<project> · <label>` as the bare project. `mailbox_title_in_scope`,
`is_mailbox_session`, `closing.is_mailbox_row` and `is_closer_row` must distinguish `demo-repo` from
`demo-repo · App and web`; a helper registered in a lock remains recognizable by id even if its title is stale.

**Why.** Titles are how a person tells three supervisors apart, but role detection cannot use a display convention as a
prefix match without assigning one scope's mailbox to another.

**Rejected alternative.** A second parallel set of title templates would make custom templates diverge. Requiring ids in
visible titles would leak internal identifiers into user-facing text and is unnecessary when lock registration exists.

## D5. One questions session and closer per lock; queue entries are scoped

**Decision.** Each lock registers its own mailbox and closer. `ask-queue add` resolves the registering session by D3 and
stores `subproject` (id or null). All list, due, asked and prompt-presentation paths accept/propagate that scope; a
questions session can present only its own entries. Missing or null `subproject` in old entries means main.
`askdue.askdue_state` and `questions_wake.recent_answers` filter before announcing, so another scope's pending or
answered item neither wakes nor blocks this supervisor. Account-switch resume keeps each questions session's own ids.

**Why.** A single final batch containing unrelated areas would recreate repository-wide supervision through the queue.
Null-as-main gives existing entries a safe, lossless reading without rewriting them.

**Rejected alternative.** Separate queue files per subproject would orphan existing repository tooling and complicate
atomic listing. Inferring ownership from question text would be unreliable and could expose another scope's content.

## D6. Backlog partition: containing path, slug glob, then main

**Decision.** A pure `change_owner(declaration, change_directory, slug)` assigns a change to the subproject whose
validated path contains its change directory; if none contains it, the first declaration whose `changes` glob matches
the slug; otherwise main. Path ownership wins over globs. Declared paths are also discovery roots for nested
`<path>/openspec/changes/<slug>` trees, so path ownership is real rather than only a label on the root tree.

`backlog_items` returns enough source-directory information to classify each item; `backlog_state` filters work and
parked entries by the scoped key. `cmd_backlog --park/--unpark` can act only on an item in the caller's scope and stores
parks under that scoped key. Guard and idle Stop blocks consume the same partitioned backlog.

**Why.** Central changes can use slug globs while subprojects with their own OpenSpec tree need no naming convention.
Per-lock parks prevent one area from hiding another area's work.

**Rejected alternative.** Glob-only ownership would force every repository to rename changes. Path-only ownership cannot
classify the existing central `openspec/changes/` tree when product directories live elsewhere.

## D7. Shared branches and deploys serialize per repository

**Decision.** `supervisor-lock integrate --session <id> [--dir <worktree>] [--subproject <id|main>] -- <command>`
resolves the caller's lock, verifies that the session owns it and that the invocation worktree belongs to that same
subproject, then runs the command while holding an `fcntl` lock named by `base_key`. Different subprojects of one
repository wait for that same lock; different repositories do not. The child's exit status is propagated and the lock
is released on every exit. Existing authorization checks still decide whether the command may run at all.

Supervisors of one repository remain the same project for `cross-project-message-gate`; no extra approval dialog is
added between them. Heavy-job slot policy is untouched.

**Why.** Independent census and backlog do not make a shared integration branch or deployment pipeline concurrent-safe.
A repository-scoped mutex is the narrow shared resource.

**Rejected alternative.** A separate integration lock per subproject would permit exactly the shared-branch races this
change must avoid. One global machine lock would unnecessarily serialize unrelated repositories.

## D8. Machine pieces follow locks; project pause follows the repository

**Decision.** Watchers, watchdog alerts, revival plans/retries, unattended tracking, session nudges, account-switch
resume and fallback hand-off treat every scoped lock as one supervisor. Existing per-lock loops retain distinct scoped
keys and messages include the scoped title. Revival can wake main, `app-web` and `marketing` independently.

`fallback_end_details` classifies run worktrees and held sessions by D3, so each lock receives its own outcomes. A
fallback episode still applies machine-wide; only its supervision hand-off and reporting partition.

`project-pause` intentionally remains repository-wide. `snapshot` records every lock of the repository, pause checks
suppress all of them, `cmd_free` recognizes every supervisor/mailbox, and `to_wake`/`cmd_resume` include every
supervisor that was working. Old pause markers with one `supervisor` remain readable as main-only history.

**Why.** The lock is the live supervisor identity, whereas a pause is an explicit repository-level resource saving and
work stop. Splitting pause would leave sibling supervisors consuming the resources the pause was meant to release.

**Rejected alternative.** Deriving one machine supervisor from repository name would skip the new locks. Pausing each
subproject independently would contradict the existing meaning of project pause.

## D9. Skills resolve scope at lock acquisition

**Decision.** `supervisa-sesiones` F0a and the main-agent workflow of `multiagente` resolve scope from the current
session/directory or an explicit `--subproject` before acquiring or reporting a lock. They use `assign` for every session
they open whose inferred scope is not already correct; helper registration supplies the implicit assignment.

The detail lives in `global/skills/supervisa-sesiones/reference/subproyectos.md`; one entry in `reference/cambios.md`
tells a running supervisor to read it, resolve its scope and rearm its scoped watcher. The core gets only a pointer row
and stays within `skill-lint` limits. The new reference is installed by the supervision manifest. Both catalog copies
of `multiagente` receive identical content.

**Why.** The core must survive compaction; detailed examples and recovery belong in a reference. Early resolution stops
a root-directory subproject supervisor from accidentally taking main.

**Rejected alternative.** Putting the full configuration and failure matrix in `SKILL.md` would exceed its intentional
budget. A separate skill per subproject would duplicate the entire supervision workflow.

## D10. Out of scope

**Decision.** No nested declarations, cross-repository subprojects, automatic movement of running sessions, or changes
to heavy-job slots. Existing permission and deployment rules remain authoritative. A configuration or resolver failure
fails back to main rather than granting another supervisor.

**Why.** These boundaries keep the first implementation reviewable and preserve existing machine resource policy.

**Rejected alternative.** Supporting arbitrary nesting or automatic migration now would make path precedence and active
session ownership unstable without being needed for the requested app/web plus marketing split.

## Risks and mitigations

- **Two resolvers drift.** Mitigate with one pure membership function and shared public exports used by census, hooks,
  queue and lifecycle; test identical fixtures through each consumer.
- **Main accidentally claims every root session.** Explicit assignment is highest priority; helper registration is
  implicit, and the live check includes a root-opened subproject supervisor.
- **Legacy output changes.** Keep `projects.resolve()` unchanged and test current output shapes with an empty map. Add
  compatibility filtering where internal lock fields would otherwise leak into existing JSON.
- **Invalid paths create overlap.** Validate normalized lexical and real paths as one project entry, warn once and allow
  only main. Test absolute, `..`, symlink escape and nested cross-subproject paths.
- **A stale lock blocks a sibling forever.** Staleness remains per lock with today's TTL; sibling locks neither refresh
  nor release one another.
- **Titles cross-recognize helpers.** Exact scoped title comparisons plus lock-registered ids, tested in both directions.
- **Shared integration races.** One `base_key` mutex, subprocess exit propagation and a two-process overlap test.
- **Nested OpenSpec trees disappear.** Add declared paths as discovery roots and test path-over-glob precedence.
- **Pause or account switch wakes only main.** Store/list all lock roles and assert three distinct supervisor targets.
- **Performance.** Resolve common directories and branches through the existing census cache; assignment lookup is local
  state. No network or heavy-job behavior is added.

## Migration and compatibility

There is no migration and no real configuration is committed. The shipped map is empty. Existing lock files without a
subproject are main; existing queue entries without the field are main; old pause markers remain readable. Existing main
lock filenames, registry paths, titles, command output and `HELD` behavior are regression fixtures. Declarations take
effect only in the machine override after the updated module is installed.

Removing declarations later does not move or release their locks automatically: an operator first closes/releases those
supervisors, then removes the override. This is an operational instruction, not an automatic session migration.

## D11. Decisions on the former open questions

**Decision.** When several selectors match one repository, ignore every matching declaration for that repository, emit
one warning line, and grant only main; never merge declarations or choose one by configuration order. `integrate`
guarantees serialization by repository, caller ownership of its lock, and invocation from that subproject's worktree.
It does not parse the command and has no `--branch`. Work mode, including `publish-first`, stays repository-wide under
`base_key`, because D7 makes integration and deployment shared resources. A cloud session with neither an explicit
assignment nor a matching advertised branch belongs to main; ownership is never inferred from its title.

**Why.** These choices make ambiguous configuration fail safely, keep integration's guarantee limited to facts the
command can verify, avoid splitting repository-wide integration policy, and leave unclassified cloud work with the
legacy supervisor.
