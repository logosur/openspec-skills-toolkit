## ADDED Requirements

### Requirement: The app's cgroups are found by its processes

`heavy-job` SHALL treat as the app every leaf cgroup of the user's service holding a process named in
`app_process_names`, plus the `app_scope_globs` matches, each classed `main`, `helpers` or `leftover` (none of the live
instance, whatever its processes are called). The app's size in `status`, `sample` and admission SHALL sum `main` and
`helpers`. A `leftover` SHALL be reported apart, never protected, and listed by `heavy-job scan` without a kill line.

**Detector**: `app_cgroups()` over `/proc` and the cgroup tree.
**Signal**: `oom-avoid status` and `samples` list the cgroups by role.
**Gate**: none (measurement).
**Test**: `test_heavy_job_app_cgroups.py`, synthetic `/proc` and cgroup tree.

#### Scenario: the launcher scope of a relaunch counts as the app
- **GIVEN** a fake tree where the app's main process is in `app.slice/app-<id>-<pid>.scope` and three helper processes
  of the same binary are in `app.slice/app-relaunch-<id>-<epoch>.scope`, which no glob matches
- **WHEN** `heavy-job sample` runs
- **THEN** the sample's app size is the sum of both cgroups, and `oom-avoid status` names the launcher scope as
  `helpers`

#### Scenario: an old instance's scope is a leftover
- **GIVEN** a live app instance and an older `app-<id>-<old pid>.scope` holding one process that started before the
  live main process
- **WHEN** `heavy-job status --json` runs
- **THEN** that cgroup has role `leftover`, its size is not in the app's size, and `heavy-job scan` lists its process
  with its pid and cgroup and no kill line

