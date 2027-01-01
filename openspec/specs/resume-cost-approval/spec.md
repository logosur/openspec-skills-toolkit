# resume-cost-approval Specification

## Purpose

TBD - created by archiving change resume-cost-approval. Update Purpose after archive.

## Requirements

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

### Requirement: Where the machine decides, no resume is asked

With `decided_by: "machine"` the system SHALL NOT create a question, a batch or a notice about a resume, whatever it costs and
also when its cost is unknown or the decisions cannot be read. An expensive wake SHALL go, and several in a row SHALL be
staggered. While the account has `hold_from_pct` or more of a usage window spent the wake SHALL wait for its renewal and go by
itself. What he put to sleep or refused SHALL stay so, and a session nobody needs (archived, a helper that is off, a questions
session with nothing to show, finished) SHALL NOT be woken. The requirements of this specification that ask for his approval
apply with `decided_by: "him"`, the default.

#### Scenario: a long session
- **GIVEN** the machine decides and a stopped session whose first call would write 250,000 tokens
- **WHEN** a waker asks for it
- **THEN** it is granted and nothing waits for him

#### Scenario: six resumes in ten minutes on an account with a 5-hour window
- **THEN** the ones over `burst_tokens` are told when they go, and no question exists

#### Scenario: the account has no use left
- **THEN** the wake waits until the window renews, with that hour as its reason

#### Scenario: a session asks him by hand
- **WHEN** a session stores a question about a resume with `ask-queue add`
- **THEN** the command refuses and says to go on from what is on disk

### Requirement: Standing orders are checked against what is in force

The system SHALL compare each order of the `standing-orders` piece with the value in force at the end of each install and once a
day, SHALL count as unmet what cannot be read, and SHALL name each unmet one to the installer and to the supervision of
`signal_to`. An order on a helper session SHALL rule over `auto`.

#### Scenario: a larger machine turns a helper on
- **GIVEN** an order that says reports sessions are off and a config left on `auto`, on a machine above the low-performance limits
- **THEN** no supervision uses one, and the check names the value that is not `off`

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
- **THEN** the questions session of no other project is asked: the batch waits with the desktop notification, which says where
  it is answered, and is listed by `resume-approval list`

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

### Requirement: A question reads the usage records once, however many targets it names

One `admit` (and every other command of `resume-approval`) SHALL read each day file of the usage-watch call records at
most once per run, whatever the number of targets and of calibrated windows, and SHALL answer exactly what it would
answer if every target were asked apart in the same order (the same verdicts, tokens, percents and reasons, the same
accounting of the burst between targets). A run SHALL hold the records only while it runs; a file that grows during the
run is read again. A cache on disk is not used.

#### Scenario: many targets
- **GIVEN** six stopped targets and a calibrated window
- **WHEN** one `admit` is asked for all of them
- **THEN** each call-records file is opened once, and the answers equal those of six `admit` calls of one target each

#### Scenario: the price of an interval
- **GIVEN** call records in which a message id appears in several records and in several day files
- **THEN** the price of the plan's calls between two readings equals the price a full reading of the files up to the
  later reading gives, to the last digit

### Requirement: A client that times out on several targets asks again target by target

When a question for several targets times out, the client SHALL ask again one target at a time, in the same order,
inside one further timeout, keep the answers it gets, and make wait only the targets that did not answer (a target
without an answer is never granted). A target whose question timed out SHALL not be asked again with the same or a
shorter timeout for a short time, so that a watcher does not repeat at every pass a question that has just failed. The
end-of-turn hook, which has no time to spare, SHALL not retry.

#### Scenario: one slow target among four
- **GIVEN** a command that answers each target but never answers a question that includes one particular target
- **WHEN** the client asks for four targets and times out
- **THEN** the three other targets get their verdicts and the slow one waits with `resume-approval-error`

#### Scenario: everything is slow
- **THEN** the retry stops at its deadline: the targets not reached wait, and no more than one further timeout passes

#### Scenario: the same question just failed
- **GIVEN** a target whose question timed out a moment ago
- **WHEN** a caller with the same timeout asks again
- **THEN** it is not asked, it waits; a caller with a longer timeout is asked

### Requirement: The burst counts the wakes that were let out

The 15-minute sum of design D4b rule 3 SHALL count each target once in the window, with the tokens of its newest row,
and SHALL count only wakes that were let out: a row written by a look (`--peek`) SHALL add nothing to a later question,
because the waker that delivers through a message asks again at the send and that ask is the wake. Inside one question
the targets already granted do count against the next ones, looks included, so one question cannot let a crowd of cheap
wakes out together.

#### Scenario: repeated looks
- **GIVEN** one stopped session of 193 705 tokens looked at eight times and never woken
- **WHEN** three cheap sessions are asked for
- **THEN** each gets `GRANT below threshold`

#### Scenario: one wake, asked twice
- **GIVEN** the same target let out by three asks in ten minutes and another one once
- **THEN** the sum is two wakes, not four

