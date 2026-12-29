# Spec Delta — session-recycling

## Purpose

Defines when a session of a supervision (supervisor, questions session, closing session and, optionally, a child the
supervisor started) is recycled. It also defines how: the app clears the session's conversation, and the fresh context
picks up the work from the registry and a baton. All of it applies so that no session carries an old context through a
foreseeable cold wake. Key names and defaults are in `design.md` D12; triggers T1–T7 in D3; blockers B1–B13 in D5.
Requirements marked **[HYPOTHESIS: task 0.n]** hold only once that task has passed; the task says what changes if it
fails.

## ADDED Requirements

### Requirement: Off restores today's behaviour
With `recycle.enabled` not exactly `true`, or the `supervision` piece unreadable, no part of this capability SHALL act.
`supervisor-lock recycle` SHALL print `RECYCLE-OFF` and exit 0; `--apply`, `--picked-up`, `--wake-text` and `baton --lint`
SHALL exit 7 and write nothing. With the option off, no `RECYCLE`, `RECYCLE-ROLE`, `RECYCLE-EXPIRED` or `PICKUP` line, Stop
block, `recycled` revive target or new SessionStart text SHALL appear, even with a recycle marker on disk.

#### Scenario: A marker on disk with the option off
- **GIVEN** `recycle.enabled` false and a fresh marker `recycle/<id>.json` for the lock owner
- **WHEN** the SessionStart hook runs with `source: "clear"` for that session
- **THEN** its additional context equals today's «new process» text, word for word

### Requirement: The JSON output of `recycle` says whether the option is on and names the ceiling
With the option off, `recycle --json` SHALL print `RECYCLE-OFF` on stderr and a document with `enabled` false, `off`
`RECYCLE-OFF`, the `max_context_tokens` in force and an empty `sessions`. With the option on, the document SHALL carry
`enabled` true, `lock`, `max_context_tokens` and `sessions`, and every row its own `max_context_tokens`.

#### Scenario: Wrong type
- **GIVEN** `recycle.enabled` is the string `"yes"`
- **WHEN** `supervisor-lock recycle --json` runs
- **THEN** it prints `RECYCLE-OFF` on stderr, exits 0, and its document says `enabled` false and the `max_context_tokens` in force

#### Scenario: The ceiling with the option on
- **GIVEN** `max_context_tokens` 150000 and the option on
- **WHEN** `supervisor-lock recycle --json` runs
- **THEN** the document says `enabled` true and `max_context_tokens` 150000 at its top

### Requirement: Context size and compactions are read from the session's transcript
The detector SHALL take a session's context as `input_tokens + cache_creation_input_tokens + cache_read_input_tokens` of
the newest main-chain assistant record in its transcript tail. It SHALL count a compaction as a record with
`isCompactSummary` true, and SHALL take the context right after a compaction from the first assistant record after it.

#### Scenario: Context after a compaction
- **GIVEN** a transcript with an assistant record of 287 000 context, a compact summary, then an assistant record of
  165 000
- **WHEN** the detector reads it
- **THEN** the context now is 165 000, the post-compaction context is 165 000, and compactions since start is 1

### Requirement: A transcript that cannot be read is never due
A transcript the detector cannot read, or a scan over its time budget, SHALL make the session «not due», never due, and its
row SHALL say why in `no_data`.

#### Scenario: Unreadable transcript
- **GIVEN** a lock owner whose transcript path does not exist
- **WHEN** `recycle --json` runs
- **THEN** that session is not reported as due, its `no_data` is `no-transcript`, and the exit code is 0

### Requirement: A transcript is read from its end, within a byte cap
A read SHALL never scan a transcript from byte 0 when it is bigger than 4 MB: a cold read takes the last 4 MB, and the
next read of any process takes only what was appended since (a cache on disk). The Stop hook's recycle block SHALL read no
transcript but its own session's.

#### Scenario: A 300 MB transcript
- **GIVEN** a session whose transcript is 300 MB and was never read before
- **WHEN** the detector reads it
- **THEN** it takes under 0.5 s, reads under 8 MB, and gives the context of the newest assistant record

#### Scenario: Twelve sessions at the Stop hook
- **GIVEN** a lock with twelve sessions of 300 MB transcripts each
- **WHEN** the supervisor's Stop hook evaluates its recycle block
- **THEN** it opens only the supervisor's own transcript and takes under 1 s