#### Scenario: the roles of a glob-matched cgroup
- **GIVEN** a live app and cgroups an `app_scope_globs` pattern matches
- **WHEN** `app_cgroups()` runs
- **THEN** one that is readable, has no live process (none of the live main's tree, none started after it) while the
  live main is in another cgroup is a `leftover` whatever its processes are called, and one with nothing readable inside
  stays `main`

#### Scenario: older scope holding a process that started before the live main
- **GIVEN** a live app and a cgroup an `app_scope_globs` pattern matches that holds only `browse serve` and
  `chrome_crashpad_handler`, both started before the live main (neither is in `app_process_names`)
- **WHEN** `app_cgroups()` runs
- **THEN** that cgroup is a `leftover`, and it is not in the app's size

#### Scenario: nothing readable inside stays main
- **GIVEN** a live app and a glob-matched cgroup in which no process of this user can be read
- **WHEN** `app_cgroups()` runs
- **THEN** that cgroup is `main` and its size is in the app's

#### Scenario: a leftover process may be a shared server
- **GIVEN** a leftover cgroup holding a process
- **WHEN** `heavy-job scan` runs
- **THEN** the process is listed as a remainder of an earlier instance with its pid and cgroup, the line says it may be
  a server another session uses and that it is not stopped on its own, and no `kill` command is offered

#### Scenario: nothing of the app is found
- **GIVEN** no process of the app binary
- **WHEN** `sample` runs
- **THEN** the app size is absent (not zero) and the command exits 0

### Requirement: A glob that misses the app is visible

`oom-avoid status` SHALL name every app process found in a cgroup that no `app_scope_globs` or `oom_avoid_globs`
pattern matches, with its cgroup, so a wrong glob is seen before it matters.

**Detector**: `app_cgroups()` compared with the glob matches.
**Signal**: one line per unmatched cgroup in `oom-avoid status`.
**Gate**: none.
**Test**: `test_heavy_job_oom_avoid.py`.

#### Scenario: the dock launch uses another desktop id
- **GIVEN** an app process in `app.slice/app-gnome-<another id>-<pid>.scope`, which no glob matches
- **WHEN** `oom-avoid status` runs
- **THEN** it prints one line naming that cgroup as app memory that no glob covers

### Requirement: A session runs in a scope of its own when the option is on

With `session_scopes` true, the `SessionStart` hook `session-scope` SHALL move the session's wrapper, CLI and live
descendants into a new transient scope `claude-session-<id prefix>-<epoch>.scope` under `app.slice`, record it and
print nothing. It SHALL do nothing when the option is off, when the CLI is already in a session scope, or when the CLI
is outside the app's cgroups. This is HYPOTHESIS H1 until task 0.1 passes.

**Detector**: the hook at `startup|resume|clear|compact`.
**Signal**: `heavy-job session-scope --list` and one log line per move.
**Gate**: none (a placement).
**Test**: `test_heavy_job_session_scope.py` (fake `busctl`, synthetic `/proc`, one real-syscall test).

#### Scenario: a new session is moved with its MCP servers
- **GIVEN** `session_scopes` true, a fake tree where the app's main process has a wrapper child, the wrapper a CLI child,
  and the CLI two MCP server children, all in the app's main cgroup, and a fake `busctl`
- **WHEN** the hook runs with the CLI as its parent
- **THEN** the fake saw one `StartTransientUnit` for a `claude-session-*.scope` in `app.slice` whose `PIDs` are exactly
  the wrapper, the CLI and the two MCP servers, the record names that unit and the session, stdout is empty and the exit
  code is 0

#### Scenario: idempotent on resume, clear and compact
- **GIVEN** the CLI already in a `claude-session-*.scope`
- **WHEN** the hook runs again with `resume`, `clear` or `compact`
- **THEN** `busctl` is not called and the exit code is 0

#### Scenario: off, or not inside the app
- **GIVEN** `session_scopes` false, or a CLI whose cgroup is not an app cgroup (a terminal session)
- **WHEN** the hook runs
- **THEN** `busctl` is not called, nothing is recorded and the exit code is 0

#### Scenario: a real throwaway tree is adopted
- **GIVEN** a user manager and a `sleep` tree started by the test itself
- **WHEN** `session-scope` adopts it into a throwaway scope through the real `busctl`
- **THEN** `/proc/<pid>/cgroup` of both processes names that scope and the test stops the unit by its exact name;
  without a user manager the test is skipped

### Requirement: Moving a session fails open

Any failure of `session-scope` (the user manager refuses or does not answer, or a process vanished) SHALL leave the
session where it was, write one log line, record nothing, print nothing and exit 0 within the hook's timeout.

**Detector**: the exit status and duration of the `busctl` call.
**Signal**: one log line naming the failure.
**Gate**: none.
**Test**: `test_heavy_job_session_scope.py` (fake `busctl` that fails or hangs).

#### Scenario: the user manager refuses
- **GIVEN** `session_scopes` true and a fake `busctl` that exits 1
- **WHEN** the hook runs
- **THEN** one log line names the failure, nothing is recorded, stdout is empty and the exit code is 0

#### Scenario: the user manager does not answer
- **GIVEN** a fake `busctl` that sleeps longer than the hook's timeout
- **WHEN** the hook runs
- **THEN** it returns within the timeout with exit code 0 and one log line

### Requirement: A session scope never outlives the app instance that started it

When `app-relaunch` sees the app missing, and on every `heavy-job sample` pass, each recorded session scope whose app
main process is not the live app's main process SHALL be stopped with `systemctl --user stop` by its exact unit name.
Only units this piece recorded SHALL be stopped; no pattern SHALL be used. A record whose CLI is gone SHALL be forgotten.

**Detector**: `heavy-job session-scope --reap`, called by `app-relaunch` on `MISSING` and by `sample`.
**Signal**: one log line per stopped unit; `--list` shows none left.
**Gate**: none.
**Test**: `test_heavy_job_session_scope.py` (fake `systemctl`); `test_app_relaunch.py` for the call on `MISSING`.

#### Scenario: the app died and its sessions stayed
- **GIVEN** two recorded session scopes of app main pid A, A absent from `/proc`, and one recorded scope of the live main
  pid B
- **WHEN** `heavy-job session-scope --reap` runs
- **THEN** the fake `systemctl` saw `--user stop` for exactly the two units of A, by name, and nothing for B's

#### Scenario: never by pattern
- **GIVEN** a live `claude-session-*.scope` that is not in the record
- **WHEN** `--reap` runs
- **THEN** it is not stopped

### Requirement: Reaping never stops a session of a live app

The recorded app main process SHALL be the one the session's CLI descends from. A scope SHALL NOT be stopped while that
process cannot be proved gone, nor while the CLI still descends from a live app main process.

**Detector**: the CLI's ancestry and the main process' own `/proc` entry, read again before a stop.
**Signal**: the corrected record in `session-scope --list --json`.
**Gate**: none.
**Test**: `test_heavy_job_session_scope.py` (synthetic `/proc`, fake `systemctl`).

#### Scenario: a second launch of the app is not the session's app
- **GIVEN** a session under app main pid A and a newer, short-lived main process B of a second launch
- **WHEN** the session is moved, B exits and `--reap` runs
- **THEN** the record names A and nothing is stopped

#### Scenario: a main process that cannot be read is not a dead one
- **GIVEN** a recorded scope whose app main process has a `/proc` entry that cannot be read
- **WHEN** `--reap` runs
- **THEN** nothing is stopped and the record is kept

#### Scenario: the record names the wrong process
- **GIVEN** a recorded main process that is gone and a CLI that descends from a live app main process
- **WHEN** `--reap` runs
- **THEN** nothing is stopped and the record names the live main process

### Requirement: A session can have a memory ceiling

With `session_memory_high` set to a percentage of the RAM, each new session scope SHALL carry `MemoryHigh` with that
value. With null (the default) no `MemoryHigh` SHALL be set. A value that is not a percentage SHALL keep the default and
print one stderr line.

**Detector**: the property list of the `StartTransientUnit` call.
**Signal**: `session-scope --list` shows the ceiling per scope.
**Gate**: none.
**Test**: `test_heavy_job_session_scope.py`.

#### Scenario: a ceiling is set
- **GIVEN** `session_memory_high` `"25%"` and a fake RAM total
- **WHEN** a session is moved
- **THEN** the call carries `MemoryHigh` equal to 25 % of that total, in bytes

#### Scenario: a wrong value
- **GIVEN** `session_memory_high` `"lots"`
- **WHEN** a session is moved
- **THEN** no `MemoryHigh` is set and one stderr line names the key

### Requirement: The app keeps the oomd preference only while the sessions are out of it

`oom_avoid_mode` SHALL accept `jobs` (the default, today's behaviour) and `app`. In mode `app`, `sample` and
`app-relaunch` after a return SHALL keep `avoid` on the `main` and `helpers` cgroups and the desktop shell, never on a
session, job or `leftover` cgroup, and only while no session process is inside `main` or `helpers`; otherwise the mode
SHALL act as `jobs` and `oom-avoid status` SHALL give the number of sessions inside.

**Detector**: `oom_reconcile()` in mode `app`, fed by `app_cgroups()` and the session records.
**Signal**: `oom-avoid status [--json]`: `mode`, `effective_mode`, `blocked_by`.
**Gate**: none.
**Test**: `test_heavy_job_oom_mode.py` (fake `systemctl`, `HEAVY_JOB_XATTR_FAKE_DIR`).

#### Scenario: sessions out, the app is protected with no job running
- **GIVEN** mode `app`, no job running, the app's `main` and `helpers` cgroups holding only app processes, two session
  scopes and the shell service in the fake tree
- **WHEN** `heavy-job sample` runs
- **THEN** `main`, `helpers` and the shell carry `user.oomd_avoid` read back as `1`, the session scopes do not, and
  `status` says `efectivo: sí` for the three

#### Scenario: a session still inside blocks the mode
- **GIVEN** mode `app`, no job running and one session CLI in the `main` cgroup
- **WHEN** `sample` runs
- **THEN** no attribute is written, an earlier `avoid` from mode `app` is removed, and `status --json` has
  `effective_mode` `jobs` and `blocked_by` 1

#### Scenario: mode jobs is unchanged
- **GIVEN** the default mode
- **WHEN** a job runs in its scope and ends with no other job running
- **THEN** the preference is applied and reset exactly as memory-guard specifies

### Requirement: One machine-wide budget admits every cold wake

`heavy-job wake-admit --source S --target ID…` SHALL answer `GRANT` or `WAIT <budget|memory|cooldown>` per target in
order, from one locked ledger, exiting 0 only when all were granted (75 otherwise). It SHALL grant at most
`per_window` targets in any `window_min` minutes, each only if `heavy-job memory --need` for `need_pct` times (grants
younger than `warmup_s` + 1) answers GO; UNKNOWN SHALL never grant.

**Detector**: the ledger `wakes.json`.
**Signal**: each `WAIT` names its reason.
**Gate**: the callers and the message gate (requirements below).
**Test**: `test_heavy_job_wake_budget.py` (fake memory verdicts, simulated clock).

#### Scenario: the window caps a burst
- **GIVEN** the budget on with `per_window` 2 and `window_min` 2, and memory always GO
- **WHEN** one call asks for five targets
- **THEN** the first two are `GRANT`, the other three `WAIT budget`, and the exit code is 75

#### Scenario: wakes still warming up count against memory
- **GIVEN** the budget on, `need_pct` 3, two grants made 30 s ago with `warmup_s` 120, and a fake memory that answers GO
  only for a need of 6 or less
- **WHEN** a third target is asked after the window has room
- **THEN** the memory question is for 9, the answer is WAIT, and the target is `WAIT memory`

#### Scenario: an unreadable memory never grants
- **GIVEN** the budget on and a fake memory that answers UNKNOWN
- **WHEN** one target is asked
- **THEN** it is `WAIT memory`

#### Scenario: concurrent callers share the window
- **GIVEN** the budget on with `per_window` 2 and memory always GO
- **WHEN** three processes ask for two targets each at the same time
- **THEN** exactly two targets in total are granted

### Requirement: A granted wake is not spent twice and the budget slows down after a kill

A target granted less than `grant_valid_min` ago SHALL be granted again without spending. For `cooldown_min` after an
oomd kill of the app recorded by `app-relaunch`, at most `cooldown_per_window` targets SHALL be granted per window.
`heavy-job wakes [--json]` SHALL show the window, the grants in flight and the last refusals with their reasons.

**Detector**: the ledger and the `app-relaunch` death record.
**Signal**: `heavy-job wakes`.
**Gate**: the budget.
**Test**: `test_heavy_job_wake_budget.py`.

#### Scenario: a retry does not spend twice
- **GIVEN** a target granted 3 minutes ago and `grant_valid_min` 10
- **WHEN** the same target is asked again with the window full
- **THEN** it is `GRANT` and the ledger has still one grant for it

#### Scenario: cool-down after the app was killed
- **GIVEN** `app-relaunch` recorded an oomd kill 10 minutes ago, `cooldown_min` 30 and `cooldown_per_window` 1
- **WHEN** two targets are asked with memory GO
- **THEN** one is `GRANT` and the other `WAIT cooldown`

### Requirement: With the budget off every wake is granted

With `wake_budget.enabled` false (the default), or for a caller that finds no `heavy-job`, every target SHALL be granted
with reason `off`, no ledger SHALL be written, and every caller and gate of this change SHALL behave as before it.

**Detector**: the `wake_budget` key.
**Signal**: reason `off`.
**Gate**: none.
**Test**: `test_heavy_job_wake_budget.py` and the budget-off cases of each caller's test file.

#### Scenario: off grants everything
- **GIVEN** the default configuration
- **WHEN** any number of targets is asked
- **THEN** every one is `GRANT` with reason `off`, the exit code is 0 and no ledger file is written

#### Scenario: no heavy-job
- **GIVEN** a `PATH` without `heavy-job`
- **WHEN** `account-switch mine` and `supervisor-lock wake-next` run
- **THEN** they list exactly what they would list with the budget off

#### Scenario: a heavy-job that cannot answer fails open and says so
- **GIVEN** a `heavy-job` that exits with 3, or prints something that is not JSON, or does not know `wake-admit`
- **WHEN** `supervisor-lock wake-next` or a revive pass asks the budget
- **THEN** every target is granted as with the budget off, and one line per call is appended to `wake-budget.log`
  naming the cause and how many targets went through unasked; a budget that answers `enabled: false` writes no line

### Requirement: The resume after an account switch is admitted by memory on every plan

With the budget on, `account-switch` SHALL submit the resume rows its plan and quota rule admits, supervisors first, to
`wake-admit --source account-switch`. A row not granted SHALL stay deferred with the reason «memoria», shown by `mine`,
`brief` and `audit` and not counted by `audit` as a difference. `mine --wait S` SHALL ask again until a row is granted
or S passes. `remote-next` SHALL ask the budget instead of its own memory check.

**Detector**: `admit_resume()` and `cmd_remote_next()`.
**Signal**: «aplazada: memoria» rows in `mine`, `brief`, `audit`.
**Gate**: the message gate (cold wake without a grant).
**Test**: `test_account_switch.py`.

#### Scenario: a large plan no longer resumes everyone at once
- **GIVEN** a switch to a plan that is not small, eight resume rows of which two are supervisors, the budget on with
  `per_window` 2, and memory GO
- **WHEN** the claimant runs `mine`
- **THEN** it lists the two supervisors to send, and the six others as «aplazada: memoria»

#### Scenario: the next wave comes from mine
- **GIVEN** the state above, the two first rows sent, and the window free again
- **WHEN** the claimant runs `mine --wait 100`
- **THEN** it lists the next two rows

#### Scenario: off restores today's behaviour
- **GIVEN** the budget off
- **WHEN** the claimant runs `mine`
- **THEN** the rows listed are exactly those of the plan and quota rule

### Requirement: No session deferred by memory is lost

While resume rows wait for memory, `account-switch mine` SHALL renew the claim of the claimant that runs it by writing
`claim_renewed_at`, never by rewriting `claimed_at`. The window checks and the liveness of a claim SHALL start from
`max(claimed_at, claim_renewed_at or 0)`. A claim SHALL also write `first_claimed_at` once, which no later claim moves.
The audit SHALL count a listed session as resumed when it ran a turn since the switch (a refused limit error is not a
turn) or its record shows activity since `first_claimed_at`; a `remote` row deferred on purpose SHALL be listed with
its reason, not as a difference. The message gate SHALL accept
the resume text of a granted row inside the renewed window, never past `account_switch_ttl_s`.

**Detector**: the claim fields of the switch event.
**Signal**: `mine` shows the claim's new end.
**Gate**: `account_switch_resume` in the message gate.
**Test**: `test_account_switch.py`, `test_cross_project_message_gate.py`.

#### Scenario: a deferred row is sent after the first claim window
- **GIVEN** rows still deferred by memory and the original claim window over, inside `account_switch_ttl_s`
- **WHEN** a granted row's resume text is sent by the claimant whose claim `mine` renewed
- **THEN** the message gate allows it

#### Scenario: a renewal does not hide the first waves from the audit
- **GIVEN** a claim renewed twice while rows waited for memory
- **WHEN** `claimed_at` and `claim_renewed_at` are read, and `audit` runs
- **THEN** `claimed_at` is the original instant, `claim_renewed_at` the last renewal, and the audit counts activity
  since `first_claimed_at`

#### Scenario: a later claim does not move the audit
- **GIVEN** a switch claimed, released and claimed again, and a session that ran a turn between the two claims
- **WHEN** `audit` runs
- **THEN** that session is not a difference, one with no turn and no activity since the switch is, and a deferred
  `remote` row is listed as deferred with its reason

#### Scenario: which checks read which field
- **GIVEN** a claim renewed while rows waited
- **WHEN** `claim_problem()`, `account_switch_resume()`, `live_claim()` and the `CLAIM_TTL` test in `claim()` run
- **THEN** they start from `max(claimed_at, claim_renewed_at or 0)`, while the Remote Control deadline reads
  `claimed_at` and `audit_resumed()` reads `first_claimed_at`

#### Scenario: never past the switch's lifetime
- **GIVEN** a switch older than `account_switch_ttl_s`
- **WHEN** `mine` runs
- **THEN** it renews nothing and the gate refuses the resume text as stale

### Requirement: A notification to a session not yet admitted is held on every plan

With the budget on, the switch event SHALL carry `admission.memory: true`, and the cold-start hold of `fallback-gate`
SHALL hold a «stopped» task notification of a session not yet admitted on every plan, not only on small plans.

**Detector**: `cold_start_stopped_task_decision` in `fallback-gate`.
**Signal**: the hold's journal line.
**Gate**: that hold.
**Test**: `test_fallback_mode.py`.

#### Scenario: held on a large plan
- **GIVEN** the budget on, a switch to a plan that is not small two minutes ago, and a session not in the event's
  admitted list
- **WHEN** a task notification with status «stopped» reaches that session
- **THEN** `fallback-gate` holds it and journals it, as it does today on small plans

#### Scenario: off keeps today's rule
- **GIVEN** the budget off and a switch to a plan that is not small
- **WHEN** the same notification arrives
- **THEN** it is not held

#### Scenario: the hold of a deferred row outlasts the cold-start window
- **GIVEN** the budget on, a session still listed in `admission.memory_deferred`, and a switch older than
  `resume_admission.cold_start_min` but younger than `account_switch_ttl_s` (counted from `max(at, not_before)`) and not
  done
- **WHEN** a «stopped» task notification reaches that session
- **THEN** it is held and journaled, and the same notification is let through once the row has left
  `admission.memory_deferred`, once the switch is done, or once it is older than `account_switch_ttl_s`

#### Scenario: past the cold-start window nothing else is held
- **GIVEN** the same switch, and a session that is not in `admission.memory_deferred` (not admitted by quota, or
  granted), or a list left behind without `admission.memory`
- **WHEN** a «stopped» task notification reaches that session after `resume_admission.cold_start_min`
- **THEN** it is not held

### Requirement: The end of a fallback episode is staggered

With the budget on, the supervisor watcher SHALL ask `wake-admit --source fallback-end --target <supervisor session>`
before emitting `FALLBACK_END` for a project, also when the project leaves the episode through its override, and on
`WAIT` stay armed and ask again on its next poll.

**Detector**: the watcher's episode-end branch.
**Signal**: `FALLBACK_END` emitted one project at a time.
**Gate**: the budget.
**Test**: the `FALLBACK_END` tests of `test_supervisor_lock.py`.

#### Scenario: three projects end the episode together
- **GIVEN** three supervisors whose watchers see the episode end on the same poll, the budget on with `per_window` 1
  and memory GO
- **WHEN** the watchers poll
- **THEN** one emits `FALLBACK_END` and the other two stay armed; after the window, the next one emits

#### Scenario: off restores today's behaviour
- **GIVEN** the budget off
- **WHEN** the episode ends
- **THEN** every watcher emits `FALLBACK_END` on its first poll

### Requirement: The sessions an episode held are woken one at a time

`supervisor-lock wake-next --project <dir> [--wait S] [--json]` SHALL answer `SEND <session> <text>` for the next held
session of that project that the budget grants, `WAIT <reason>`, or `NONE`; a held session with a live process SHALL
count as settled. The supervision skill SHALL tell the supervisor to loop it until `NONE` instead of messaging the held
list directly.

**Detector**: the held journal of the ended episode.
**Signal**: `wake-next` lines.
**Gate**: the message gate refuses a cold wake of a held session sent without a grant.
**Test**: `test_supervisor_wake_next.py`.

#### Scenario: held sessions one by one
- **GIVEN** a project with three held sessions of the ended episode, one of them already alive, and the budget allowing
  one grant per window
- **WHEN** the supervisor runs `wake-next --project <dir>` three times across two windows
- **THEN** the first answer is `SEND` for one cold session, the second `WAIT budget`, the third (next window) `SEND` for
  the other cold session, and a fourth call answers `NONE`

#### Scenario: the project is named with --project
- **GIVEN** a project with one cold held session
- **WHEN** the supervisor runs `wake-next --project <dir>` and, in another test, `wake-next --dir <dir>`
- **THEN** both name the same project and answer the same

#### Scenario: off hands out every held session
- **GIVEN** the budget off and two cold held sessions
- **WHEN** `wake-next` runs three times
- **THEN** the first two answers are `SEND` and the third is `NONE`

### Requirement: Revival and Remote Control wakes draw from the same budget

With the budget on, `supervisor-lock revive` and `supervisor-lock rc` SHALL submit each planned target that is cold (no
live process) to `wake-admit --source revive|rc`, after their memory gate and cap. A live target SHALL neither ask nor
spend a grant. A target not granted SHALL be deferred like `memory_gate.trim` does: entry restored, no attempt spent,
one `DEFER` line, never GIVEUP.

**Detector**: the planning pass of `revival.py` and `rc.py`, and `cold_wake.py`.
**Signal**: `DEFER … wake budget` lines and `heavy-job wakes`.
**Gate**: the budget.
**Test**: `test_supervisor_memory_gate.py` and `test_remote_control_always.py`.

#### Scenario: after a relaunch the supervisors come back in turns
- **GIVEN** five dead supervisors, the memory gate GO, no per-pass cap, and the budget granting two
- **WHEN** a revive pass plans
- **THEN** two are named, three are `DEFER` with their attempts unchanged, and the next pass after the window names the
  next two

#### Scenario: a live target does not spend a turn
- **GIVEN** the budget granting two, five cold sessions cut by an API error and one session that still has a process and
  is also named
- **WHEN** a revive pass plans
- **THEN** the live one is named without being asked to the budget, the two grants go to cold sessions, and the other
  three cold ones are `DEFER` with their attempts unchanged

### Requirement: A cold wake without a grant is refused at the sender

With the budget on, `cross-project-message-gate` SHALL deny a message to a local app session with no live process
unless the ledger holds a grant for it younger than `grant_valid_min`, naming the command that grants. Any other
recipient and a turn the developer drives SHALL not be gated by this rule, which SHALL run after the gate's existing
verdicts and never allow what they deny.

**Detector**: the gate's recipient resolution (`registry()`) and `cold_wake.alive()`.
**Signal**: the denial text.
**Gate**: this rule.
**Test**: `test_cross_project_message_gate.py`, fake ledger and registry.

#### Scenario: an ungranted cold wake is refused
- **GIVEN** the budget on, a recipient of the same project with no live process and no grant
- **WHEN** a supervisor's automated turn sends it a message
- **THEN** the gate denies and the reason names `heavy-job wake-admit --source manual --target <id>`

#### Scenario: a granted cold wake passes
- **GIVEN** the budget on and a grant for that recipient made 2 minutes ago
- **WHEN** the message is sent
- **THEN** this rule does not deny it

#### Scenario: a warm recipient is not gated
- **GIVEN** the budget on and a recipient whose process is alive
- **WHEN** a message is sent
- **THEN** this rule does not deny it

#### Scenario: a recipient that is not a local session is not gated
- **GIVEN** the budget on and a `SendMessage` to a subagent, a teammate or a remote or cloud session, which the gate's
  recipient resolution does not resolve to a local app session
- **WHEN** the message is sent
- **THEN** this rule does not deny it and no ledger lookup is made

#### Scenario: the developer's own turn
- **GIVEN** the budget on, a cold recipient, and the sending session driven by the developer under the gate's presence
  rule
- **WHEN** he has it send a message
- **THEN** this rule does not deny it

#### Scenario: a failure of the rule lets the message through
- **GIVEN** the budget on, a cold recipient and an error raised inside the rule
- **WHEN** a message is sent
- **THEN** the gate allows it and `decisions.log` gets a `cold-wake-error` line

#### Scenario: it never allows what another check denies
- **GIVEN** the budget on, a grant for the recipient, and a recipient of another project
- **WHEN** a message is sent
- **THEN** the gate's cross-project verdict stands and no cold-wake line is written

### Requirement: Container starts wait for memory when the option is on

With `stack_admission` true, `heavy-job-gate` SHALL deny a bare `ddev start`, `ddev restart`, `docker compose up` (not
`--dry-run`) or `docker run` without `--rm`, and give the wrapped form `heavy-job run --kind stack -- <command>`. The
kind `stack` SHALL run in the light pool after `heavy-job memory --need <stack_need_pct>` answers GO. With the option off
the classification of those commands SHALL be unchanged.

**Detector**: `heavy_job_classifier` class `stack`.
**Signal**: the gate's denial and `heavy-job status` (a stack waiting for memory).
**Gate**: `heavy-job-gate`.
**Test**: `test_heavy_job_gate.py`, `test_heavy_job_memory.py`.

#### Scenario: a stack start waits for memory
- **GIVEN** `stack_admission` true and `stack_need_pct` 10
- **WHEN** a session runs `docker compose up -d`
- **THEN** the gate denies with the wrapped form; the wrapped form waits while the fake memory answers WAIT for 10 and
  runs the command once it answers GO

#### Scenario: one-shot and dry runs are not stacks
- **GIVEN** `stack_admission` true
- **WHEN** a session runs `docker run --rm alpine true` or `docker compose up --dry-run`
- **THEN** the gate does not deny them as a stack

### Requirement: An oomd kill of the app is recorded and told once

On the first tick that sees the app missing, `app-relaunch` SHALL search the user journal once for a `systemd-oomd
killed` line naming a cgroup that held the app while alive. Found: a death with cause `oomd`, one trail line and one
notification, once per outage. Not found or unreadable: cause `unknown`, never a guess. Pressure and size SHALL come
only from a readable system journal and be absent otherwise. The record SHALL gain `back_at` and `back_by` when the
app returns.

**Detector**: `app-relaunch check` on `MISSING`.
**Signal**: trail `KILLED oomd`, one notification per death.
**Gate**: none.
**Test**: `test_app_relaunch.py` (fake `journalctl`, synthetic `/proc`).

#### Scenario: an oomd kill is recognised
- **GIVEN** the app was alive with its processes in two cgroups, then missing, and a fake user journal with
  `<one of them>: systemd-oomd killed some process(es) in this unit.` one minute before
- **WHEN** `app-relaunch check` runs
- **THEN** the state has a death with cause `oomd`, the trail has one `KILLED oomd` line, the fake `notify-send` was
  called once, and a second tick does not notify again

#### Scenario: the count wording does not matter
- **GIVEN** the same journal line with `killed 254 process(es)` instead of `killed some process(es)`
- **WHEN** `check` runs
- **THEN** the cause is `oomd`

#### Scenario: no line, no guess
- **GIVEN** the app missing and a journal with no such line, or a `journalctl` that fails
- **WHEN** `check` runs
- **THEN** the cause is `unknown`, nothing is notified for the cause, and `status` says it is unknown

#### Scenario: the follow-up calls and the record's keys
- **GIVEN** a death
- **WHEN** the app is seen alive again
- **THEN** the record has `back_at` and `back_by`, and `oom-avoid apply --app-only` and `session-scope --reap` are
  called only in their mode, each tolerating a `heavy-job` without the subcommand (one trail line, no failure)

#### Scenario: a dry run writes nothing
- **GIVEN** the journal of the first scenario
- **WHEN** `check --dry-run` runs
- **THEN** it prints the cause, after the outcome line, and writes no state, trail or notification

#### Scenario: pressure and size need the system journal
- **GIVEN** a death with cause `oomd` and a system journal that lists the killed unit with `Pressure: Avg10: 40.75` and
  `Current Memory Usage: 8.0G` on a 16 GiB machine, then the same death with a system journal that cannot be read
- **WHEN** `check` runs in each case
- **THEN** the first record has `pressure_pct` 40.75 and `size_pct` 50.0, and the second has neither key

#### Scenario: the follow-up calls wait for their option
- **GIVEN** a recorded death and the app seen alive again
- **WHEN** `check` runs with the `heavy-job` defaults, then with `oom_avoid_mode` `app`, then with `session_scopes` true
  and a `heavy-job` that has no such subcommand
- **THEN** the first run calls nothing, the second calls `oom-avoid apply --app-only`, the third calls `session-scope
  --reap`, and the missing subcommand leaves one `AFTER-RETURN … not available or failed` line and no error

### Requirement: The kill is shown where people look

`app-relaunch status [--json]` SHALL show the last death, its cause, when the app came back and the oomd kills of 24 h
and 7 days. The revival text, the watchdog's dead-supervisor notice and section 3 of the status reports SHALL each say
it in one plain sentence without codes, unit names or paths.

**Detector**: the death record of `app-relaunch`.
**Signal**: `status`, the revival text, the watchdog notice, the report line.
**Gate**: none.
**Test**: `test_app_relaunch.py`, `test_supervisor_lock.py`, `test_supervisor_reports.py`.

#### Scenario: the report says it in words
- **GIVEN** a snapshot whose machine section carries one oomd death at 05:13 and the app back at 05:17
- **WHEN** the report is rendered
- **THEN** section 3 has one line saying that the app closed for lack of memory at 05:13 and came back at 05:17, with no
  unit name, path or code

#### Scenario: the revival text names the cause
- **GIVEN** an oomd death 20 minutes ago
- **WHEN** the revival text for a dead supervisor is built
- **THEN** it has one sentence saying the app closed for lack of memory and came back, with both times

### Requirement: Every oomd kill is kept in the memory samples

`heavy-job sample` SHALL store the units the user journal says systemd-oomd killed since the previous sample, each with
its kind (`app`, `session`, `job`, or other), and `samples` SHALL summarise kills per day and per kind. A journal that
cannot be read SHALL leave the field absent, not empty, and the summary SHALL then have no per-day counts (null, not
zero).

**Detector**: `sample`.
**Signal**: `samples`.
**Gate**: none.
**Test**: `test_heavy_job_samples.py` (fake `journalctl`).

#### Scenario: a session and a job killed
- **GIVEN** a fake journal with one kill of a recorded session scope and one of a `heavy-job` unit since the last sample
- **WHEN** `sample` and then `samples --json` run
- **THEN** the sample lists both with kinds `session` and `job`, and the summary counts one of each for that day

### Requirement: Off restores today's behaviour and nothing names a machine

Every new key SHALL live in the `heavy-job` or `app-relaunch` config piece with a neutral default: `session_scopes`
false, `session_memory_high` null, `oom_avoid_mode` `jobs`, `wake_budget.enabled` false, `stack_admission` false. With
those defaults every existing command, hook and gate SHALL behave as before. A wrong value SHALL keep its default with
one stderr line. No default SHALL name a machine, an account or a project.

**Detector**: the validator's `global-*` rules and `privacy-check.py`.
**Signal**: their findings.
**Gate**: CI and the commit checks.
**Test**: the existing suites of the touched pieces pass unchanged with the defaults.

#### Scenario: the defaults change nothing
- **GIVEN** the toolkit's config pieces as shipped
- **WHEN** the existing tests of `heavy-job`, `account-switch`, `supervisor-lock`, `app-relaunch`, `fallback-gate` and
  `cross-project-message-gate` run
- **THEN** they pass without changes to their assertions

### Requirement: It is verified without loading the machine

Every test of this change SHALL be synthetic (fake `/proc`, cgroups, pressure, journal, `busctl`, `systemctl`, memory
verdicts) except one real-syscall test on a throwaway process tree of its own. No test or probe SHALL generate memory
pressure on the developer's machine, or move or stop a session or scope it did not create. Behaviour under real
pressure SHALL be judged from the samples after the owner turns the options on.

**Detector**: the tests' sandbox checks (fakes first on `PATH`, `HEAVY_JOB_SCOPE_LAUNCHER=none`).
**Signal**: a test that reaches a real binary fails.
**Gate**: the test package's defaults.
**Test**: each new test file asserts its fakes are the ones called.

#### Scenario: no test reads the real journal
- **GIVEN** the test package's defaults
- **WHEN** a `heavy-job sample` runs in a test that brings no fake `journalctl`
- **THEN** the sample has no `oomd_kills` and the real `journalctl` was not executed

#### Scenario: a test cannot reach the real user manager
- **GIVEN** any test of this change except the real-syscall one
- **WHEN** it runs
- **THEN** the fakes record every `busctl`, `systemctl` and `journalctl` call and the real ones are never executed
