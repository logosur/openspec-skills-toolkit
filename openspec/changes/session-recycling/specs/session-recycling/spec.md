# Spec Delta — session-recycling

## Purpose

Defines when a session of a supervision (supervisor, questions session, closing session and, optionally, a child the
supervisor started) is recycled. It also defines how: the app clears the session's conversation, and the fresh context
picks up the work from the registry and a baton. All of it applies so that no session carries an old context through a
foreseeable cold wake. Key names and defaults are in `design.md` D12; triggers T1–T6 in D3; blockers B1–B13 in D5.
Requirements marked **[HYPOTHESIS: task 0.n]** hold only once that task has passed; the task says what changes if it
fails.

## ADDED Requirements

### Requirement: Off restores today's behaviour
With `recycle.enabled` not exactly `true`, or the `supervision` piece unreadable, no part of this capability SHALL act.
`supervisor-lock recycle` SHALL print `RECYCLE-OFF` and exit 0; `--apply`, `--picked-up` and `baton --lint` SHALL exit 7
and write nothing. No `RECYCLE` or `PICKUP` line, Stop block, `recycled` revive target or new SessionStart text SHALL
appear, even with a recycle marker on disk.

#### Scenario: A marker on disk with the option off
- **GIVEN** `recycle.enabled` false and a fresh marker `recycle/<id>.json` for the lock owner
- **WHEN** the SessionStart hook runs with `source: "clear"` for that session
- **THEN** its additional context equals today's «new process» text, word for word

#### Scenario: Wrong type
- **GIVEN** `recycle.enabled` is the string `"yes"`
- **WHEN** `supervisor-lock recycle --json` runs
- **THEN** it prints `RECYCLE-OFF` and exits 0

### Requirement: Context size and compactions are read from the session's transcript
The detector SHALL take a session's context as `input_tokens + cache_creation_input_tokens + cache_read_input_tokens` of
the newest main-chain assistant record in its transcript tail. It SHALL count a compaction as a record with
`isCompactSummary` true, and SHALL take the context right after a compaction from the first assistant record after it.
A transcript it cannot read, or a scan over its time budget, SHALL make the session «not due», never due.

#### Scenario: Unreadable transcript
- **GIVEN** a lock owner whose transcript path does not exist
- **WHEN** `recycle --json` runs
- **THEN** that session is not reported as due and the exit code is 0

#### Scenario: Context after a compaction
- **GIVEN** a transcript with an assistant record of 287 000 context, a compact summary, then an assistant record of
  165 000
- **WHEN** the detector reads it
- **THEN** the context now is 165 000, the post-compaction context is 165 000, and compactions since start is 1

### Requirement: A recycle is due only when a trigger fired and the saving reaches the role's minimum
A session SHALL be reported due when at least one enabled trigger of T1–T6 fired in its current episode **and**
`ctx_now − (fresh_base_tokens + pickup_tokens[role]) ≥ min_saving_tokens[role]`. A role not listed in `recycle.roles`
SHALL never be due.

#### Scenario: Guard entry of a large supervisor (T1)
- **GIVEN** the defaults, a supervisor at 170 000 tokens, nothing in flight, and `beat --phase guardia` just accepted
- **WHEN** `recycle --session <owner> --json` runs
- **THEN** it reports `RECYCLE <owner> supervisor T1 ctx=170000 saving=60000 runnable` and exits 1

#### Scenario: Below the minimum
- **GIVEN** the defaults and a supervisor at 140 000 tokens entering guard
- **WHEN** the detector runs
- **THEN** nothing is due (saving 30 000 < 40 000) and the exit code is 0

#### Scenario: A short wait inside the cache lifetime is not T1
- **GIVEN** `cache_ttl_min` 60 and a supervisor at 250 000 arming `wait --timeout 600`
- **WHEN** the detector runs
- **THEN** T1 does not fire for that wait