### Requirement: A recycle is due only when a trigger fired and the saving reaches the role's minimum
A session SHALL be reported due when at least one enabled trigger of T1–T7 fired in its current episode **and**
`ctx_now − fresh ≥ min_saving_tokens[role]`. `fresh` is the context the session held once it had reloaded after its last
recycle (a supervisor: at `--picked-up`; a helper: at the end of the first turn of the conversation that replaced the
cleared one), and `fresh_base_tokens + pickup_tokens[role]` while there is no such measurement. A recycle whose clear is on
record (`cleared_at` or `picked_up_at`) SHALL be measured even when its marker is later marked `declined` or `error`; one
with no clear on record that was declined, errored, dropped or expired SHALL NOT. A role not listed in `recycle.roles`
SHALL never be due.

Scenarios that name the **reference estimate** set `fresh_base_tokens` 97 000 and `pickup_tokens` 20 000 (supervisor)
or 3 000 (helpers). The shipped defaults are calibrated to the measured reload (design D16) and move those sizes up.

#### Scenario: A later signal is declined on the marker of a recycle that happened
- **GIVEN** a helper that was cleared and given its role text, and whose marker was then marked `declined`
- **WHEN** the detector runs
- **THEN** its saving is measured against what it held once reloaded

#### Scenario: A helper back at its reloaded context
- **GIVEN** the defaults and a questions session that was recycled at 182 000 tokens and held 155 000 once reloaded
- **WHEN** it is idle for 61 minutes at 155 000 tokens
- **THEN** it is not due (saving 0), and at 190 000 it is (saving 35 000 ≥ 30 000)

#### Scenario: Guard entry of a large supervisor (T1)
- **GIVEN** the reference estimate, a supervisor at 170 000 tokens, nothing in flight, and `beat --phase guardia` just accepted
- **WHEN** `recycle --session <owner> --json` runs
- **THEN** it reports `RECYCLE <owner> supervisor T1 ctx=170000 saving=53000 runnable` and exits 1

#### Scenario: Below the minimum
- **GIVEN** the reference estimate and a supervisor at 140 000 tokens entering guard
- **WHEN** the detector runs
- **THEN** nothing is due (saving 23 000 < 40 000) and the exit code is 0

#### Scenario: A short wait inside the cache lifetime is not T1
- **GIVEN** `cache_ttl_min` 60, `max_context_tokens` 0 (T7 off) and a supervisor at 250 000 about to arm `wait --timeout 600`
- **WHEN** `recycle --wait-timeout 600` runs
- **THEN** T1 does not fire for that wait, and with `--wait-timeout 4000` it does

#### Scenario: Idle helper (T1)
- **GIVEN** the reference estimate and a questions session at 140 000 tokens, idle for 61 minutes, with no dialog open and no queue
  item asked to it
- **WHEN** the detector runs for its lock
- **THEN** it reports `RECYCLE <questions id> questions T1 … runnable` (saving 40 000 ≥ 30 000)

#### Scenario: Rotation ahead (T2)
- **GIVEN** the reference estimate and the supervisor runs `recycle --usage-pct 92`
- **WHEN** the detector runs on a lock whose closing session is at 135 000 and idle
- **THEN** the closing session is due by T2 even though it has been idle only 5 minutes

#### Scenario: T2 is never evaluated without a usage reading
- **GIVEN** the defaults, no `--usage-pct`, and no usage reading in the supervision package (task 0.7 found none)
- **WHEN** `beat`, `wait` or the Stop hook evaluate recycles
- **THEN** no line or block names T2

#### Scenario: Compactions backstop (T4) and big after compaction (T5)
- **GIVEN** a busy-then-idle supervisor with 2 compactions since start and 155 000 right after the last one
- **WHEN** the detector runs at a safe point
- **THEN** both T4 and T5 have fired and the report names the first in the order T1, T2, T3, T4, T5, T6, T7

#### Scenario: Role not enabled
- **GIVEN** `roles` is `["supervisor"]` and an idle closing session at 290 000
- **WHEN** the detector runs
- **THEN** the closing session is not reported

#### Scenario: Age off by default
- **GIVEN** the defaults and a supervisor alive for eight days at 120 000
- **WHEN** the detector runs
- **THEN** nothing is due

