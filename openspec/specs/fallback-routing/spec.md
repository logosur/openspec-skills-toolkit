# fallback-routing Specification

## Purpose

TBD - created by archiving change kimi-fallback. Update Purpose after archive.

## Requirements

### Requirement: Automated prompts to desktop sessions are held

In `fallback` mode, the `UserPromptSubmit` branch of `fallback-gate` SHALL block, with `decision: block` and a reason
naming the mode, every prompt of a desktop session that is not typed by the developer (the same test as a project
pause: origin kind other than human, or a known automated prefix) and every prompt starting with a prefix in config
`held_prompt_prefixes`, and SHALL append the session id, time and first 240 characters to the episode's held journal.

#### Scenario: Task notification

- **GIVEN** mode `fallback` and a desktop session's prompt starting with `<task-notification`
- **WHEN** the hook runs
- **THEN** it blocks the prompt and the journal has the session and first words

#### Scenario: App task by prefix

- **GIVEN** `held_prompt_prefixes` with the first words of an app task and a prompt of human origin starting with them
- **WHEN** the hook runs in `fallback` mode
- **THEN** it blocks the prompt

#### Scenario: Anthropic mode

- **GIVEN** mode `anthropic`
- **WHEN** the hook runs on any prompt
- **THEN** it prints nothing

### Requirement: Some automated prompts pass the hold

The hold SHALL let through, once per session per episode, a prompt carrying the watcher's `FALLBACK` or `FALLBACK_END`
marker only when its episode number equals the current episode; always a prompt carrying the account-switch marker; and
never hold a process with `CLAUDE_FALLBACK_RUN=1`.

#### Scenario: Account switch resume

- **GIVEN** mode `fallback` and a prompt starting with the account-switch marker
- **WHEN** the hook runs
- **THEN** it passes

#### Scenario: The watcher's fallback signal passes once

- **GIVEN** a task notification carrying `FALLBACK 7` for session S, twice in episode 7
- **WHEN** the hook runs for each
- **THEN** the first passes and the second is blocked

### Requirement: Typed prompts pass with a note

A prompt typed by the developer in `fallback` mode SHALL pass with additional context saying that the plan is nearly
spent, that the turn should stay short and put work in Kimi runs, and that subagents and new sessions are not used;
it SHALL start a new tool-call budget for that session.

#### Scenario: Developer writes

- **GIVEN** mode `fallback` and a prompt of human origin
- **WHEN** the hook runs
- **THEN** it prints context with the mode and does not block

### Requirement: Subagents and new sessions are denied in desktop sessions

In `fallback` mode, the `PreToolUse` branch SHALL deny `Agent`, `Task`, `mcp__ccd_session__start_session`,
`mcp__ccd_session__spawn_task` and `mcp__ccd_session__hand_off_to_session` in a process without `CLAUDE_FALLBACK_RUN=1`,
with a reason that gives the `fallback-mode run add` command to use instead. Inside a Kimi process these tools SHALL not
be denied by this gate.

#### Scenario: Agent from a desktop session

- **GIVEN** mode `fallback` and an `Agent` call from a process without the marker
- **WHEN** the hook runs
- **THEN** it denies with the run command in the reason

#### Scenario: Agent inside a Kimi run

- **GIVEN** mode `fallback` and an `Agent` call with `CLAUDE_FALLBACK_RUN=1`
- **WHEN** the hook runs
- **THEN** it prints nothing

#### Scenario: Forced for one session

- **GIVEN** `force on --for 5m --session S`
- **WHEN** session T calls `Agent`
- **THEN** the gate prints nothing for T

### Requirement: A session mid-turn is told once

In `fallback` mode, the first `PreToolUse` call of a desktop session in an episode SHALL be denied once with the notice
(put remaining work in runs, end the turn). Per-session counters SHALL live under the state directory and reset with the
episode.

#### Scenario: First call after the flip

- **GIVEN** mode `fallback` episode 3 and session S that has made no call in episode 3
- **WHEN** S calls `Read`
- **THEN** the call is denied with the notice, and S's next `Read` passes

### Requirement: The hand-off turn is capped

After the notice, a desktop session SHALL get `handoff_max_calls` (default 25) tool calls per budget; past it every tool
SHALL be denied with "end the turn" except exact `Bash` commands whose executable resolves to the installed
`fallback-mode` or `supervisor-lock`, with no shell metacharacters or interpreter wrapper, plus `mcp__ccd_turn__*` and
`mcp__ccd_session_mgmt__stop_session`.

#### Scenario: Budget spent

- **GIVEN** S has made 25 calls after the notice
- **WHEN** S calls `Edit`
- **THEN** it is denied with "end the turn", while `Bash` with `fallback-mode run add …` passes

#### Scenario: Substitution past the budget

- **GIVEN** S has spent its budget
- **WHEN** S runs ``fallback-mode status `printf synthetic` `` or `python3 /tmp/fallback-mode`
- **THEN** both are denied; only the exact installed `fallback-mode status` form passes

#### Scenario: Watcher re-armed past the budget

- **GIVEN** S has spent its budget
- **WHEN** S runs `supervisor-lock wait --owner S --timeout 600` as a background `Bash` command
- **THEN** the call passes

### Requirement: An operation half done is never cut