#### Scenario: Idle helper (T1)
- **GIVEN** the defaults and a questions session at 140 000 tokens, idle for 61 minutes, with no dialog open and no queue
  item asked to it
- **WHEN** the detector runs for its lock
- **THEN** it reports `RECYCLE <questions id> questions T1 … runnable` (saving 47 000 ≥ 30 000)

#### Scenario: Rotation ahead (T2)
- **GIVEN** the defaults and the supervisor runs `recycle --usage-pct 92`
- **WHEN** the detector runs on a lock whose closing session is at 130 000 and idle
- **THEN** the closing session is due by T2 even though it has been idle only 5 minutes

#### Scenario: T2 is never evaluated without a usage reading
- **GIVEN** the defaults, no `--usage-pct`, and no usage reading in the supervision package (task 0.7 found none)
- **WHEN** `beat`, `wait` or the Stop hook evaluate recycles
- **THEN** no line or block names T2

#### Scenario: Compactions backstop (T4) and big after compaction (T5)
- **GIVEN** a busy-then-idle supervisor with 2 compactions since start and 155 000 right after the last one
- **WHEN** the detector runs at a safe point
- **THEN** both T4 and T5 have fired and the report names the first in the order T1, T2, T3, T4, T5, T6

#### Scenario: Role not enabled
- **GIVEN** `roles` is `["supervisor"]` and an idle closing session at 290 000
- **WHEN** the detector runs
- **THEN** the closing session is not reported

#### Scenario: Age off by default
- **GIVEN** the defaults and a supervisor alive for eight days at 120 000
- **WHEN** the detector runs
- **THEN** nothing is due

### Requirement: A due recycle runs only when no blocker holds
The detector, `--apply` and the hook SHALL evaluate B1–B13 for the target. With any blocker present:
- the detector SHALL report `held=<blocker id>` and exit 10 (if nothing else is runnable);
- `--apply` SHALL exit 7, print the blocker and write nothing.

A blocker SHALL never be bypassed by a flag.

#### Scenario: Paused project (B1)
- **GIVEN** a due supervisor whose project carries a pause marker
- **WHEN** `recycle --apply --target self` runs
- **THEN** it exits 7 with `held=B1` and the lock's `skill_seen` is unchanged

#### Scenario: The developer is writing here (B2)
- **GIVEN** a due supervisor and a genuine developer message in its transcript 4 minutes ago, `presence_min` 20
- **WHEN** the detector runs
- **THEN** the session is reported `held=B2`

#### Scenario: An unanswered developer message (B3)
- **GIVEN** a developer message in the supervisor's transcript newer than its last assistant turn end, 3 hours old
- **WHEN** `--apply` runs
- **THEN** it exits 7 with `held=B3`

#### Scenario: Merge in progress (B4)
- **GIVEN** `MERGE_HEAD` exists in a worktree of the project
- **WHEN** `--apply` runs for the supervisor
- **THEN** it exits 7 with `held=B4`

#### Scenario: Deploy under way (B5)
- **GIVEN** a «Trabajo en vuelo» row of type deploy in state running
- **WHEN** the detector runs
- **THEN** the supervisor is `held=B5`

#### Scenario: Background work that reports back (B6)
- **GIVEN** a due supervisor whose CLI process has a live child `heavy-job wait 123` besides its watcher
- **WHEN** `--apply` runs
- **THEN** it exits 7 with `held=B6`; with only `supervisor-lock wait --owner <id>` as child it is not held by B6

#### Scenario: The closing session's own watcher is not work in flight (B6)
- **GIVEN** an idle, due closing session whose only live child process is `supervisor-lock wait-closer`
- **WHEN** the detector runs
- **THEN** it is not held by B6

#### Scenario: Subagent in flight (B6)
- **GIVEN** an `Agent` `tool_use` in the supervisor's transcript tail with no `tool_result`
- **WHEN** the detector runs
- **THEN** it reports `held=B6`