### Requirement: The context ceiling makes a recycle due by size alone (T7)
`recycle.max_context_tokens` (default 200 000) SHALL make a session due when its context now is at or above that value and
the role's minimum saving is reached, without the session being idle. T7 SHALL fire once per crossing from below, and
`recycle`, `beat`, `wait` and the Stop gate SHALL evaluate it under the same blockers as the other triggers. The value 0
SHALL turn it off; any other invalid value SHALL keep 200 000.

#### Scenario: Below the ceiling
- **GIVEN** the defaults and a supervisor at 199 999 tokens, with no other trigger fired
- **WHEN** `recycle --json` runs
- **THEN** it is not due, exit 0, and its row reads `tokens_to_ceiling` 1

#### Scenario: Exactly at the ceiling
- **GIVEN** the reference estimate and a supervisor at 200 000 tokens that is busy in its own turn
- **WHEN** `recycle --session <owner> --json` runs
- **THEN** it reports `RECYCLE <owner> supervisor T7 ctx=200000 saving=83000 runnable` and exits 1

#### Scenario: Above the ceiling with a blocker
- **GIVEN** a supervisor at 260 000 tokens and a merge in progress in the project
- **WHEN** the detector runs
- **THEN** it reports `held=B4` and exits 10, and `--apply` exits 7

#### Scenario: Ceiling off
- **GIVEN** `max_context_tokens` 0 and a supervisor at 400 000 tokens with no other trigger fired
- **WHEN** the detector runs
- **THEN** nothing is due, exit 0, and the row reads `max_context_tokens` 0 and `tokens_to_ceiling` null

#### Scenario: Invalid ceiling
- **GIVEN** `max_context_tokens` is `"big"`, `-5`, `null` or `true`
- **WHEN** `recycle --json` runs
- **THEN** every case reads `max_context_tokens` 200 000, as with the default

#### Scenario: One episode per crossing
- **GIVEN** a supervisor above the ceiling whose recycle is held by B2
- **WHEN** `wait` evaluates the recycle on each poll
- **THEN** it does not exit: a held recycle is not signalled (`design.md` D14.15)

#### Scenario: The second crossing is signalled again
- **GIVEN** a supervisor above the ceiling with no blocker, whose context then falls below the ceiling after a compaction
  and rises above it again
- **WHEN** `wait` evaluates the recycle on each poll
- **THEN** it exits once with a `RECYCLE … T7` line for the first crossing, not again while it stays above, and once more
  for the second crossing

#### Scenario: The ceiling is answerable with one command
- **GIVEN** a lock with a supervisor at 150 000 and an idle closing session at 120 000
- **WHEN** `recycle --json` runs
- **THEN** each row names its `ctx_now`, the `max_context_tokens` in force, the `tokens_to_ceiling`, the `trigger` that made
  it due (or null) and the first `held` blocker (or null)

### Requirement: A due recycle runs only when no blocker holds
The detector, `--apply` and the hook SHALL evaluate B1–B13 for the target. With any blocker present:
- the detector SHALL report `held=<blocker id>` and exit 10 (if nothing else is runnable);
- `--apply` SHALL exit 7, print the blocker and write nothing.

A blocker SHALL never be bypassed by a flag.

#### Scenario: Started from Remote Control (B13)
- **GIVEN** a due session whose app record has `remoteControlSpawn` without `detachedAt`
- **WHEN** the detector runs
- **THEN** the session is reported `held=B13`

#### Scenario: Remote Control on, or steered remotely once
- **GIVEN** a due session whose app record has Remote Control on and `steeredByRemoteClient` true, and no
  `remoteControlSpawn` (or a detached one)
- **WHEN** the detector runs
- **THEN** the session is not held by B13

#### Scenario: Paused project (B1)
- **GIVEN** a due supervisor whose project carries a pause marker
- **WHEN** `recycle --apply --target self` runs
- **THEN** it exits 7 with `held=B1` and the lock's `skill_seen` is unchanged

#### Scenario: The developer is writing here (B2)
- **GIVEN** a due supervisor and a genuine developer message in its transcript 2 minutes ago, `fresh_min` 3
- **WHEN** the detector runs
- **THEN** the session is reported `held=B2`

