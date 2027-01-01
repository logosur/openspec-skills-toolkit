# Tasks — supervisor-subprojects

All tasks are implementation work for a later APPLY phase; none is completed by this documentation change. Work in the
listed order and start the next task only after its check passes. Unit tests use a temporary `HOME`, synthetic
`demo-repo`, `app-web`, `marketing` and synthetic session ids. New focused selections MUST run at least one test. The
package self-test MUST retain its existing sandbox and named assertions. Do not run a real acquire, pause, assign,
integrate or fallback hand-off outside the isolated tests until section 8.

## 1. Config and subproject resolution (pure functions and their tests)

- [x] 1.1 Add `subprojects: {}` to `global/config/supervision.json` and `settings.DEFAULTS`; create
      `global/scripts/lib/supervisor/subprojects.py` with declaration loading, id/path/optional-field validation and
      one-warning fail-safe behavior. Keep `projects.resolve()` unchanged.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectConfigTest` proves shipped
      defaults equal `{}`, valid declarations load, and every malformed entry leaves only main with one warning.
- [x] 1.2 Implement exact selector matching with `project_names` and `project_dir_matcher`, normalized lexical/real path
      validation, cross-subproject overlap rejection and default labels. Cover the single-selector contract; if several
      selectors match, stop at design open question 1 rather than inventing merge precedence.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectValidationTest` covers
      repository/worktree names, real paths, foreign selectors, absolute paths, `..`, symlink escape, nested paths and
      D11's one-warning refusal when several selectors match.
- [x] 1.3 Implement pure `resolve_membership`, the I/O wrapper `session_subproject`, checkout-relative paths and branch
      lookup through the existing git helpers. Add explicit-assignment precedence, outside-repository rejection and no
      automatic assignment rewrite.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectResolutionTest` covers
      directory, linked-worktree branch, explicit-over-both, main fallback and configuration-change scenarios.
- [x] 1.4 Add shared scope-option validation and legacy-output fixtures for no `subprojects` key. Unknown ids exit 2 and
      list `main` plus valid ids without writing state; existing project/status/list/sessions JSON keys and text fields
      remain exact with empty configuration.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectCompatibilityTest` passes,
      including its unknown-id and pre-change output fixture assertions.

## 2. Lock per subproject (`acquire`, `status`, `list`, `beat`, `release`, `project`, registry directory)

- [x] 2.1 Add `projects.resolve_supervision()` with `base_key`, scoped `key`, null/id `subproject` and scoped registry;
      extend `cli.build_parser` and the entry-point exports without changing the original `resolve()` result.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectLockKeyTest` proves main
      key/path equality, `<base>--app-web`, null main records and legacy records read as main.
- [x] 2.2 Scope `Store` use, `new_owner`, `cmd_acquire` and `cmd_reclaim`; only the same live scope returns HELD, and
      resume/reclaim cannot cross scopes. Keep TTL, exit codes and explicit-title behavior unchanged.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectAcquireTest` acquires three
      locks for two declarations, gets HELD/3 for a second app-web owner, and tests independent staleness and reclaim.
- [x] 2.3 Scope `status`, `list`, `beat`, `beat_owner`, `release`, `project`, `hold` and cloud ownership commands; helper
      registration resolves its registered lock before a root-directory fallback. Preserve per-owner authorization and
      closed-history behavior.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectLockCommandsTest` proves a
      beat changes only its lock, siblings cannot release/reclaim it, list retains all three, and release ignores busy
      sessions of another scope.
- [x] 2.4 Make `registry-dir`, default registry selection, registry size warnings and release history use the scoped lock;
      main keeps today's directory, declared ids use their child directory, custom registries remain explicit.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectRegistryTest` verifies all
      three paths, non-overwriting registry selection and separately keyed release entries.
- [x] 2.5 Add an end-to-end temporary-HOME selftest sequence for three live locks, same-scope HELD, legacy main and
      unknown-id refusal, without touching installed state.
      Check: `python3 global/scripts/supervisor-lock self-test` exits 0 and its output includes the new named
      `subprojects: three locks`, `subprojects: same scope HELD` and `subprojects: legacy main` assertions.

## 3. Census and membership (`assign`, `sessions`, `open`, `closable`, the closer)

