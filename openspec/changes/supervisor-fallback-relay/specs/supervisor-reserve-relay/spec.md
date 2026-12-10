# Spec Delta — supervisor-reserve-relay

## Purpose

Defines what the supervision watcher tells a supervisor while the reserve mode is on, what the supervisor still does
with it, how it keeps its spend small, and how running supervisors adopt the behaviour. Signals: `FALLBACK` (with its
reading) and `FALLBACK_RUN`, from `supervisor-lock wait --owner`. Text: `reference/modo-reserva.md`,
`reference/vigilancia.md` and `reference/cambios.md` of the supervision skill. The gate that makes the text true is
the one of `reserve-provider-relay`.

## ADDED Requirements

### Requirement: The watcher announces an episode with its reading
The watcher SHALL emit `FALLBACK <episode> five_hour=<%> seven_day=<%> paid=<on|off|unknown> extra=<%|unknown>`
once per episode and per lock, with the figures of the state file, and SHALL keep it among the events that wake a
supervisor on guard.

#### Scenario: The signal carries the reading
- **GIVEN** a fresh state in the reserve mode, episode 4, with `five_hour` 62, `seven_day` 93, paid extra usage on and
  40 % of the extra budget used
- **WHEN** the watcher of a project polls
- **THEN** it prints `FALLBACK 4 five_hour=62% seven_day=93% paid=on extra=40%` and exits

#### Scenario: The reading says nothing of extra usage
- **GIVEN** the same state with an extra-usage summary whose fields are all `null`
- **WHEN** the watcher polls
- **THEN** the line ends in `paid=unknown extra=unknown`

#### Scenario: Once per episode
- **GIVEN** the signal already emitted for episode 4
- **WHEN** a new watcher of the same lock polls in episode 4
- **THEN** it prints no `FALLBACK` line

### Requirement: The watcher announces each reserve run of the project
While an episode is on, the watcher SHALL emit `FALLBACK_RUN <id> <status> [reason]` once per run and episode when a
run of the project's scope ends (`done`, `failed`, `blocked`, `stopped`) or returns to the queue (`pending` with the
reason `credit_refused`). It SHALL read only the run's metadata and result, never its brief, and SHALL deliver a run
that ended between two watchers at the first poll of the next one. `FALLBACK_RUN` SHALL wake a supervisor on guard.

#### Scenario: A run ends
- **GIVEN** an episode on and a run of the project whose status becomes `done`
- **WHEN** the watcher polls
- **THEN** it prints `FALLBACK_RUN <id> done` and exits

#### Scenario: A run is held for credit
- **GIVEN** a run that returned to the queue with the reason `credit_refused`
- **WHEN** the watcher polls
- **THEN** it prints `FALLBACK_RUN <id> pending credit_refused`

#### Scenario: A run of another project
- **GIVEN** a run whose project is not the one supervised
- **WHEN** the watcher polls
- **THEN** it prints nothing for it

#### Scenario: A run that ended while no watcher was armed
- **GIVEN** a run that ended `failed` in the current episode, after the previous watcher exited
- **WHEN** the next watcher polls for the first time
- **THEN** it prints `FALLBACK_RUN <id> failed <reason>`

#### Scenario: Not repeated
- **GIVEN** the signal printed for a run
- **WHEN** a new watcher of the same lock polls
- **THEN** it prints nothing for that run

#### Scenario: No brief is read
- **WHEN** the watcher builds the signal
- **THEN** it opens no file named `brief.md` and no `output.log`

### Requirement: Nothing else wakes a supervisor during an episode, and a paused project is not woken
While the episode is on the watcher SHALL emit no other signal and SHALL exit only for `FALLBACK`, `FALLBACK_RUN`,
`FALLBACK_END`, the notice that the skill changed, or the developer's own input, as it exits only for the first and
the last today. In a paused project it SHALL emit none of the reserve signals.

#### Scenario: A child ends its turn during an episode
- **GIVEN** an episode on and a child session that ends a turn
- **WHEN** the watcher polls
- **THEN** it prints no `TURN` line and keeps waiting

#### Scenario: The episode ends
- **GIVEN** an episode announced
- **WHEN** fresh state ends it
- **THEN** the watcher prints `FALLBACK_END` with the run outcomes and the held sessions, as today

#### Scenario: The skill changes during an episode
- **GIVEN** an episode on, the watcher holding, and a skill change the owner has not reloaded
- **WHEN** the watcher polls
- **THEN** it prints the `SKILL_CHANGED` line and exits

#### Scenario: A paused project
- **GIVEN** the project paused by the developer and an episode starting
- **WHEN** its watcher runs
- **THEN** it prints no `FALLBACK` line and no `FALLBACK_RUN` line

### Requirement: The run signal reaches the supervisor's turn
The prompt gate SHALL let through, once per run id, a prompt that carries `FALLBACK_RUN <id>` of the current episode,
and SHALL set the session's tool budget back to zero for it.

#### Scenario: The background completion of the watcher
- **GIVEN** an episode on, episode 5, and a prompt that starts with a non-human prefix and contains the output
  `FALLBACK_RUN 20990101-000000-abcdef done`
- **WHEN** the prompt gate judges it
- **THEN** it does not block and the session's budget starts from zero; the same prompt again is held

### Requirement: The supervisor hands off in one turn when the episode starts
The skill's reserve reference SHALL tell a supervisor woken by `FALLBACK` to do the hand-off of today in one turn:
one reserve brief per open piece of work with its worktree and its check, busy sessions left alone until their
operation in progress ends, the watcher re-armed.

#### Scenario: The shipped text names the hand-off
- **WHEN** the reserve reference of the installed skill is read
- **THEN** it has one entry for the wake `FALLBACK` with the four steps of the hand-off

