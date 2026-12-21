## ADDED Requirements

### Requirement: One function decides whether a session is stopped

The system SHALL decide whether a wake resumes a stopped session with one function, `stopped()` in
`lib/supervisor/stopped.py`, used by every waker and by the sender gate, and SHALL return the reasons that hold. A session
in a turn SHALL never be stopped.

#### Scenario: a session in a turn
- **GIVEN** a session whose CLI status is busy
- **THEN** it is not stopped, whatever its other properties

#### Scenario: a recently active session
- **GIVEN** a session with a live process, active 10 minutes ago, not cut, same account, project not paused
- **THEN** it is not stopped

### Requirement: What makes a session stopped

A session not in a turn SHALL be stopped when at least one of these holds: no live process (`no-process`); last
activity older than `stale_after_min` (`idle`); last turn ended on a usage limit (`limit-cut`); an account transition
newer than its last call (`account-changed`); its project paused (`paused`).

#### Scenario: a live session idle for two hours
- **GIVEN** a session with a live process whose last call was 120 minutes ago and `stale_after_min` is 60
- **WHEN** `stopped()` is asked about it
- **THEN** it answers stopped with the reason `idle`

#### Scenario: a session cut by the limit ten minutes ago
- **GIVEN** a session with a live process whose last turn ended on «You've hit your 5-hour limit» 10 minutes ago
- **THEN** it is stopped with the reason `limit-cut`

#### Scenario: a session after an account switch
- **GIVEN** a session whose last call is older than the newest account transition
- **THEN** it is stopped with the reason `account-changed`

### Requirement: The cost of a wake is estimated from the session's own records

`resume-approval estimate --session ID... [--json]` SHALL give, per session, the context of its last main call
(deduplicated by message id), whether the wake writes the cache cold or reads it warm, the tokens and list price of the
first call at the model it will run on, the median of its recent turns, and the sum, and for a batch the total. A
session with no records SHALL be reported as `unknown`, never as zero.

#### Scenario: a cold Opus supervisor
- **GIVEN** a supervisor on `claude-opus-5-5` whose last call had a context of 400 000 tokens, idle for 3 hours
- **THEN** the first call is 400 000 tokens priced as a one-hour cache write at the Opus price, labelled «frío»

#### Scenario: the Sonnet variant
- **WHEN** the estimate is asked with `--model sonnet`
- **THEN** the first call is priced as a cold cache write at the Sonnet price, whatever the cache state

#### Scenario: duplicated records
- **GIVEN** two records with the same message id
- **THEN** the call is counted once

### Requirement: Percent of each limit comes from a calibration, never from a guess

The system SHALL store, at every watchdog tick, the plan reading of the current account per window, and SHALL derive
the list price per percent point of each account and window from pairs of readings in the same window with a rise of at
least two points, as the median of the last `calibration_samples` pairs. A wake's percent of a window SHALL be its price
divided by that figure. A window without enough pairs SHALL be shown as «sin calibrar» with its current use only.

#### Scenario: a calibrated 5-hour window
- **GIVEN** webmaster's 5-hour window calibrated at $0.40 per point
- **WHEN** a batch costs $28 at list price
- **THEN** the dialog shows «5 h: ≈ 70 %» next to the window's current use and reset time

#### Scenario: a plan without a 5-hour window
- **GIVEN** an account whose reading has only weekly windows
- **THEN** only the weekly windows are shown

#### Scenario: paid extra usage near the limit
- **GIVEN** extra usage enabled, the weekly window at 98 % and $0.00 spent of a $40.00 monthly limit
- **WHEN** a batch costs $6.20 at list price
- **THEN** the dialog shows «≈ 6,20 $ de uso extra; gastado 0,00 $ de 40,00 $ este mes» next to the percent

#### Scenario: no calibration yet
- **GIVEN** an account with one reading
- **THEN** each window is shown «sin calibrar» with its current use, and the batch still asks

### Requirement: Only an expensive wake waits for his approval

A wake of a stopped target SHALL be expensive by the four rules of design D4b (tokens of its cold first call,
percent of a calibrated window, the sum of recent cheap wakes, an unknown estimate). Any other wake of a stopped target
SHALL get `GRANT below threshold`, SHALL write nothing pending, and SHALL be logged with its tokens, percent and source.