- [x] 3.1 Implement atomic per-`base_key` assignments, `assign --session --subproject`, local/CLI id lookup and implicit
      mailbox/closer assignment in `cmd_beat`. Document that a later explicit assign is deliberate, never automatic.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectAssignTest` covers root
      workers, both id forms, invalid targets, repository isolation and implicit helper registration.
- [x] 3.2 Filter `collect_sessions`, `open_sessions`, `open` and normal `sessions` by D3; add
      `sessions --all-subprojects` with one scope column/field and no duplicate local/CLI rows. Keep legacy output exact
      when no valid declarations exist.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectCensusTest` proves app-web
      is absent from marketing, main excludes both, and the aggregate view lists each scope once.
- [x] 3.3 Scope `closable_report`, holds/caches, `cmd_closable`, `cmd_release`, closer helper recognition,
      `closer_attending`, `closer_pending`, `wait-closer` and `closer_stop`.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectClosingTest` proves B's
      closer cannot see/close A's worker, root-running closers find their registered lock, and caches/holds use scoped keys.
- [x] 3.4 Scope watcher session events, ALLIDLE, closable/cut signals, wake journals and heavy-job observations through D3;
      leave heavy-job slots and scheduling untouched.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectWatchTest` proves another
      scope's NEW/busy/idle activity does not leak, ALLIDLE is independent, and queued job events filter by recorded cwd.
- [x] 3.5 Scope cloud listing, snapshots, holds and `cloud_owned_target`: explicit assignment, then advertised branch
      prefix, then main; reject cross-scope send/archive and never infer ownership from a title.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectCloudTest` covers assigned,
      branch-matched and main-fallback cloud sessions plus cross-scope action refusal.

## 4. Gates, titles and questions (`ask_gate`, hooks, `titles`, `session_roles`, `ask-queue`)

- [x] 4.1 Add optional labels to the four settings title functions and use lock scope in `new_owner`,
      `expected_titles`, `fix_lock_title`, hints and remote-title scoping. Main and empty-config titles stay exact.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectTitleTest` covers main,
      `App and web`, id-as-label, worker tasks and lock title repair.
- [x] 4.2 Replace prefix/substring scope leakage with normalized complete scoped-title recognition in
      `title_names_project`, `mailbox_title_in_scope`, `is_mailbox_session` and closing role recognizers; registered ids
      remain authoritative during title repair.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectRoleTest` proves
      `demo-repo` differs from `demo-repo · App and web` and from the marketing label in both mailbox and closer paths.
- [x] 4.3 Thread session identity and D3 membership through `lock_containing`, `session_role`, `ask_gate_decide` and
      `hook_decide`; scope owner Stop reasons, supervised/free decisions and helper handling to the selected lock.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectGateTest` proves B's gates
      do not claim A, an app-web-only lock does not supervise main, and B's owner Stop ignores A's work.
- [x] 4.4 Add `entry_subproject` and `item_subproject` to `global/scripts/ask-queue`; store null/id at registration and
      filter list/due/asked/presentation paths. Missing/null fields remain main, and an unreadable scoped queue never
      falls back to an all-scope listing.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_ask_queue.SubprojectQueueTest` covers registration,
      exact listing, legacy entries, cross-scope asked refusal and queue-read failure.
- [x] 4.5 Propagate scope through `ask-queue-prompt.session_scope`, `askdue.askdue_state/askdue_events` and
      `questions_wake.queue_source/recent_answers/answered_line`; keep ASKDUE/ANSWERED announcements per scoped key.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_ask_queue.SubprojectPromptTest && python3 -m unittest
      scripts.toolkit.tests.pieces.test_supervisor_lock.SubprojectQuestionsWakeTest` proves prompt, due and answered
      isolation in both directions.

## 5. Backlog and the integration lock

- [x] 5.1 Implement pure `change_owner` with containing-path priority, then first matching slug glob, then main. Preserve
      source directories in backlog items and discover declared nested OpenSpec trees.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s5.SubprojectBacklogTest` covers
      path-over-glob, central globs, main fallback and nested change discovery.
- [x] 5.2 Filter `backlog_state`, `cmd_backlog`, parks, guard refusals and idle blocks by scoped key; reject park/unpark
      targets outside the caller's partition without writing sibling state.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s5.SubprojectBacklogCliTest` proves two
      disjoint backlogs, independent parks, guard behavior and cross-scope park refusal.