#### Scenario: Questions session with an open dialog or asked items (B8)
- **GIVEN** a due questions session with an `AskUserQuestion` without result, or one `ask-queue` item `asked` to it
- **WHEN** the supervisor runs `--apply --target <questions id>`
- **THEN** it exits 7 with `held=B8`

#### Scenario: Closing session working (B9)
- **GIVEN** a due closing session that is busy
- **WHEN** `--apply` runs for it
- **THEN** it exits 7 with `held=B9`

#### Scenario: The app refused recently (B10)
- **GIVEN** `recycle --done <id> --result declined` 30 minutes ago and `declined_wait_min` 120
- **WHEN** the detector runs
- **THEN** the session is `held=B10`, and after 121 minutes it is runnable again

#### Scenario: Not started by the clearer (B12)
- **GIVEN** a child whose app record shows the developer started it, `roles` containing `child`
- **WHEN** the supervisor runs `--apply --target <child>`
- **THEN** it exits 7 with `held=B12`

### Requirement: The baton is written to the configured path and holds only the hand-over delta
`recycle --baton-path --session S` SHALL print the path to write: `baton_path` with `{project}`, `{key}` and `{role}`
expanded and `~` resolved; with `baton_path` empty or not a string, `<registry-dir>/BATON-<role>.md`. A relative template
SHALL be refused, and the path SHALL fall back to the registry directory. The baton SHALL have the sections of
`design.md` D8 and SHALL NOT copy the registry's tables.

#### Scenario: Toolkit default
- **GIVEN** `baton_path` empty
- **WHEN** `recycle --baton-path` runs for the owner of lock `k1` on project `demo`
- **THEN** it prints `<checkout>/.claude/context/supervisor/BATON-supervisor.md`, a git-ignored path

#### Scenario: Template from the private override
- **GIVEN** `baton_path` = `~/notes/{project}/BATON-{role}.md`
- **WHEN** it runs for project `demo`
- **THEN** it prints `<home>/notes/demo/BATON-supervisor.md`

#### Scenario: Relative template
- **GIVEN** `baton_path` = `notes/{project}.md`
- **WHEN** it runs
- **THEN** it prints the registry-directory default and stderr names the refused template

### Requirement: The baton lint finds structural problems
`baton --lint --session S` SHALL exit 1 with one `BATON <finding>` line per problem, and 0 with `BATON-OK`. It SHALL find:
- a missing section, or an empty one without «none»;
- a header that disagrees with the lock (key, session, phase);
- a size over `baton_max_bytes`.

`recycle --apply` for a supervisor SHALL run the lint and exit 7 on any finding.

#### Scenario: Oversized
- **GIVEN** a baton of 9 000 bytes
- **WHEN** the lint runs
- **THEN** it exits 1 with `BATON too-big 9000>8192`

#### Scenario: Clean baton
- **GIVEN** every section filled, the header equal to the lock, the registry rewritten 5 minutes before the baton
- **WHEN** the lint runs
- **THEN** it exits 0 with `BATON-OK`


### Requirement: The baton lint finds stale or missing hand-over content
The lint SHALL also report:
- a baton older than the registry's last rewrite;
- a registry rewrite older than `baton_registry_max_age_min`;
- a live in-flight item (the B6 sources) without a «Trabajo en vuelo» row;
- a developer message of the last 6 hours that the baton neither quotes nor lists as answered.

#### Scenario: Missing open orders
- **GIVEN** a developer message in the owner's transcript 2 hours ago and a baton whose «Developer's open orders» says «none»
- **WHEN** `baton --lint` runs
- **THEN** it exits 1 with a `BATON unquoted-order` line

#### Scenario: Stale registry
- **GIVEN** a registry last rewritten 45 minutes ago
- **WHEN** the lint runs with the default 30
- **THEN** it exits 1 with `BATON registry-stale`