#### Scenario: Presence older than `fresh_min` does not hold B2
- **GIVEN** a due supervisor whose last developer input is a message answered 4 minutes ago, or a dialog answered an
  hour ago with `dialog_presence_min: no-limit`
- **WHEN** the detector runs
- **THEN** the session is not held by B2 (an unanswered message of any age is still B3)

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

#### Scenario: Not a session of this lock (B12)
- **GIVEN** a session of another project, and a child whose app record shows the developer started it (`roles` containing `child`)
- **WHEN** the supervisor runs `--apply --target <that session>` for each
- **THEN** each exits 7 with `held=B12`

#### Scenario: The busy owner may recycle itself (B7)
- **GIVEN** a due owner whose census status is busy because it is running the command
- **WHEN** `--apply --session <owner> --target self` runs
- **THEN** B7 does not hold, and for any other target a busy status holds it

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
On success, `recycle --apply --session S --target T` SHALL write the marker `recycle/<T>.json`, leave the lock's
`skill_seen` unchanged, append one line to `recycle.log` and one to the lock's history file, and print `APPLIED <T>`. It
SHALL write nothing when it refuses.

#### Scenario: Marker content
- **GIVEN** a runnable supervisor
- **WHEN** `--apply --target self` succeeds
- **THEN** the marker holds `applied_at`, `role`, `trigger`, `ctx_before`, the CLI session id (`cli_before`) and transcript
  path before the clear, `baton_path` and `baton_sha`, and the output shows the clear call for `"self"`

#### Scenario: A helper is not cleared by the supervisor
- **GIVEN** a runnable closing session
- **WHEN** `--apply --target <closer>` succeeds
- **THEN** the output holds the recycle message to send, which starts with `[reciclar sesión]`, and no clear call (task 0.6)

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
The owner's first Stop after it queued its own clear (`--done … --result queued` after `applied_at`) SHALL return no
block of any kind and SHALL log one `recycle-exempt` line, only within `pickup_deadline_min` of `applied_at`, if no user
record (typed message or answered dialog) follows `applied_at` and the marker is not `declined`, `error` or `expired`. A
Stop before the clear was queued, and every later Stop, SHALL get the normal gates, the missing-watcher block included.

#### Scenario: Guard entry with a recycle applied
- **GIVEN** an owner that entered guard (the report block would fire), applied a recycle and queued its self-clear
- **WHEN** its Stop hook runs before the clear
- **THEN** it returns no block and `hook.log` has one `recycle-exempt` line

#### Scenario: An apply whose clear was never queued
- **GIVEN** an applied marker for the owner and no `--done … --result queued`
- **WHEN** its Stop hook runs
- **THEN** the usual blocks apply, the missing-watcher block included, and nothing is logged as exempt

#### Scenario: Only one Stop is exempt
- **GIVEN** an applied marker whose first Stop was already exempt, and no clear observed
- **WHEN** the owner's Stop hook runs again
- **THEN** the usual blocks apply, the missing-watcher block included

### Requirement: A dropped clear is marked at once
A user record (typed message or answered dialog) after `applied_at` with no `cleared_at` SHALL mark the recycle
`not-cleared` at once, lift B11 and re-evaluate B2 and B3.

#### Scenario: The developer writes during the recycle
- **GIVEN** an applied marker, a developer message in the transcript after `applied_at`, and no clear observed
- **WHEN** the owner's Stop hook runs
- **THEN** the developer block fires as today, and the marker is `not-cleared`

### Requirement: A recycle that never happened fails by itself
A recycle with neither a clear nor a pick-up `pickup_deadline_min` after `applied_at` SHALL fail by itself (`expired_at`):
its trigger episodes re-armed, B11 lifted, `wait` printing `RECYCLE-EXPIRED <id> <role>` once, and `revive` naming a
supervisor of it that has no watcher running. A clear observed later still counts.

#### Scenario: A recycle that never happened fails by itself
- **GIVEN** an applied and queued marker, `pickup_deadline_min` 20, no clear observed and no pick-up 21 minutes later
- **WHEN** the detector, `wait`, the Stop hook and `revive` run
- **THEN** the marker has `expired_at`, the session is due again and not held by B11, `wait` prints
  `RECYCLE-EXPIRED <id> supervisor` once, the Stop hook asks for the watcher, and `revive` names the supervisor with the
  order to re-arm its watcher, until a watcher of it runs