#### Scenario: No subagent and no session in the hand-off
- **WHEN** the reserve reference is read
- **THEN** it does not tell the supervisor to launch a subagent or a session for the work it hands off, apart from
  the one marked review per finished run

### Requirement: The supervisor verifies and integrates each finished run during the episode
Woken by `FALLBACK_RUN … done` the reserve reference SHALL tell the supervisor to read the run's result, review
its quarantine ref as data only (`run commits`, the paths to review first, a diff without external programs or
conversions), and only then, in this order, fast-forward the branch, publish it, repeat the check in the cloud when
needed and queue the next brief of the piece, which starts from the published branch; and record.

#### Scenario: The shipped text names the wake of a finished run
- **WHEN** the reserve reference of the installed skill is read
- **THEN** it has one entry for the wake `FALLBACK_RUN` with `done`

#### Scenario: Nothing is integrated without a check
- **WHEN** the reserve reference is read
- **THEN** its entry for a finished run says to review the quarantine as data before the fast-forward, the push,
  the cloud check and the next brief, in that order, and never to check out or mirror-push an unreviewed ref

### Requirement: The supervisor decides on a failed run and records a run held for credit
Woken by `FALLBACK_RUN` with `failed`, `blocked` or `stopped` the reserve reference SHALL tell the supervisor to
read the end of the run's log, decide with what is documented, without the decision panel, and record the provisional
decision. Woken by `FALLBACK_RUN … pending credit_refused` it SHALL tell it to record that the piece waits and do
nothing else.

#### Scenario: The shipped text names the other wakes
- **WHEN** the reserve reference of the installed skill is read
- **THEN** it has one entry for `FALLBACK_RUN` with `failed`, `blocked` or `stopped`, one for
  `pending credit_refused`, and one for `FALLBACK_END`

### Requirement: The supervisor is woken only by the reserve signals and reads little
The skill's reserve reference SHALL state that during an episode the supervisor is woken only by the reserve signals
and the notice of a skill change; that the signal line and `fallback-mode run result --json` carry what the turn
needs, so it reads no transcript; and that it reads the end of a run's log and not the whole of it.

#### Scenario: The shipped text states what a turn reads
- **WHEN** the reserve reference is read
- **THEN** it says that no transcript is read during an episode and that only the end of a run's log is read

### Requirement: The supervisor delegates nothing during an episode
The skill's reserve reference SHALL state that during an episode the supervisor uses no advisor, subagent, session or
message tool apart from the one marked review per finished run; that it decides with the documents and leaves the
decision panel for after the episode; and that it keeps its own model because no piece can change it.

#### Scenario: The shipped text states what a turn does not use
- **WHEN** the reserve reference is read
- **THEN** it has a section on what the supervisor still does and what it does not, with the rules above

### Requirement: A billed turn is said in the supervisor's report
When the `FALLBACK` signal says `paid=on`, the supervisor's status report during the episode SHALL say that paid
extra usage is on and that its turns are billed, with the figures of the signal. The skill's reserve reference SHALL
say so.

#### Scenario: The reference asks for it
- **WHEN** the reserve reference is read
- **THEN** it tells the supervisor to write the paid-extra-usage line of the signal in its report while the episode
  lasts

### Requirement: The reserve reference is generic
The supervision skill and the rule of the reserve mode SHALL name a provider only in an example marked as such,
SHALL NOT state a fixed threshold, and SHALL tell the supervisor to read the threshold from the configuration piece.
The manual procedure for a machine without the module SHALL NOT be in the skill. The core `SKILL.md` SHALL NOT grow.

#### Scenario: No provider name outside an example
- **WHEN** the skill, the rule and the module summary are read
- **THEN** a provider name appears only in a sentence that marks it as an example

#### Scenario: The threshold is not in the text
- **WHEN** the reserve reference is read
- **THEN** it names `threshold_pct_by_window` and `fallback-mode status` and no percentage as its rule

#### Scenario: The core does not grow
- **GIVEN** the size of `SKILL.md` before the change
- **WHEN** the row of the reference table is rewritten
- **THEN** the file is no larger than before

### Requirement: Running supervisors adopt the change from the change log
The skill's change log SHALL have one entry, the newest, that tells a running supervisor to read the reserve
reference again, to stop and re-arm its watcher once so that it runs with the new code, and to do nothing else. The
existing notice of a skill change SHALL be the only channel.

#### Scenario: The entry exists
- **WHEN** the change log is read
- **THEN** its first entry is the one of this change and has the three instructions

#### Scenario: A supervisor in an episode learns the change
- **GIVEN** a supervisor on guard with its watcher holding in an episode
- **WHEN** the skill changes and the watcher is re-armed
- **THEN** the supervisor is woken by the notice of a skill change, reloads and re-arms its watcher

### Requirement: A paused project is not resumed by the change
In a paused project the entry of the change log SHALL say that the supervisor only reloads: it SHALL NOT resume work,
start or write to sessions, or touch routines. No piece SHALL wake a supervisor of a paused project for this change.

#### Scenario: A paused supervisor
- **GIVEN** a paused project whose supervisor receives the notice of a skill change
- **WHEN** it applies the entry
- **THEN** it reloads the skill, marks the skill as seen and re-arms its watcher; the project stays paused and no
  session is started or written to

### Requirement: The signal table and the code agree
`reference/vigilancia.md` SHALL have a row for `FALLBACK_RUN` with its remedy, and its `FALLBACK` row SHALL describe
the new fields. `supervisor-lock skill-lint` SHALL pass on the repository's skill with the new signal.

#### Scenario: The lint passes
- **WHEN** `supervisor-lock skill-lint` runs on the repository's skill
- **THEN** it exits 0, and it fails again when the `FALLBACK_RUN` row is removed from the table