### Requirement: Applying a recycle leaves a marker and logs
On success, `recycle --apply --session S --target T` SHALL:
- write `recycle/<T>.json` with `applied_at`, `role`, `trigger`, `ctx_before`, the CLI session id and transcript path
  before the clear, and, for a supervisor, `baton_path` and `baton_sha`;
- leave the lock's `skill_seen` unchanged;
- append one line to `recycle.log` and one to the lock's history file;
- print `APPLIED <T>` and the exact clear call (`"self"` when T = S).

It SHALL write nothing when it refuses.

#### Scenario: Apply leaves the skill proof alone
- **GIVEN** a runnable supervisor with `skill_seen` set
- **WHEN** `--apply --target self` succeeds
- **THEN** the lock's `skill_seen` is unchanged and the marker holds the baton's sha256

#### Scenario: A self-clear is only queued
- **WHEN** the owner runs `recycle --done self --result cleared`
- **THEN** it is refused (7): a self-clear is recorded as `queued`, and `cleared_at` comes only from observing the clear

#### Scenario: App answer recorded
- **WHEN** `recycle --done <T> --result declined --why "remote control"` runs
- **THEN** the marker keeps `declined_at`, B10 holds for `declined_wait_min`, and `applied_at` no longer counts as fresh

### Requirement: The applying turn ends without being reopened
The owner's first Stop after `applied_at` SHALL return no block of any kind and SHALL log one `recycle-exempt` line,
only if no user record (typed message or answered dialog) follows `applied_at` and the marker is not `declined` or
`error`. Later Stops SHALL get the normal gates. A user record after `applied_at` with no `cleared_at` SHALL mark the
recycle `not-cleared` at once, lift B11 and re-evaluate B2 and B3.

#### Scenario: Guard entry with a recycle applied
- **GIVEN** an owner that entered guard (the report block would fire), applied a recycle and queued its self-clear
- **WHEN** its Stop hook runs before the clear
- **THEN** it returns no block and `hook.log` has one `recycle-exempt` line

#### Scenario: Only one Stop is exempt
- **GIVEN** an applied marker whose first Stop was already exempt, and no clear observed
- **WHEN** the owner's Stop hook runs again
- **THEN** the usual blocks apply, the missing-watcher block included

#### Scenario: The developer writes during the recycle
- **GIVEN** an applied marker, a developer message in the transcript after `applied_at`, and no clear observed
- **WHEN** the owner's Stop hook runs
- **THEN** the developer block fires as today, and the marker is `not-cleared`


### Requirement: A clear counts only when observed, and the fresh context must prove the skill
`cleared_at` SHALL be set only when the SessionStart hook sees `source: "clear"` with a fresh marker, or the detector sees
a new transcript or CLI id for the session, never from the session's own report. After `cleared_at`, the Stop gate's
skill check SHALL treat a `skill_seen` older than `cleared_at` as missing.

#### Scenario: The fresh context must prove the skill
- **GIVEN** `skill_seen` at 10:00, a clear observed at 10:05 and no `beat --skill-seen` since
- **WHEN** the fresh context ends a turn
- **THEN** the Stop gate blocks it with today's «load the skill» text

### Requirement: The SessionStart hook gives a recycled supervisor its pick-up text [HYPOTHESIS: task 0.3]
On `source: "clear"` with the option on and a fresh marker (applied less than `pickup_deadline_min` ago, not picked up)
for the lock owner, the hook SHALL return the pick-up order of `design.md` D9 with the baton path and the lock. On
`clear` without a fresh marker, and on `compact`, `startup` and `resume`, it SHALL return today's text.

#### Scenario: Owner after a recycle
- **GIVEN** the option on and a fresh marker for the owner
- **WHEN** SessionStart fires with `source: "clear"`
- **THEN** the context names the baton path and says, in order: invoke the skill, `beat --skill-seen`, read the baton,
  read the registry state sections, run the baton's checks, re-arm the watcher, `recycle --picked-up`