#### Scenario: ten cheap targets in one look
- **WHEN** one look names ten stopped sessions of 130 000 tokens
- **THEN** three get `GRANT below threshold` and the other seven `WAIT approval` by the burst

#### Scenario: real asks of different targets add up
- **GIVEN** three cold wakes of 130 000 tokens let out by three asks of the sender gate in the last 10 minutes
- **THEN** a fourth gets `WAIT approval`

### Requirement: A session without a process is placed by the app's record

A stopped session that has no row in the CLI registry (its process is gone) SHALL take its CLI id, folder and title from
the desktop app's record of it (the newest copy across the account folders), so that its usage is found by CLI id and its
project is known. The project SHALL be the name the supervision gives to that folder: the repository of a checkout or
of a worktree, a workspace folder for itself; for a folder that no longer exists, the repository named by the worktree
conventions. Pending entries that lack a folder or a project SHALL be completed from the record on the next pass, and
the sessions of one repository SHALL end in one batch.

#### Scenario: a dead session
- **GIVEN** a session with no registry row and an app record with its folder and title
- **THEN** its identity has the folder, the title and both ids, and its estimate has a project and a real context

#### Scenario: several supervisors of one repository
- **GIVEN** stopped sessions in the repository and in one of its worktrees
- **THEN** one batch and one question item exist for the project

#### Scenario: an entry written without a project
- **GIVEN** a pending entry with no folder and no project whose session has an app record
- **WHEN** the batch is synchronised
- **THEN** the entry has both and is part of its project's batch

### Requirement: A session that cannot be asked about is named, once

A pending session whose project or folder cannot be resolved SHALL NOT stay silent: the supervision's log SHALL name it
and one desktop notice SHALL name the sessions not named before. A later pass SHALL NOT repeat either for a session
already named, and a session that is placed later SHALL leave the list.

#### Scenario: every tick
- **GIVEN** a waiting session with no app record and no registry row
- **WHEN** the batch is synchronised three more times
- **THEN** one log line and one notice exist, and a different unplaced session adds one more notice

### Requirement: The question is delivered without the supervisor
`supervisor-lock revive` SHALL name, with the reason `resume-question`, every questions session that is owed a `[reanudación]`
wake: one target and one message per session, naming all its batches. The question SHALL NOT ask for an approval, and SHALL go
before the other targets when a cap cuts the list. It SHALL follow the attempts and the spacing of the other reasons.

#### Scenario: The supervisor waits for the answer
- **GIVEN** a stopped supervisor whose resume waits for approval, and its project's questions session
- **WHEN** `revive` runs
- **THEN** it names the questions session with the text of the batch, and not the supervisor

#### Scenario: Several batches for one session
- **WHEN** one questions session is owed three batches
- **THEN** it gets one message, starting with `[reanudación]`, that names the three

#### Scenario: The questions session is stopped too
- **GIVEN** a questions session without a process whose own resume is expensive and waits in its batch
- **WHEN** `revive` runs
- **THEN** it is named once, without an approval, and its dialog does not list it

### Requirement: Only a question that can be asked now is planned
A question SHALL NOT be planned for a paused project, in the reserve mode for a project it holds, for a questions session that
does not exist or is archived, that is in a turn or that has its dialog open, or for a batch with nothing left to decide once
the ledger has judged its sessions again. None of these SHALL spend an attempt.

#### Scenario: The sessions came back
- **GIVEN** a batch whose sessions are all in a turn again
- **WHEN** `revive` runs
- **THEN** no question is planned and the batch is closed

### Requirement: A question is settled only when it was delivered
`revive --sent` SHALL mark the wake of every batch the message named as delivered when the send was delivered or queued. Any
other result SHALL leave it owed.

#### Scenario: A failed send
- **WHEN** the send is recorded as `error`
- **THEN** the next pass after the spacing names the session again

### Requirement: A question lost with its process is asked again
A delivered question of a batch that is still open SHALL be planned again when the questions session has no process, or when its
process started after the delivery and neither the message nor its dialog appears in the conversation since that start. It SHALL
be one incident per lost process, under the same holds, spacing and attempts. It SHALL NOT be planned again in the process that
got it, whatever became of its dialog, nor when the start of the process is not known, which a note SHALL say. A dialog asked
before the current process started SHALL NOT count as open. The batch SHALL stay recorded as told until the new delivery.

#### Scenario: The app was reopened
- **GIVEN** a delivered question whose dialog nobody answered, and a questions session whose process started later
- **WHEN** `revive` runs
- **THEN** the question is planned again, and once delivered it is not planned again in that process

#### Scenario: The dialog was dismissed
- **GIVEN** a questions session whose process is the one that got the question, and whose dialog was dismissed
- **WHEN** `revive` runs
- **THEN** nothing is planned

#### Scenario: The start is not known
- **GIVEN** a delivered question and a live process whose record does not say when it started
- **WHEN** `revive` runs
- **THEN** nothing is planned and a note says why