#### Scenario: a fresh session after the limit
- **GIVEN** a stopped Sonnet session whose last context is 130 000 tokens and no other wake in the last 15 minutes
- **WHEN** a waker asks `admit` for it
- **THEN** it gets `GRANT below threshold`, nothing is pending, and `decisions.log` records 130 000 tokens

#### Scenario: a large session
- **GIVEN** a stopped session whose last context is 240 000 tokens
- **WHEN** a waker asks `admit` for it
- **THEN** it gets `WAIT approval` and joins its project's batch

#### Scenario: an expensive model below the token figure
- **GIVEN** a calibrated 5-hour window and a stopped Opus session of 180 000 tokens whose cold write is 6 % of it
- **THEN** it gets `WAIT approval`

#### Scenario: many small wakes
- **GIVEN** three cold wakes of 130 000 tokens let out below the threshold in the last 10 minutes on the same account
- **WHEN** a fourth stopped session of 130 000 tokens is asked for
- **THEN** it gets `WAIT approval`, and the batch says how many wakes and tokens went out in the last 15 minutes

#### Scenario: a warm session
- **GIVEN** a session that is stopped only because its project is paused and whose cache is warm
- **THEN** its wake never reaches the token figure and adds nothing to the 15-minute sum

#### Scenario: unknown cost
- **GIVEN** a stopped session with no recorded call and no transcript usage
- **THEN** it gets `WAIT approval`

#### Scenario: every wake asks
- **GIVEN** `ask_from_tokens` 0
- **THEN** every stopped target gets `WAIT approval`

### Requirement: Nothing expensive resumes a stopped session without his approval

With `resume-approval.enabled`, every waker SHALL call `resume-approval admit` for each target before delivering, and
SHALL deliver only on `GRANT`. A stopped target whose wake is expensive, without an unspent approval younger than
`approval_valid_min`, SHALL get `WAIT approval` and SHALL be recorded as pending with the waker's text. There SHALL be no
time-out that resumes it.

#### Scenario: a LIMIT nudge after a reset
- **GIVEN** a session of 250 000 tokens cut by the 5-hour limit whose reset has passed
- **WHEN** `session-nudge stuck --send` runs
- **THEN** it does not deliver, the target is pending with source `nudge-limit`, and `nudges.log` says `WAIT approval`

#### Scenario: revive plans four stalled supervisors
- **WHEN** `revive` plans four stalled supervisors and nine report sessions, all stopped and all expensive
- **THEN** none is sent, each is a `DEFER` line with reason `approval`, and no attempt is spent

#### Scenario: an account switch
- **WHEN** `account-switch mine` lists rows of stopped sessions
- **THEN** each row is deferred «aprobación» until approved, and the claim is renewed while rows wait, within
  `account_switch_ttl_s`

#### Scenario: the Remote Control ping
- **WHEN** `account-switch remote-next` would send its one-word ping to an idle session
- **THEN** it asks `admit --source rc-ping` first and sends only on `GRANT`

#### Scenario: a skill reload after a rule change
- **GIVEN** four stopped supervisors that have not reloaded the skill after a rule change, each of 130 000 tokens
- **WHEN** revive plans its `skill` targets and the config session sends `[recarga de skill]`
- **THEN** at most three go out below the threshold in 15 minutes; the rest wait for an approval in the batch of
  their project

#### Scenario: off
- **GIVEN** `resume-approval.enabled` false
- **THEN** `admit` answers `GRANT` for every target and writes nothing

### Requirement: An approval is exact, single-use and re-checked at send

An approval SHALL name exact session ids, SHALL be spent by the first wake it lets out, and SHALL expire after
`approval_valid_min`. When the estimate at send exceeds `reestimate_factor` times the estimate he approved, the target
SHALL return to `WAIT approval` with the new figure. A target he denied SHALL get `DENIED` until a newer stopped event.

#### Scenario: second wake of an approved target
- **GIVEN** an approval spent by a wake at 09:00
- **WHEN** another waker asks for the same target at 09:05
- **THEN** it gets `WAIT approval`

#### Scenario: the context grew
- **GIVEN** an approval for an estimate of 200 000 tokens and an estimate at send of 400 000
- **THEN** the target is `WAIT approval` again, with the new figure in the batch

#### Scenario: denied
- **GIVEN** he chose «No reanudar ninguna» for a batch
- **WHEN** revive plans one of its targets again for the same event
- **THEN** `admit` answers `DENIED` and revive records it settled without an attempt

### Requirement: Pending wakes form one batch per project