The notice and the cap SHALL NOT apply to a desktop session whose working tree has a merge, rebase or cherry-pick in
progress, or that holds a lock file named in `deploy_lock_paths` (held, per `/proc/locks`, by a process whose ancestors
include the session's CLI process). Once the operation ends, the next call SHALL get the notice and the cap.

#### Scenario: Rebase in progress

- **GIVEN** mode `fallback`, session S past its budget, and S's working tree with a rebase in progress
- **WHEN** S calls `Bash` with `git rebase --continue`
- **THEN** the call passes

#### Scenario: Deploy lock held by the session

- **GIVEN** mode `fallback`, a lock in `deploy_lock_paths` held by a child process of S's CLI process
- **WHEN** S calls `Bash` for the outside check of its deploy
- **THEN** the call passes, and after the lock is released S's next call is denied with "end the turn"

### Requirement: Turns can end in fallback mode

In `fallback` mode, the supervision Stop hook (`supervisor-stop-gate` and its `lib/supervisor/hook.py`) and
`handoff-guard` SHALL let a desktop session end its turn, as the Stop branch does for a paused project; the report
clock, the watchdog, `supervisor-lock revive`, the closer's wake and the backlog SHALL behave as for a paused project.
The watcher SHALL behave as its own requirement says.

#### Scenario: Supervisor past its budget ends the turn

- **GIVEN** mode `fallback` and a supervisor that has spent its budget, with a supervision lock that would otherwise
  block its Stop for pending work
- **WHEN** the Stop hooks run
- **THEN** neither blocks, and nothing re-prompts the supervisor

#### Scenario: Revive in fallback mode

- **GIVEN** mode `fallback` and a supervisor whose process died
- **WHEN** `supervisor-lock revive --json` runs
- **THEN** its `targets` list is empty and a note names the fallback mode

### Requirement: The supervisor's watcher signals the episode and holds in between

When `fallback-mode` is installed, `supervisor-lock wait` SHALL emit `FALLBACK <episode>` once per episode when the mode
becomes `fallback`, then hold every other event without timing out while the mode stays `fallback` (as during a project
pause), and emit `FALLBACK_END <episode>` with the ids and outcomes of the project's finished and pending runs and the
sessions in the held journal when the mode returns to `anthropic`. Without `fallback-mode` it SHALL behave as today.

#### Scenario: Episode seen by a waiting supervisor

- **GIVEN** a supervisor waiting and the mode flipping to `fallback` episode 4
- **WHEN** the watcher polls
- **THEN** it prints `FALLBACK 4` and returns; the next wait holds a `NEW` event until the mode ends

#### Scenario: End of episode

- **GIVEN** a waiting supervisor in episode 4 with one finished run of its project
- **WHEN** the mode returns to `anthropic`
- **THEN** the watcher prints `FALLBACK_END 4` with that run's id and outcome

### Requirement: The watcher treats stale state as unknown

After announcing an episode, stale, missing or corrupt state SHALL NOT emit `FALLBACK_END`. The watcher SHALL keep the
episode marker and hold; if fresh fallback state returns for the same episode it SHALL NOT emit a second `FALLBACK`.
Only fresh anthropic state ends the announced episode.

#### Scenario: Stale then fresh again

- **GIVEN** the watcher already emitted `FALLBACK 4`
- **WHEN** episode 4 becomes stale, then fresh fallback again, then freshly anthropic
- **THEN** there is no end at the stale reading, no duplicate start at recovery, and exactly one `FALLBACK_END 4` at the
  real end

### Requirement: Routines run on the fallback model or wait

In `fallback` mode (not a session-scoped force), `routines` SHALL run a routine through `claude-fallback` with the same
arguments and without `CLAUDE_CODE_OAUTH_TOKEN`, unless the routine sets `chrome`, allows a claude.ai connector tool
(`mcp__claude_ai_*`), or sets `fallback: wait`; such a routine SHALL be recorded as `waiting_fallback` and run at the
first tick after the mode ends. A run on the fallback model SHALL say so in its report. `fallback: kimi` SHALL force the
launcher.

#### Scenario: Plain routine

- **GIVEN** mode `fallback` and a routine with only Bash and Read permissions
- **WHEN** it is due
- **THEN** it runs through the launcher and its environment has no OAuth token

#### Scenario: Forced routine during a plan outage

- **GIVEN** anthropic mode, a due `fallback: kimi` routine, and a usage pause, unreachable plan API or failed login check
- **WHEN** the scheduled tick runs
- **THEN** it starts one unit for the forced routine without a plan precheck; an ordinary plan routine in the same tick
  stays due

#### Scenario: Routine that needs a connector

- **GIVEN** mode `fallback` and a routine allowing a claude.ai mail connector tool
- **WHEN** it is due
- **THEN** it does not run, is `waiting_fallback`, and runs after the mode ends

### Requirement: Nudges and cloud suites stay off the plan

In `fallback` mode (not a session-scoped force), `session-nudge stuck --send` SHALL send nothing and print `HELD
fallback` for each candidate, and `cloud-tests check` and `request` SHALL answer `LOCAL fallback mode` with exit 3.

#### Scenario: Cloud request

- **GIVEN** mode `fallback`
- **WHEN** `cloud-tests request --suite unit` runs
- **THEN** it exits 3 with `LOCAL fallback mode` and launches nothing

### Requirement: An account switch forces a fresh decision

`account-switch on-switch` SHALL run `fallback-mode tick --fresh` when that script exists, before it arms the resume.

#### Scenario: Switch while in fallback

- **GIVEN** mode `fallback` and a stub `fallback-mode` that records its calls
- **WHEN** `account-switch on-switch` runs in the test HOME
- **THEN** the stub was called with `tick --fresh`