### Requirement: The sender gate lets only the planned question cross projects
A `[reanudación]` text to a session of another project SHALL pass only from a configuration session, to the questions session of
a fresh `resume-question` plan, with the planned text, once per plan, and while its projects are neither paused nor held by the
reserve mode. Every other `[reanudación]` text SHALL keep the verdict it had.

#### Scenario: Another text
- **GIVEN** a planned question
- **WHEN** the task sends that session a different `[reanudación]` text
- **THEN** the cross-project rule applies

### Requirement: Each stopped session is asked about once
A project SHALL have one open batch. Other open batches of the project SHALL be merged into it and closed; their ids SHALL still
show and answer the batch that is left. A session that is running again SHALL NOT be in the dialog, nor the one that asks.

#### Scenario: Duplicated batches
- **GIVEN** three open batches of one project that repeat its sessions
- **WHEN** the batches are synchronised
- **THEN** one is left with each session once, and the other ids lead to it

### Requirement: A cleared session is estimated as a fresh start
A session whose app record has no conversation, and whose clear is dated by its recycling marker or by that record, SHALL be
estimated with the size of a fresh first call: the largest of its last three earlier conversations, else the 90th percentile of
the main sessions of the last seven days when there are five or more. The output and the log SHALL say so and where the figure
comes from.

#### Scenario: Recycled supervisor after a restart
- **GIVEN** a supervisor cleared by a recycle, with two earlier conversations whose first calls were 150 000 and 140 000 tokens
- **WHEN** its cost is estimated
- **THEN** the first call is 150 000 tokens, cold, from its own earlier conversations

#### Scenario: Big fresh start
- **GIVEN** a cleared session whose fresh first call reaches `ask_from_tokens`
- **WHEN** a waker asks to resume it
- **THEN** it waits for approval

#### Scenario: No evidence
- **GIVEN** a session whose transcript is missing, and nothing says that it was cleared
- **WHEN** its cost is estimated
- **THEN** it is `unknown`

#### Scenario: Nothing to take the figure from
- **GIVEN** a cleared session and no recorded first calls
- **WHEN** its cost is estimated
- **THEN** it is `unknown`

### Requirement: The digest of the records changes no answer
The estimate, the calibration and the verdict SHALL be the same with the digests, without them, and as read from the record
files. A digest SHALL be private (0600), written whole or not at all, and read again from its file when its version, its
checksum or the file it was made from does not match. A digest that cannot be written SHALL change nothing.

#### Scenario: Today's file grows
- **GIVEN** a digest of a day file
- **WHEN** calls are appended to the file
- **THEN** only the new lines are parsed, and the answers are those of the whole file

#### Scenario: The file was rewritten
- **GIVEN** a digest of a day file that was rewritten since, with the same size or longer
- **WHEN** a cost is estimated
- **THEN** the whole file is read again

#### Scenario: Several processes at once
- **WHEN** several processes write the digests at the same time
- **THEN** all of them give the same answer, and no partial file is left

### Requirement: A slow target does not keep the others without an answer
A caller SHALL ask about a target that timed out on its own after the others, for a day. An answer that was written whole before
the limit SHALL count. A target without an answer SHALL still not be resumed.

#### Scenario: The first one is slow
- **GIVEN** three stopped targets, the first of which uses up the limit
- **WHEN** the next pass asks about them
- **THEN** the other two get their answer and the first one waits

#### Scenario: Stopped after answering
- **GIVEN** a command that wrote its whole answer and is still filing the waiting targets when the limit passes
- **WHEN** the caller stops it
- **THEN** the caller uses the answer

### Requirement: What the app's closing stopped may resume without asking
With `app_close_grace_min` above 0, an expensive wake SHALL be granted, with its cost and the closing in the log, when the
session last ran within that many minutes before the app closed and has not run since the app came back. The closures are the
ones `app-relaunch` recorded with their end, and the start of the app that runs now. When the closing or the last run cannot be
established, or with the key at 0 (the default), it SHALL ask as before.

#### Scenario: In use when the app closed
- **GIVEN** the key at 30 and a session that ran a minute before the app closed
- **WHEN** a waker asks to resume it
- **THEN** it is granted, and the same question later waits

#### Scenario: Idle before the closing
- **GIVEN** the key at 30 and a session that last ran 31 minutes before the app closed
- **WHEN** a waker asks to resume it
- **THEN** it waits for approval

#### Scenario: Default
- **GIVEN** the shipped configuration with the piece on
- **WHEN** a waker asks to resume a session the closing stopped
- **THEN** it waits for approval

### Requirement: The app-closing grant keeps the other rules
It SHALL be granted once per closure, and a look SHALL NOT spend it. A refusal SHALL still refuse, an unknown cost SHALL still
ask, and the tokens granted SHALL count in the burst.

#### Scenario: Refused before
- **GIVEN** the key at 30 and a session in use when the app closed, whose wake was refused
- **WHEN** a waker asks to resume it
- **THEN** it is denied