### Requirement: A clear counts only when observed
`cleared_at` SHALL be set only when the app record of the session no longer shows the CLI session id the marker kept
(`cliSessionId` is null or another id), or a SessionStart hook of that session runs under another CLI session id (or sees
`source: "clear"`) with a fresh marker, never from the session's own report and never from the appearance of a new
transcript (it appears only with the first message).

#### Scenario: Observed in the app record only
- **GIVEN** a marker that keeps the CLI session id of the session
- **WHEN** the app record still shows that id, and later shows none or another one
- **THEN** the marker has no `cleared_at` at first and gets it once the record changes

### Requirement: The fresh context must prove the skill
After `cleared_at`, the Stop gate's skill check SHALL treat a `skill_seen` older than `cleared_at` as missing.

#### Scenario: The fresh context must prove the skill
- **GIVEN** `skill_seen` at 10:00, a clear observed at 10:05 and no `beat --skill-seen` since
- **WHEN** the fresh context ends a turn
- **THEN** the Stop gate blocks it with today's «load the skill» text

### Requirement: Every re-entry block after a clear names the baton
While a clear of the owner was observed in the last 24 hours and the pick-up is not confirmed, every Stop block that asks
it to load the skill SHALL also name the baton path and the `recycle --picked-up` command, so that a message of another
session cannot make it skip the baton.

#### Scenario: A re-entry block names the baton
- **GIVEN** a clear of the owner observed 2 minutes ago and no `picked_up_at`
- **WHEN** the Stop hook blocks the owner because it has not read the skill since
- **THEN** the block names the baton path and the `recycle --picked-up` command

### Requirement: The SessionStart hook gives a recycled supervisor its pick-up text
This is an optimisation: the pick-up never depends on it, because the scheduled task delivers the same text. The app
reports `startup` after its clear (task 0.3), so the next requirement is the path it takes. On `source: "clear"` with the option on and a fresh marker (applied less than
`pickup_deadline_min` ago, not picked up) for the lock owner, the hook SHALL return the pick-up order of `design.md` D9
with the baton path and the lock. On `clear` without a fresh marker it SHALL return today's text.

#### Scenario: Owner after a recycle
- **GIVEN** the option on and a fresh marker for the owner
- **WHEN** SessionStart fires with `source: "clear"`
- **THEN** the context names the baton path and says, in order: invoke the skill, `beat --skill-seen`, read the baton,
  read the registry state sections, run the baton's checks, re-arm the watcher, `recycle --picked-up`

#### Scenario: The developer's own clear
- **GIVEN** the option on and no marker
- **WHEN** SessionStart fires with `source: "clear"` for the owner
- **THEN** the context is today's «new process» text

### Requirement: The pick-up text follows an observed clear, whatever starts the process
On `compact`, `startup` and `resume`, while the owner's clear was observed less than `pickup_deadline_min` ago and the
pick-up is not confirmed, the hook SHALL return the same pick-up order (it observes the clear itself when no detector
ran, from the CLI session id it runs under, although the app record still shows the old one). Without an observed clear it SHALL return today's text.

#### Scenario: A new process after the clear
- **GIVEN** the option on and a fresh marker for the owner whose clear was observed 2 minutes ago, with no `picked_up_at`
- **WHEN** SessionStart fires with `source: "startup"` or `source: "resume"` for the owner
- **THEN** the context is the pick-up order with the baton path; after `recycle --picked-up` it is today's «new process» text

#### Scenario: The app record lags behind the clear
- **GIVEN** a fresh marker for the owner and an app record that still shows the CLI session id of the marker
- **WHEN** SessionStart fires with `source: "startup"` under another CLI session id
- **THEN** the context is the pick-up order

#### Scenario: A new process without a clear
- **GIVEN** the option on, a fresh marker for the owner and a process that runs under the CLI session id of the marker
- **WHEN** SessionStart fires with `source: "startup"` for the owner
- **THEN** the context is today's «new process» text