#### Scenario: The developer's own clear
- **GIVEN** the option on and no marker
- **WHEN** SessionStart fires with `source: "clear"` for the owner
- **THEN** the context is today's «new process» text


### Requirement: The SessionStart hook gives a recycled helper its role text [HYPOTHESIS: task 0.3]
On `source: "clear"` with a fresh marker for a lock's questions or closing session, the hook SHALL return its role text:
who it is and for which lock, where its state lives, and the file and section of the supervision skill that hold its
brief, to be read first. For the closing session it SHALL also say to re-arm `supervisor-lock wait-closer`.

#### Scenario: Questions session after a recycle
- **GIVEN** a fresh marker for the lock's `mailbox`
- **WHEN** SessionStart fires with `source: "clear"` for it
- **THEN** the context says it is the questions session of that lock, that its state is the ask queue, and which
  reference section holds its brief, and nothing else of the supervisor's order

#### Scenario: Closing session after a recycle
- **GIVEN** a fresh marker for the lock's `closer`
- **WHEN** SessionStart fires with `source: "clear"` for it
- **THEN** the context names the closing session's brief in the supervision skill and the `wait-closer` command to re-arm

### Requirement: A cleared supervisor is woken by its own watcher [HYPOTHESIS: task 0.2]
In branch A of `design.md` D9, `wait --owner <id> --after-recycle` SHALL exit with `PICKUP <id>` within one poll after
the session's transcript or CLI id changes, and its exit SHALL start the fresh context's first turn within
`pickup_deadline_min` of the clear, without anyone typing.

#### Scenario: Watcher sees the clear
- **GIVEN** branch A, and an owner that applied a recycle and armed `wait --owner <id> --after-recycle`
- **WHEN** the session's transcript path changes after the clear
- **THEN** the watcher exits with `PICKUP <id>` at its next poll


### Requirement: A cleared supervisor is woken by the scheduled task
In branch B of `design.md` D9, the applying turn SHALL end under the single exempt Stop, and `revive --json` SHALL list a
target with `reason: "recycled"` for every owner with a fresh marker, a cleared transcript and no assistant turn since
the clear. The target's message SHALL carry the revive marker and the pick-up order.

#### Scenario: Branch B wake
- **GIVEN** a lock owner with a marker applied 3 minutes ago, a new transcript with no assistant record, and no process
  waiting
- **WHEN** `revive --json` runs
- **THEN** it lists `{reason: "recycled", session_id: <owner>}` with the pick-up text

#### Scenario: Already picked up
- **GIVEN** the same owner after `recycle --picked-up`
- **WHEN** `revive --json` runs
- **THEN** no `recycled` target is listed for it

### Requirement: The pick-up is confirmed and a failed pick-up falls back
`recycle --picked-up --session S` SHALL refuse (7) without a fresh marker. Otherwise it SHALL record `picked_up_at` and
the first context after the clear. When no pick-up is confirmed within `pickup_deadline_min`:
- the detector SHALL report `PICKUP-FAILED <id>`;
- B11 SHALL hold;
- the marker SHALL keep the old transcript path.

The skill reference SHALL tell the session to follow today's re-entry path, and to search the old transcript only with a
bounded search, never reading it whole.

#### Scenario: Deadline passed
- **GIVEN** a marker applied 25 minutes ago with `cleared_at` set (a new transcript exists), no `picked_up_at`, and
  `pickup_deadline_min` 20
- **WHEN** the detector runs
- **THEN** it prints `PICKUP-FAILED <id>` and reports no new recycle for that session

#### Scenario: Clear dropped by the app
- **GIVEN** a marker applied 2 minutes ago, no `cleared_at`, the same transcript and CLI id as before the clear, and a
  developer message after `applied_at`