Pending targets SHALL be grouped into one open batch per project, kept as one `ask-queue` item with key
`resume-approval:<project>` and the flag `--resume`, updated while it is open. A `--resume` item SHALL be presentable at
once, outside the final batch and the partial-batch window.

#### Scenario: three wakers, one project
- **GIVEN** revive, session-nudge and account-switch each ask for different stopped sessions of the same project
- **THEN** there is one open `ask-queue` item for that project, listing all of them

### Requirement: The batch reaches him in that project's questions session

The project's questions session SHALL be woken with a fixed short text, and a desktop notification with the project, the
number of sessions, the total tokens and the percent of the tightest window SHALL go out at the same time.

#### Scenario: a project with no questions session
- **GIVEN** no session titled the questions session (title in the supervision skill)
- **THEN** the batch goes to the questions session of `fallback_questions_project`, and with none it waits with the
  desktop notification and is listed by `resume-approval list`

### Requirement: The dialog shows the cost and his choices

The dialog SHALL list every session with its figures, the total and each window's use and reset, and SHALL offer
«Reanudar todas», «Elegir cuáles», «No reanudar ninguna» and «Pasarlas a Sonnet y reanudar».

#### Scenario: choosing which
- **WHEN** he picks «Elegir cuáles» for a batch of 9 sessions
- **THEN** the dialog asks in multi-select questions of at most 4 sessions each, most expensive first, and records his
  picks with `resume-approval answer`

#### Scenario: Sonnet first
- **WHEN** he picks «Pasarlas a Sonnet y reanudar»
- **THEN** the questions session sets those sessions to `claude-sonnet-5-5`, then writes their approvals

### Requirement: The sender gate enforces the approval and fails safe

With approval on, `cross-project-message-gate` SHALL deny a `SendMessage` or `send_message` to a stopped local session
unless `admit` answers `GRANT` for it, naming the estimate and the batch and saying not to ask the developer from that
session. An error in that rule SHALL deny (action `resume-approval-error`) and SHALL notify the desktop at most once per
hour. The memory-budget rule SHALL still run after a grant.

#### Scenario: a supervisor resumes a CUT worker
- **GIVEN** a worker cut by the limit and no approval
- **WHEN** its supervisor sends it «retoma»
- **THEN** the send is denied with the worker's estimate and «esperando su decisión en Preguntas de <proyecto>»

#### Scenario: he drives the turn
- **GIVEN** he wrote in this session two minutes ago
- **WHEN** this session sends to a stopped session
- **THEN** the send is allowed and logged `allow-resume-developer`

#### Scenario: the questions session for a batch
- **WHEN** the batcher wakes the project's questions session with the `[reanudación]` text
- **THEN** the send is allowed and logged `allow-resume-questions`

#### Scenario: a broken ledger
- **GIVEN** `approvals.json` cannot be parsed
- **THEN** a send to a stopped session is denied with `resume-approval-error`, not allowed

### Requirement: An approved wake is delivered once even when its waker's window closed

`revive --json` SHALL list every approved, unspent target whose waker did not deliver it, with kind `approved` and the
waker's text, and the first delivery SHALL mark it spent. A target woken by him meanwhile SHALL be closed as `settled`.

#### Scenario: approval after the claim expired
- **GIVEN** an account-switch row approved 50 minutes after the claim window closed
- **WHEN** `reanimar-supervisoras` runs
- **THEN** it sends that row's text once and the ledger marks it spent

### Requirement: The order is in the rules and the interim hold is removed at install

The rules `produccion-es-preproduccion.md`, `desatencion-sin-preguntas.md`, `cambio-de-cuenta.md`,
`proyectos-en-pausa.md` and `supervisor-decide-lo-documentado.md`, and the supervision skill, SHALL state that a resume of
a stopped session waits for his approval with its cost. The install SHALL remove
`supervisor-watchdog.service.d/hold-nudges.conf` only once `session-nudge` asks `admit`.

#### Scenario: install order
- **WHEN** the change is installed
- **THEN** the piece is enabled and wired into revive and the gate before the new rule and skill texts are installed

#### Scenario: install
- **WHEN** this change is installed on the machine
- **THEN** the drop-in is gone, `systemctl --user show supervisor-watchdog.service -p Environment` has no
  `SUPERVISOR_NUDGE=`, and a dry run of `session-nudge stuck --send` prints `WAIT approval` for a stopped LIMIT target