### Requirement: A recycled helper gets its role text
`recycle --wake-text <helper>` SHALL print the role text of a helper with a fresh marker, and the supervisor SHALL start its
next message to that helper with it. The SessionStart hook SHALL return the same text when it fires on a clear with a
fresh marker, and on any other source while the helper's role text is due. It SHALL find the helper by the CLI's own
session file (`sessionId` and `hostSessionId`), because the app record gets the new CLI session id only later. A subagent
SHALL get nothing.

#### Scenario: Questions session after a recycle
- **GIVEN** a fresh marker for the lock's `mailbox`
- **WHEN** `recycle --wake-text <mailbox>` runs (or SessionStart fires with `source: "clear"` for it)
- **THEN** the text says it is the questions session of that lock, that its state is the ask queue, and which
  reference section holds its brief, and nothing else of the supervisor's order

#### Scenario: Closing session after a recycle
- **GIVEN** a fresh marker for the lock's `closer`
- **WHEN** `recycle --wake-text <closer>` runs (or SessionStart fires with `source: "clear"` for it)
- **THEN** the text names the closing session's brief in the supervision skill and the `wait-closer` command to re-arm,
  and, with `remote_control_always` on, Remote Control to switch on again

#### Scenario: A helper whose app record does not name the new process yet
- **GIVEN** a fresh marker for the lock's `closer`, an app record with no or the old CLI session id, and a CLI session file
  with the new id and the closer's app id
- **WHEN** SessionStart fires with `source: "startup"` under the new id
- **THEN** the context holds the role text

#### Scenario: A helper started again after its clear
- **GIVEN** a helper whose clear was observed and whose role text was not delivered
- **WHEN** SessionStart fires with `source: "startup"` for it
- **THEN** the context holds the role text, and the role text is no longer due

### Requirement: A cleared helper is owed its role text until it is delivered after the clear
The role text SHALL be due from the moment the helper's clear is observed until the text is delivered after that clear:
by `--wake-text`, or by the SessionStart hook, which then marks the marker picked up. A text printed before the clear SHALL
NOT count as delivered (it dies with the old context) and SHALL be printed once more after it.

#### Scenario: A text printed before the clear
- **GIVEN** a fresh marker for a helper whose clear was not observed
- **WHEN** `recycle --wake-text <helper>` runs twice, the clear is observed, and it runs again
- **THEN** the first call prints the text and the second exits 7; after the clear the text is due again, the third call
  prints it and the fourth exits 7