- **WHEN** the detector runs (it does not wait for `pickup_deadline_min`)
- **THEN** it marks the recycle `not-cleared`, lifts B11 and re-evaluates (now held by B2 or B3)

### Requirement: Helpers are cleared by the supervisor without a baton [HYPOTHESIS: task 0.6 for the questions session]
With `questions` or `closer` in `roles`, a due and runnable helper SHALL be reported to the supervisor, which clears it
after `--apply --target <helper>`. No baton SHALL be required. A refusal SHALL be recorded with `--done … declined`. If
task 0.6 selects branch «message», the supervisor sends the helper the recycle text instead and the helper clears itself
at its turn end.

#### Scenario: Idle closing session cleared
- **GIVEN** a due, runnable closing session started by the supervisor
- **WHEN** the supervisor applies and clears it
- **THEN** the marker exists without `baton_path`, and the next notice to the closing session gets the closer role text
  from the hook

### Requirement: Children are recycled only when enabled, at a verified boundary
With `child` in `roles`, a child SHALL be runnable only if all of these hold:
- the supervisor started it;
- it is idle;
- its worktree has no uncommitted change;
- its branch has no unpushed commit when the project has a remote;
- the check of its last micro-task is recorded as passed in the registry;
- none of B1–B13 holds.

After the clear, the supervisor SHALL send it the brief again with the tasks still open in `tasks.md`. Without `child` in
`roles`, children SHALL never be due.

#### Scenario: Dirty worktree
- **GIVEN** `child` enabled and a due child with an uncommitted file
- **WHEN** `--apply --target <child>` runs
- **THEN** it exits 7 with `held=dirty-worktree`

### Requirement: Recycles are signalled by beat and wait
`beat` SHALL print on stderr one `RECYCLE <id> <role> <trigger> runnable` line per runnable recycle of its lock. `wait`,
in a cycle and in guard, SHALL exit with a `RECYCLE` line once per session and trigger episode. `beat`, `wait` and the
Stop gate SHALL evaluate T1 and T3–T6 only; T2 needs `recycle --usage-pct`.

#### Scenario: Guard watcher
- **GIVEN** a supervisor on guard whose closing session becomes due by T1
- **WHEN** its `wait --guard` polls
- **THEN** it exits with `RECYCLE <closer> closer T1 …` once, and not again for the same idle stretch


### Requirement: The Stop gate and the scheduled task enforce a runnable recycle
The owner's Stop gate SHALL block the turn end while a recycle of its lock is runnable, at most `stop_blocks_max` times per
session and trigger episode, naming the session, the trigger and the commands to run. The scheduled task SHALL deliver
`recycled` targets as it delivers the other reasons.

#### Scenario: Gate limit
- **GIVEN** a runnable recycle of the questions session and `stop_blocks_max` 2
- **WHEN** the owner ends three turns in a row without acting on it
- **THEN** the first two are blocked and the third passes, with a line in `hook.log`

### Requirement: Recycles are measured
`recycle --report --json` SHALL list each recycle of the last `--days` days (default 7) with:
- its role and trigger;
- `ctx_before`;
- the first context after the clear;
- the mean context of the next 20 main-chain calls;
- the time to pick-up.

It SHALL read only markers, logs and transcripts.

#### Scenario: One recycle
- **GIVEN** a picked-up marker with `ctx_before` 250 000 and 20 later calls averaging 110 000
- **WHEN** `recycle --report --json` runs
- **THEN** the entry shows `ctx_before: 250000`, `ctx_mean_after: 110000` and the pick-up delay

### Requirement: The usage rule large-context points to recycling
The default proposal text of the usage-watch rules `large-context` and `large-context-group` SHALL propose recycling the
session (clearing it with a baton) before compacting, and SHALL name no command of another module.

#### Scenario: Default text
- **WHEN** usage-watch emits a `large-context` finding with the shipped config
- **THEN** its proposal mentions recycling and does not contain `supervisor-lock`