- [x] 5.3 Add `integration.py`, repository `base_key` mutex paths and `integrate --session ... -- <command>` with owner
      verification, waiting, subprocess exit propagation and finally-release. Register help and contracts.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s5.SubprojectIntegrationTest` runs two
      timed synthetic commands without overlap, keeps unrelated repositories independent and propagates exit 23 before a
      successful sibling run.
      Review fixes: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_fix` proves the mutex outlives
      the command group when the wrapper gets SIGTERM/SIGHUP/SIGINT (exit 128+signal) and that every wrapper failure prints a
      `supervisor-lock integrate:` stderr line a command's own exit code never produces.
- [x] 5.4 Verify invoking-worktree membership and preserve all existing command authorization. Do not claim semantic
      parsing of arbitrary shell targets; if stronger branch-target enforcement is requested, resolve design open
      question 2 before adding an interface.
      Check: `test_supervisor_subprojects_s5.SubprojectIntegrationTest.test_cross_scope_worktree_is_refused_before_exec` and
      `test_supervisor_subprojects_s5.SubprojectIntegrationTest.test_mutex_does_not_grant_authorization` pass via the same focused unittest selection.
- [x] 5.5 Keep `cross-project-message-gate` rooted at the git repository, not scoped lock key or label; add explicit tests
      for sibling-supervisor messages and an unrelated repository.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_cross_project_message_gate.SubprojectMessageGateTest`
      proves same-repository allow and existing cross-repository denial/dialog behavior.

## 6. Machine pieces (watcher, watchdog, revival, nudge, account-switch, pause, fallback gate)

- [x] 6.1 Preserve per-lock iteration in watchdog, revival and unattended tracking; key alerts, retry state, NOMAILBOX and
      revive plans by scoped key and render scoped titles. Never regroup by checkout.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s6.SubprojectRevivalTest` proves three
      dead locks yield three targets, retries do not collide and only the lock without a mailbox warns.
- [x] 6.2 Keep every scoped owner, closer and mailbox in account-switch roles and stopped/pending resume lists; filter each
      questions session's ids and tell each owner/closer which scoped watcher to rearm.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch.SubprojectAccountSwitchTest` covers
      three owners, two closers and separate pending ids for two mailboxes.
      Review fixes: stale locks no longer claim a session id (most recent live heartbeat wins) and a legacy item without
      `subproject` stays main's (`test_a_stale_scoped_lock_…`, `test_a_legacy_item_without_a_scope_…`).
- [x] 6.3 Change `project-pause.snapshot` to record all repository locks while retaining legacy singular-marker reads;
      pause all scopes, preserve every owner/mailbox in free, and include every active supervisor in resume wake planning.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_project_pause.SubprojectPauseTest` covers three-lock
      pause, free role protection, three-target resume and a legacy main-only marker.
- [x] 6.4 Keep fallback episode state machine-wide while keying watcher markers by lock; filter fallback run worktrees and
      held sessions in `fallback_end_details`, and prove independent per-session hand-off notices/budgets in the gate.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s6.SubprojectFallbackTest && python3 -m
      unittest scripts.toolkit.tests.pieces.test_fallback_mode.SubprojectFallbackGateTest` covers three notices,
      partitioned FALLBACK_END details and one shared episode.
- [x] 6.5 Make session-nudge role/cooldown handling retain distinct scoped candidates and recognize only the matched
      scope's mailbox; do not change nudge timings or fallback/pause policy.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_session_nudge.SubprojectNudgeTest` proves two stopped
      owners survive and app-web's mailbox exclusion does not hide a marketing worker.
      Note: no code change was needed; `session-nudge` already keys candidates and cooldowns by CLI session id and
      recognizes a mailbox by its title, so this task is covered by tests only.

## 7. Skills, contracts, README, example override, shipped config