### Requirement: The supervisor is told, and made, to deliver the role text
While the text is due the detector SHALL report `role_text_due` and SHALL NOT report that helper due for a new recycle;
`recycle` SHALL print `ROLE-TEXT <id> <role>` and exit 1; `wait` SHALL print `RECYCLE-ROLE <id> <role>` once per clear;
the owner's Stop gate SHALL block, at most `stop_blocks_max` times per helper and clear, naming `recycle --wake-text
<id>`; and the output of `--apply --target <helper>` SHALL tell the supervisor to start its next message to that helper
with that text.

#### Scenario: A cleared helper whose text was not delivered
- **GIVEN** the option on and a helper whose clear was observed, with no `picked_up_at`
- **WHEN** the detector, `wait`, `--wake-text` and the owner's Stop hook run
- **THEN** the row reads `role_text_due` true and `due` false, `recycle` prints `ROLE-TEXT <id> <role>`, `wait` prints
  `RECYCLE-ROLE <id> <role>` once, the Stop hook blocks naming `recycle --wake-text <id>` until the limit, and once
  `--wake-text` printed the text after the clear none of them asks again

### Requirement: A cleared supervisor is woken by the scheduled task
The applying turn SHALL end under the single exempt Stop, and `revive --json` SHALL list a target with
`reason: "recycled"` for every supervisor whose marker was applied in the last 24 hours, has no `picked_up_at` and whose
app record has no CLI session id (the clear happened and nothing has woken the session). The target's message SHALL carry
the revive marker and the whole pick-up order. A session with a CLI session id, or one already picked up, SHALL NOT be
listed.

#### Scenario: Branch B wake
- **GIVEN** a lock owner with a marker applied 3 minutes ago and an app record whose `cliSessionId` is null
- **WHEN** `revive --json` runs
- **THEN** it lists `{reason: "recycled", session_id: <owner>}` with the pick-up text, and with the option off it lists nothing

#### Scenario: Already woken or picked up
- **GIVEN** the same owner after the wake reached it (`cliSessionId` set), or after `recycle --picked-up`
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
- **GIVEN** a supervisor marker applied 25 minutes ago with `cleared_at` set (its app record no longer shows the old CLI
  id), no `picked_up_at`, and `pickup_deadline_min` 20
- **WHEN** the detector runs
- **THEN** it prints `PICKUP-FAILED <id>` and reports no new recycle for that session

#### Scenario: Clear dropped by the app
- **GIVEN** a marker applied 2 minutes ago, no `cleared_at` (the app record still shows the CLI id of the marker), and a
  developer message after `applied_at`
- **WHEN** the detector runs (it does not wait for `pickup_deadline_min`)
- **THEN** it marks the recycle `not-cleared`, lifts B11 and re-evaluates (now held by B2 or B3)

### Requirement: Helpers clear themselves when the supervisor asks, without a baton
A due and runnable helper (`questions` or `closer` in `roles`) SHALL be reported to the supervisor, which runs
`--apply --target <helper>` and sends the message that command prints; the helper then clears itself, because the app
refuses a parent that clears a detached helper (task 0.6). No baton SHALL be required, and no `PICKUP-FAILED` is reported
for a helper, which may sleep after its clear.

#### Scenario: The helper's first Stop is exempt
- **GIVEN** an applied helper marker and a helper that ran `recycle --done <id> --result queued`
- **WHEN** its first Stop hook runs after `applied_at`
- **THEN** it returns no block, and a refusal of the app is recorded with `--done … declined`

#### Scenario: A helper Stop before the recycle message arrived
- **GIVEN** an applied helper marker and a helper that has not run `--done … --result queued` yet
- **WHEN** its Stop hook runs
- **THEN** it is not exempt, and the exemption stays for the Stop after the queued clear

#### Scenario: Idle closing session cleared
- **GIVEN** a due, runnable closing session started by the supervisor
- **WHEN** the supervisor applies and the closing session clears itself
- **THEN** the marker exists without `baton_path`, no clear call was printed for it, and the next message to the closing
  session starts with the closer role text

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

### Requirement: Remote Control is restored after a clear
A clear leaves Remote Control off and the session with no process (task 0.1). With `remote_control_always` on, `rc` SHALL
NOT list a session as off, and `RCOFF` SHALL NOT name it, between its observed clear and its pick-up (or, for a helper,
for `pickup_deadline_min` after the clear), and the pick-up order SHALL start by switching it on again.

#### Scenario: Off between the clear and the pick-up
- **GIVEN** `remote_control_always` on, a supervisor session reported off for longer than `rc_off_grace_min`, and a marker
  with `cleared_at` set 5 minutes ago and no `picked_up_at`
- **WHEN** `rc.off_rows` of the lock is evaluated
- **THEN** that session is not named; after `pickup_deadline_min` it is named again

### Requirement: Recycles are signalled by beat and wait
`beat` SHALL print on stderr one `RECYCLE <id> <role> <trigger> runnable` line per runnable recycle of its lock. `wait`,
in a cycle and in guard, SHALL exit with a `RECYCLE` line once per session and trigger episode. `beat`, `wait` and the
Stop gate SHALL evaluate T1 and T3–T7 only; T2 needs `recycle --usage-pct`.

#### Scenario: Guard watcher
- **GIVEN** a supervisor on guard whose closing session becomes due by T1
- **WHEN** its `wait --guard` polls
- **THEN** it exits with `RECYCLE <closer> closer T1 …` once, and not again for the same idle stretch


### Requirement: The Stop gate and the scheduled task enforce a runnable recycle
The owner's Stop gate SHALL block the turn end while a recycle of its lock is runnable, at most `stop_blocks_max` times per
session and trigger episode, naming the session, the trigger and the commands to run; for the owner itself, in the order of
`design.md` D7: rewrite the registry's state sections, write the baton and lint it, then `--apply`. The scheduled task SHALL
deliver `recycled` targets as it delivers the other reasons.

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

### Requirement: The recycle order says what a decline is
The order to clear, to the supervisor and to a helper, SHALL say that the clear works with Remote Control on and that only
a refusal of the `clear_session` call by the app is a decline.

#### Scenario: Both orders
- **GIVEN** a due supervisor or helper
- **WHEN** `recycle --apply` prints its order
- **THEN** the order says both