- [x] 7.1 Add `global/skills/supervisa-sesiones/reference/subproyectos.md` with D1–D10 operating detail, one pointer row
      in core `SKILL.md`, and one newest-first reload entry in `reference/cambios.md` (read the reference, resolve scope,
      assign deliberately, rearm the scoped watcher). Keep core within lint limits.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s7.SubprojectSkillLintTest` runs the real
      `skill_lint` against a temporary installed copy and passes with the new reference present and core within limits.
- [x] 7.2 Update the main-agent workflow identically in `.claude/skills/multiagente/SKILL.md` and
      `.cursor/skills/multiagente/SKILL.md`; add the new supervision reference to `global/modules/supervision.yaml` and
      update its one-supervisor wording without adding catalog-only globals.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s7.SubprojectDocumentationTest && python3
      scripts/validate-toolkit.py` verifies identical multiagente copies, manifest membership and catalog invariants.
- [x] 7.3 Extend `global/contracts/supervisor-lock.yaml` with fast temporary-HOME probes for default help/output, unknown
      scope exit 2 and scoped acquire/list behavior; keep all existing probes.
      Check: `python3 -m unittest scripts.toolkit.tests.test_installer.SupervisorSubprojectContractTest` executes those
      probes against an isolated installed copy and checks that no machine state is read or written.
- [x] 7.4 Update README supervision text, `examples/override-full/config/supervision.json` with only the synthetic
      `demo-repo` example, and the already shipped empty default; document private-override ownership, N+1 and D10 limits.
      Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_subprojects_s7.SubprojectExampleTest` loads the
      example, sees exactly app-web/marketing for demo-repo, and verifies shipped defaults remain empty.
- [x] 7.5 Run the bounded repository gates after implementation, with no unverified checkbox marked complete.
      Check: `openspec validate supervisor-subprojects --strict`, `python3 -m unittest
      scripts/test_validate_toolkit.py`, `python3 scripts/validate-toolkit.py`, and staged/message privacy checks all exit
      0; focused tests above name the scenarios they cover.

## 8. Verification on a real machine, each task tagged `[prod-verify]`: three supervisors alive in one repository

- [x] 8.1 **[prod-verify]** Install the candidate supervision pieces from the approved change into the designated test
      environment, create a synthetic `demo-repo` with app/web and marketing trees, and open three real supervisor
      sessions for main, app-web and marketing. Put only synthetic values in evidence; real session ids stay outside the
      repository.
      Check: each session reports a live process and its scoped title; `supervisor-lock list --json` has exactly those
      three locks for the repository, each with a recent heartbeat.
      Result (2026-12-02, second live run): PASS. Three scoped locks HELD side by side, each with its subproject and a
      fresh heartbeat.
- [x] 8.2 **[prod-verify]** Acquire main, app-web and marketing from their respective sessions, including one root-opened
      subproject supervisor resolved by explicit assignment. Attempt a second app-web acquire and an unknown id.
      Check: all three initial acquisitions coexist; the second app-web attempt exits 3 with its scoped HELD key; unknown
      exits 2 and lists main/app-web/marketing; three supervisors remain alive afterward.
      Result: PASS. Second app-web acquire exits 3 HELD with the scoped key; `nope` exits 2 with main, app-web and
      marketing.
- [ ] 8.3 **[prod-verify]** Open one worker per scope using directory, branch-prefix and explicit-assignment resolution;
      make each idle/closable and exercise both questions sessions and both closers.
      Check: each scoped `sessions`, `open`, `closable`, Stop and ask-gate result contains only its own targets;
      `--all-subprojects` shows all; no sibling closer or gate claims another scope's session.
      Result: PARTIAL, left open. PASS: scoped `sessions`, `open` and `closable` list only their own scope;
      `--all-subprojects` lists all; the ask gate denies a worker and lets only its own questions session ask (first
      run). Not verified: the Stop hook's scoped target list (it stops first on "skill not loaded" for test supervisors
      that may not load the skill), and a closer actually closing a closable worker (no worker reached closable).
      Archived with this task open (2027-01-01): the specification describes what is installed and in use. What is not
      verified is taken over by the change `supervision-hierarchy`, tasks 6.2 and 6.3 (archiving and helpers, by scope) and
      8.6 (its acceptance with one session of each kind).
- [x] 8.4 **[prod-verify]** Register synthetic questions and OpenSpec changes for all three scopes, including one legacy
      queue entry with no field, then exercise list/due/answered and backlog/park behavior.
      Check: old entries appear only in main; every new question and change appears only in its assigned scope; a due or
      answered item wakes only its owner; cross-scope park/asked actions refuse without changing state.
      Result: PASS. New questions and changes only in their scope, cross-scope `answer`/`asked`/park refuse with
      exit 2 and no change, `pending` reports `other-subproject`, an answered marketing item reaches only the
      marketing watcher (second run). Third pass (2026-12-02, installed code, synthetic repo re-declared): a queue line
      with no scope field lists only under `--subproject main`; a blocking app-web item aged 25 h lists under
      `list --due --subproject app-web` only, and `askdue_line` over `projects.resolve_supervision` (the view the
      watcher polls) returns ASKDUE for app-web and nothing for main and marketing. The due check ran through the
      watcher's code path, not through a running watcher with a held lock.
- [x] 8.5 **[prod-verify]** From app-web and marketing worktrees, run two authorized harmless `integrate` commands that
      append start/end markers and overlap only if the mutex fails. Include a cross-scope worktree refusal and a failing
      child followed by a successful one. Do not perform a real merge, push or deployment for this check.
      Check: marker intervals do not overlap, the cross-scope command never starts, exit status is propagated, the next
      command acquires the mutex, and all three supervisor heartbeats remain independent.
      Result: PASS. No marker overlap, INTEGRATE WAIT seen, child exit 7 propagated and the next command took the
      mutex, NOT OWNER exits 5, WRONG SCOPE exits 2 without starting the command.
- [x] 8.6 **[prod-verify]** Exercise controlled revival of all three test supervisors, independent watchdog/mailbox
      state, account-switch resume rows, one repository-wide authorized pause/resume and, when provider-fallback is
      installed, a synthetic fallback episode with scoped hand-off details.
      Check: revival/account-switch list each lock and helper without repository deduplication; pause suppresses and resume
      wakes every supervisor; fallback notices and end details are per lock; no heavy-job slot setting changes.
      Result: PASS. The revival plan lists only the dead scoped supervisor with its scoped text; account-switch roles
      list each lock and helper without repository deduplication; repository pause suppresses and resume wakes the
      three supervisors; heavy-job unchanged; fallback not applicable (disabled). A revival text from a session other
      than the revival task is refused by the message gate, as designed.
- [x] 8.7 **[prod-verify]** Repeat the legacy fixture on an unconfigured synthetic repository, then close only the test
      supervisors/helpers and release their own locks. Record PASS/FAIL and decisive output for every scenario outside
      the public repository.
      Check: legacy lock id, titles, HELD and existing output shapes match the pre-change baseline; all three test locks
      are released by their owners; any FAIL leaves the corresponding implementation task unchecked and is reported with
      its output rather than substituted by a unit-test claim.
      Result: PASS. Legacy fixture output matches the baseline; test supervisors and helpers archived and the four test
      locks released (by the conductor with each owner's session id: the test supervisors had ended their turns).

## 9. Follow-ups from the live verification

- [x] 9.1 Name the scoped lock in the Stop hook's "skill not loaded" message: a subproject supervisor reads its scope
      label (or the scoped key), not only the repository name.
      Check: a focused test with a subproject lock asserts the scope label in the message; the main lock keeps today's text.
      Result: PASS. A subproject lock's «no consta» Stop message now reads `demo-repo · <label>` (or the id when it has
      no label); the main lock keeps the bare repository name. Test: `SubprojectGateTest`.
- [x] 9.2 Report `subproject: "main"` in `supervisor-lock list --json` for the main lock of a repository that declares
      subprojects, as `status` already says; undeclared repositories keep `null`.
      Check: focused tests for a declared and an undeclared repository.
      Result: PASS. `list --json` reports `main` for the main lock of a declaring repository and the stored value
      unchanged for an undeclared one. Tests: `SubprojectLockKeyTest`.
- [x] 9.3 Make `ask-queue list --subproject <unknown>` exit 2 with the valid scopes, like `project`, `status`, `list`,
      `sessions` and `backlog`; an unscoped project keeps today's behaviour.
      Check: focused test for an unknown id, a known id and an unscoped project.
      Result: PASS. `ask-queue list --project D --subproject <unknown>` exits 2 with `UNKNOWN SUBPROJECT <id>; valid
      scopes: main, ...` for a declaring repository; known ids, main and undeclared repositories list as before. Tests:
      `SubprojectQueueTest`.
