# Spec Delta — session-wait-watchdog

## Purpose

Defines how the waits alive inside the sessions of a supervision (supervisor, questions session, closing session,
children and their subagents) are detected, classified, signalled, escalated and gated, and how a new wait is kept
bounded when it is launched. Detector: `waits.py` over `/proc`. Signal: `DEADWAIT` from `supervisor-lock wait` and
`wait-closer`. Gates: the Stop hooks of the owner and of every supervised session, and the PreToolUse hook `wait-gate`.

## ADDED Requirements

### Requirement: Every session of a supervision has its waits read
The watcher of a lock owner SHALL, every `waits_poll_s` seconds, read the commands alive under the CLI process of every
census row of the supervision that has a live process (the owner, its questions session, its closing session and every
child), including commands started by their subagents, and SHALL write the waits it finds to a per-lock cache that the
hooks read.

#### Scenario: A child's background loop is found
- **GIVEN** a synthetic `/proc` where the CLI process of a child session has a descendant
  `bash -c source …/shell-snapshots/s.sh … eval 'until [ -s out.log ]; do sleep 30; done'`
- **WHEN** the watcher polls
- **THEN** the cache lists that pid under the child's session id, with shape `poll loop` and target `out.log`

#### Scenario: A subagent's command counts for its session
- **GIVEN** the wait above was launched by a subagent of the questions session (same CLI process)
- **WHEN** the watcher polls
- **THEN** it is listed under the questions session's id

#### Scenario: A process of another project is ignored
- **GIVEN** a wait loop under the CLI process of a session that the census does not attribute to the project
- **WHEN** the watcher polls
- **THEN** it does not appear in the project's cache

### Requirement: Only wait shapes are waits
The detector SHALL recognise as waits only the shapes of design D2 (canonical wait commands, poll loops with `sleep`,
follows and bare sleeps) and SHALL NOT count the supervisor's own watcher (`supervisor-lock wait`,
`supervisor-lock wait-closer`) or a `heavy-job run|hold` as a wait.

#### Scenario: The watcher itself is not a wait
- **GIVEN** the owner's CLI process runs `supervisor-lock wait --owner <id> --timeout 600` in the background
- **WHEN** the watcher polls
- **THEN** no wait is listed for it

#### Scenario: A heavy job is not a wait
- **GIVEN** a child's CLI process runs `heavy-job run --kind tests -- make test`
- **WHEN** the watcher polls
- **THEN** no wait is listed for it

### Requirement: Each wait gets exactly one class from facts about its target
The detector SHALL give each wait one class, the first that holds in this order: `JOB_DONE`, `TARGET_DEAD`,
`STALE_OUTPUT`, `DEVELOPER`, `UNBOUNDED`, `OVERLONG`, `QUEUED_TARGET`, `LIVE`, `UNKNOWN_TARGET`, with the meaning of
design D3. The first five are dead waits. Every class SHALL carry the fact that proved it (for example the job's exit
code and end time, the missing pid, the file's size and age).

#### Scenario: Waiting for a heavy job that already ended
- **GIVEN** a loop whose command contains the detached job id of a job whose `exit.json` says code 143, ended 3 h ago
- **WHEN** it is classified
- **THEN** the class is `JOB_DONE` and the proof names code 143 and the end time

#### Scenario: Waiting for a pid that is gone
- **GIVEN** `until ! kill -0 4242; do sleep 10; done` and no process 4242
- **WHEN** it is classified
- **THEN** the class is `TARGET_DEAD`

#### Scenario: A pgrep that finds its own loop
- **GIVEN** `while pgrep -f "make smoke" >/dev/null; do sleep 30; done` and no process matching `make smoke` other than
  the loop's own shell and its children
- **WHEN** it is classified
- **THEN** the class is `TARGET_DEAD` and the proof says the pattern matches only the loop itself

#### Scenario: An output that can no longer change
- **GIVEN** `until grep -qE "passed|failed" run.log; do sleep 20; done`, `run.log` last written 15 min ago with
  `wait_stale_output_min` 10, and no live process outside the loop holding `run.log` open
- **WHEN** it is classified
- **THEN** the class is `STALE_OUTPUT`

#### Scenario: An output still being written is not stale
- **GIVEN** the same loop while another process of the session holds `run.log` open for writing
- **WHEN** it is classified
- **THEN** the class is not `STALE_OUTPUT`

#### Scenario: A bounded wait on a live job is legitimate
- **GIVEN** `heavy-job wait <id> --timeout 3600` started 10 min ago on a job that is `running`
- **WHEN** it is classified
- **THEN** the class is `LIVE` and it is not a dead wait

#### Scenario: A wait on a queued job is left to the queue rules
- **GIVEN** `heavy-job wait <id> --timeout 3600` on a job that is `queued`
- **WHEN** it is classified
- **THEN** the class is `QUEUED_TARGET` and it is not a dead wait

### Requirement: Bounds are read from the command
The detector SHALL take a wait's bound from the command, reading each option as the CLI of its subcommand does, and
SHALL judge a compound command stage by stage. A wait with no bound alive for `wait_unbounded_after_min` SHALL be
`UNBOUNDED`, unless its target is alive: it is then classified by that target (`QUEUED_TARGET` or `LIVE`) and never
called dead. A bound above `wait_max_bound_min` (`wait_max_canonical_bound_min` for a canonical wait) SHALL be
`OVERLONG` unless an earlier class holds.

#### Scenario: A live target excuses the missing bound
- **GIVEN** every stage without a bound is a `heavy-job wait`, or a poll loop of a detached job or a cloud run, whose
  target is alive (queued or running)
- **WHEN** it is classified
- **THEN** it ends by itself when its target does, so no text says it cannot end well; the launch gate still denies
  such a wait when it is new

#### Scenario: A canonical wait whose id is a shell value
- **GIVEN** `heavy-job wait "$ID"` (or `cloud-tests wait "$RUN"`) with no limit, alive past `wait_unbounded_after_min`
- **WHEN** it is classified
- **THEN** the id is read from the arguments of the processes under the shell and the wait is judged by that job or run;
  when it cannot be read the class is `UNKNOWN_TARGET`, never `UNBOUNDED` and never a dead wait; the launch gate still
  denies a new one

#### Scenario: An unbounded loop past the limit
- **GIVEN** an `until` loop with no `timeout`, alive 25 min, target unresolved, `wait_unbounded_after_min` 20
- **WHEN** it is classified
- **THEN** the class is `UNBOUNDED`

#### Scenario: A five-day timeout
- **GIVEN** `timeout 432000 bash -c 'until [ -f data.json ]; do sleep 60; done'` on a path outside the developer paths
- **WHEN** it is classified with `wait_max_bound_min` 120
- **THEN** the class is `OVERLONG`

#### Scenario: A canonical wait with a long explicit limit
- **GIVEN** `cloud-tests wait <run> --timeout 21600` alive 30 min, with `wait_max_canonical_bound_min` 480
- **WHEN** it is classified
- **THEN** the class is not `OVERLONG`; with `--timeout 36000` it is

#### Scenario: Minutes are minutes
- **GIVEN** `cloud-tests build-wait <id> --timeout 10800`
- **WHEN** its bound is read
- **THEN** it is 10800 minutes, not seconds; `heavy-job wait --timeout` and `cloud-tests wait --timeout` are seconds, and
  without an option the defaults are 3600 s for `cloud-tests wait` and 90 min for `cloud-tests build-wait`

#### Scenario: Unique prefixes and the last use
- **GIVEN** `cloud-tests wait <run> --time 600 --timeout=900`
- **WHEN** its bound is read
- **THEN** it is 900 seconds

#### Scenario: A loop without a bound is not called bounded
- **GIVEN** an `until` loop that does its own work, with no `timeout`
- **WHEN** it is classified
- **THEN** its proof does not say it is bounded

#### Scenario: A wait followed by a report
- **GIVEN** `heavy-job wait <id>; echo fin` alive 30 min with no `--timeout`
- **WHEN** it is classified
- **THEN** the class is `UNBOUNDED`

#### Scenario: heavy-job wait without a timeout on a job that no longer exists
- **GIVEN** `heavy-job wait <id>` with no `--timeout`, alive 30 min, and no detached job with that id
- **WHEN** it is classified
- **THEN** the class is `UNBOUNDED`

#### Scenario: heavy-job wait without a timeout on a live job
- **GIVEN** `heavy-job wait <id>` with no `--timeout`, alive 30 min, on a job that is `running`
- **WHEN** it is classified
- **THEN** the class is `LIVE`, it is not a dead wait, and its proof names the job and says it is still running (the
  command returns by itself when the job ends or dies)

#### Scenario: heavy-job wait without a timeout on a job queued for two hours
- **GIVEN** `heavy-job wait <id>` with no `--timeout`, alive 2 h, on a job that is `queued`
- **WHEN** it is classified
- **THEN** the class is `QUEUED_TARGET`, no `DEADWAIT` is emitted for it and it does not block a turn end

#### Scenario: A live job does not excuse another wait of the same command
- **GIVEN** `heavy-job wait <id>; tail -f out.log` alive 30 min, the job `running`
- **WHEN** it is classified
- **THEN** the class is `UNBOUNDED`

### Requirement: A wait for the developer is a question, not a wait
A wait whose target is under one of the developer paths (`developer_wait_paths`, default the XDG download and desktop
directories resolved at run time) SHALL be `DEVELOPER`. Its remedy SHALL be to register the question with `ask-queue`
(what it blocks in `--blocks`) and stop waiting.

#### Scenario: A file expected in the download folder
- **GIVEN** `XDG_DOWNLOAD_DIR` resolves to a temporary folder and a loop tests `[ -f <that folder>/export.csv ]`
- **WHEN** it is classified
- **THEN** the class is `DEVELOPER` and the remedy names `ask-queue add`

### Requirement: Dead waits are signalled with escalation
The watcher SHALL emit `DEADWAIT <session> <class> pid=<pid> <age> step=<n> «<command head>» — <proof>` once per
`(session, pid, step)` for each dead wait, including waits older than the watcher. The step SHALL start at 1 and grow by
one, up to 3, each time the wait is still alive `deadwait_reannounce_min` after the previous line; step 3 SHALL repeat at
that interval. No `DEADWAIT` SHALL be emitted in a paused project or during a fallback episode.

#### Scenario: First announcement
- **GIVEN** a `JOB_DONE` wait in a child and no previous announcement
- **WHEN** the watcher polls
- **THEN** it prints one `DEADWAIT … step=1` line and exits

#### Scenario: Escalation
- **GIVEN** the same wait still alive 31 min after its `step=1` line, with `deadwait_reannounce_min` 30
- **WHEN** the watcher polls
- **THEN** it prints `DEADWAIT … step=2`

#### Scenario: Not repeated inside the interval
- **GIVEN** a `step=1` line printed 5 min ago and the wait still alive
- **WHEN** a re-armed watcher polls
- **THEN** no `DEADWAIT` line is printed for it

#### Scenario: Paused project
- **GIVEN** the project is paused and a child has a dead wait
- **WHEN** the watcher runs
- **THEN** no `DEADWAIT` line is printed

### Requirement: The supervisor gets the exact text and records what it did
`supervisor-lock waits --text <session>` SHALL print one message, starting with `[espera muerta]`, naming each dead wait
of that session (pid, class, age, proof) and telling the session how to stop it without leaving a member of it alive,
act on the result and wait from then on with a bounded canonical command. `waits --sent` SHALL record the delivery for
the wait's current step. A session the developer wrote in within `presence_min` SHALL be listed `driven` and SHALL NOT be escalated.

#### Scenario: Text for a child
- **GIVEN** a child with one `JOB_DONE` wait
- **WHEN** `waits --text <child>` runs
- **THEN** the output starts with `[espera muerta]`, names the pid, the class, the exit code and the instruction to stop
  it

#### Scenario: How a wait is stopped
- **WHEN** the text is built
- **THEN** it names the app's task tool when the session launched the wait as a background task; else `kill -- -<pgid>`
  when the shell leads its own process group, read from `/proc`; else the pids of every member of its tree; never
  `pkill` or `killall`

#### Scenario: Stopping a pipeline leaves nothing alive
- **GIVEN** a dead wait `a | b` whose shell leads its process group, with both stages in it
- **WHEN** the text, or the turn-end reason, is built
- **THEN** it says `kill -- -<pid of the shell>`, which reaches both stages, and not a `kill` of the shell's pid alone

#### Scenario: A shell that does not lead its group
- **GIVEN** the same pipeline whose shell shares the group of the session's own process
- **WHEN** the text is built
- **THEN** it lists the pids of every member (`kill <shell> <a> <b>`) and never a group kill; the members that left a
  group are named apart only when the shell leads one (otherwise every member is already listed)

#### Scenario: A pause of a loop outside the group
- **GIVEN** a shell that leads its group, running a poll loop, whose `sleep` is in another group
- **WHEN** the text is built
- **THEN** it says `kill -- -<pid>`, does not list the `sleep` as having left the group, and says it stays out and ends by
  itself; the claim that the other members are in the group is made only when none is outside it

#### Scenario: Recording the delivery
- **WHEN** `waits --sent <child> --pid <pid> --delivery delivered` runs for a wait at step 1
- **THEN** the cache shows that wait as attended for step 1

#### Scenario: A session the developer drives
- **GIVEN** the developer wrote in the child 5 min ago and the child has a dead wait
- **WHEN** the watcher polls past `deadwait_reannounce_min`
- **THEN** the wait is listed `driven` and its step does not grow

### Requirement: A supervisor cannot end its turn over an unattended dead wait
The Stop hook of a lock owner with an armed watcher SHALL block the turn end when the waits cache holds a dead wait of a
session not `driven` with no `--sent` record for its current step, or a dead wait of the owner's own session. The reason
SHALL give the `waits --text` and `waits --sent` commands (or, for its own wait, the pid to stop). It SHALL block at most
`waits_stop_blocks_max` times per `(pid, step)` and SHALL fail open.

#### Scenario: Unattended dead wait
- **GIVEN** a cache with a child's `TARGET_DEAD` wait at step 1 and no `--sent` record
- **WHEN** the owner's turn ends with its watcher armed
- **THEN** the hook prints a block whose reason contains `supervisor-lock waits --text <child>`

#### Scenario: Attended
- **GIVEN** the same wait with a `--sent` record for step 1
- **WHEN** the owner's turn ends
- **THEN** this check does not block

#### Scenario: Bounded
- **GIVEN** the hook has already blocked twice for that `(pid, step)`
- **WHEN** the owner's turn ends again
- **THEN** this check does not block

#### Scenario: The supervisor's own dead wait
- **GIVEN** the owner's own CLI process runs an `UNBOUNDED` loop
- **WHEN** its turn ends
- **THEN** the hook blocks and the reason names that pid

#### Scenario: A wait that ended after the cache was written
- **GIVEN** a cache with a child's dead wait, and the process of that wait no longer exists (or its pid belongs to a
  process that started later)
- **WHEN** the owner's turn ends
- **THEN** this check does not block and the record is dropped from the cache

#### Scenario: Several dead waits, one block
- **GIVEN** a cache with three dead waits of children that nobody attended
- **WHEN** the owner's turn ends
- **THEN** one block names all three (each with its `--sent` command) and counts each against its own limit; the second
  turn end repeats it once more, as the limit of 2 says, and the third does not block

#### Scenario: A corrupt state file
- **GIVEN** `waits/<key>.sent.json` holds an entry that is not an object, or is not JSON
- **WHEN** the owner's turn ends
- **THEN** the file is read as empty and the check still blocks; a check of the chain that raises is logged and the next
  ones are still evaluated

### Requirement: A supervised session cannot end its own turn over its own dead wait
The Stop hook of a supervised session, of a questions session and of a closing session SHALL check the waits under its
own CLI process and SHALL block once per `(pid, class)` when one is dead, with the same text as `waits --text`. It SHALL
work without the supervisor's cache, SHALL fail open, SHALL start no process or take a lock of another tool, and SHALL
finish within a time budget.

#### Scenario: A cloud run's state is read from the ledger
- **GIVEN** a wait for a cloud run old enough to be judged
- **WHEN** the check classifies it
- **THEN** the run's state is read from the ledger file, no `cloud-tests` process is started and a young wait is not
  looked up at all

#### Scenario: The budget is spent
- **GIVEN** the check has used its 2 s budget
- **WHEN** another wait remains to classify
- **THEN** the turn ends without a block and the hook log says so; the watcher has a budget per round and judges the
  rest in the next one


#### Scenario: A child ends its turn with a dead loop
- **GIVEN** a supervised child whose CLI process runs a `JOB_DONE` loop
- **WHEN** the child's turn ends
- **THEN** the hook blocks with a reason that starts with `[espera muerta]` and names the pid

#### Scenario: Once per wait and class
- **GIVEN** the hook already blocked that child for that pid and class
- **WHEN** the child's turn ends again
- **THEN** this check does not block

#### Scenario: Several dead waits, one block
- **GIVEN** a supervised child with six dead waits
- **WHEN** the child's turn ends
- **THEN** one block names all six, and the next turn end does not block

#### Scenario: A legitimate wait does not block
- **GIVEN** the child's only wait is `LIVE`
- **WHEN** the child's turn ends
- **THEN** this check does not block

### Requirement: A session stuck on dead waits is not hidden as working
`closable` SHALL NOT count a dead wait as the session's own work. A quiet session whose only live commands are dead waits
SHALL be listed `STUCK <id> <class> pid=<pid>` and SHALL NOT be a closing candidate for that reason alone. A session
that also meets a closing condition (its close verdict, or quiet for the closing idle time with nothing else alive)
SHALL be a candidate with reason `deadwait`, and `wait-closer` SHALL hand it to the closing session with that reason.

#### Scenario: Stuck child
- **GIVEN** a child quiet for 3 h whose only live command is a `TARGET_DEAD` loop and who never gave a close verdict
- **WHEN** `supervisor-lock closable` runs
- **THEN** it prints `STUCK <child> TARGET_DEAD pid=<pid>` and no `WORKING` or `CLOSABLE` line for it

#### Scenario: Finished child with a leftover loop
- **GIVEN** a child whose last message is the close verdict and whose only live command is a dead wait
- **WHEN** `wait-closer` polls
- **THEN** it emits `CLOSABLE <child> deadwait`

#### Scenario: A live wait is still work
- **GIVEN** a quiet child whose only live command is a `LIVE` wait
- **WHEN** `closable` runs
- **THEN** it prints `WORKING` for that child, as today

### Requirement: New background waits are born bounded
The PreToolUse hook `wait-gate` SHALL deny a `Bash` call with `run_in_background: true`, or a terminal-tool command, in
which any stage of the command is a wait (design D2) with no bound or a bound above its cap. The reason SHALL include the
same command with the limit in place on that stage, passing the same check and `bash -n`, or say how to bound it by hand.
It SHALL NOT judge foreground `Bash`, `Monitor` or the supervisor's watcher commands.

#### Scenario: The harness's usual until loop
- **WHEN** a session calls Bash in the background with `until grep -q "Ready" dev.log; do sleep 1; done`
- **THEN** the hook denies it and the reason contains `timeout`

#### Scenario: The same loop with a bound
- **WHEN** the command is `timeout 1800 bash -c 'until grep -q "Ready" dev.log; do sleep 1; done'`
- **THEN** the hook prints nothing

#### Scenario: Foreground
- **WHEN** the unbounded loop is a foreground Bash call
- **THEN** the hook prints nothing

#### Scenario: A canonical wait without a timeout
- **WHEN** a background Bash call is `heavy-job wait 20990101-000000-abcdef`
- **THEN** the hook denies it and the reason contains `--timeout`

#### Scenario: A ten-hour bound
- **WHEN** a background Bash call is `cloud-tests wait RUN --timeout 36000` with `wait_max_canonical_bound_min` 480
- **THEN** the hook denies it, and the proposal keeps the same command with `--timeout 3600`

#### Scenario: A six-hour bound on a canonical wait
- **WHEN** a background Bash call is `cloud-tests wait RUN --timeout 21600`
- **THEN** the hook prints nothing

#### Scenario: A compound command
- **WHEN** a background Bash call is `heavy-job wait 20990101-000000-abcdef 2>&1 | tail -5`
- **THEN** the hook denies it and the proposal puts `--timeout` inside the `heavy-job wait` stage, before the pipe

#### Scenario: A poll before the canonical wait
- **WHEN** a background call polls a detached job's `exit.json` in a loop and then runs `heavy-job wait <id> --timeout 600`
- **THEN** the hook denies the loop as a hand-made poll

#### Scenario: A development server
- **WHEN** a background call starts a development server that is not a wait
- **THEN** the hook prints nothing

#### Scenario: A script written through a here-document
- **WHEN** a background call is `cat > x.sh <<'EOS'` with an unbounded loop as its body, followed by `timeout 60 bash x.sh`
  (also with `<<EOS`, `<<-EOS` and two here-documents in the command)
- **THEN** the hook prints nothing: the body of a here-document is data, never judged and never edited by a proposal

#### Scenario: The command after a here-document is judged as written
- **WHEN** an unbounded loop follows the here-document in the same command
- **THEN** the hook denies the loop, and the proposal leaves the body of the here-document byte for byte

#### Scenario: A here-document that a shell runs
- **WHEN** a background call is `bash <<EOF`, `sh -s -- a <<EOF`, `zsh <<EOF` or `cat <<EOF | bash` and its body holds an
  unbounded loop or an unbounded canonical wait
- **THEN** the hook denies it as the unbounded wait it is, and gives no proposal: the reason says the wait is in a
  here-document that feeds a shell and to bound it inside the script or run a file with `timeout`
- **AND** `timeout 600 bash <<EOF` with the same body passes, because the bound of the shell reaches its body

#### Scenario: A here-document that goes to a file or to another program
- **WHEN** the body goes to `tee`, a file, `python3 -`, `git commit -F-`, `gh … --body-file -`, `bash -c '…'` or
  `bash script.sh`
- **THEN** the hook prints nothing, whatever the body holds

#### Scenario: Parallel work and the shell's own wait
- **WHEN** a background Bash call is `npm run build & npm run lint & wait`, or `make a & PID=$!; wait $PID`
- **THEN** the hook prints nothing: the shell's `wait` ends when the children of that shell end, and each child is judged
  for what it is

#### Scenario: A child of the shell's wait that never ends
- **WHEN** a background Bash call is `tail -f x.log & wait`
- **THEN** the hook denies it for the `tail -f`, and the proposal bounds that stage only (`timeout 3600 tail -f x.log & wait`)

#### Scenario: No proposal wraps real work
- **WHEN** a denied command also builds (`make build & until ! kill -0 $!; do sleep 1; done`) and its wait stage cannot be
  bounded in place
- **THEN** the reason gives no command, says how to bound it by hand, and never proposes `timeout` over the whole command

#### Scenario: The watcher is exempt
- **WHEN** a background Bash call is `supervisor-lock wait --owner X --timeout 21600`
- **THEN** the hook prints nothing

### Requirement: Waits that can never end, or that poll what has a canonical command, are refused at launch
`wait-gate` SHALL deny a background wait whose `pgrep -f` or `pkill -f` pattern appears literally elsewhere in the same
command (it would match its own shell), and a poll loop whose target is a detached heavy-job id or a cloud run id. The
reason SHALL give the canonical alternative (`kill -0 <pid>`, `heavy-job wait <id> --timeout <s>`, `cloud-tests wait
<run> --timeout <s>`).

#### Scenario: Self-matching pgrep
- **WHEN** a background call is `timeout 600 bash -c 'while pgrep -f "make smoke"; do sleep 5; done'`
- **THEN** the hook denies it and the reason names `kill -0`

#### Scenario: Waiting for a process to appear
- **WHEN** a background call is `timeout 600 bash -c 'until pgrep -f "make smoke"; do sleep 5; done'`
- **THEN** the hook denies it, and the reason says the loop would end at once (it finds its own shell), not that it would
  never end

#### Scenario: Hand-made poll of a detached job
- **WHEN** a background call is `timeout 600 bash -c 'until [ -f ~/.local/state/heavy-job/detached/20990101-000000-abcdef/exit.json ]; do sleep 30; done'`
- **THEN** the hook denies it and the reason names `heavy-job wait 20990101-000000-abcdef --timeout`

### Requirement: Waiting for the developer is refused at launch
`wait-gate` SHALL deny a background wait whose target is under a developer path, with a reason that tells the session to
register the question with `ask-queue add` and go on with what does not depend on it.

#### Scenario: Waiting for a download
- **GIVEN** `XDG_DOWNLOAD_DIR` resolves to a temporary folder
- **WHEN** a background call waits for a file in that folder, even with a bound
- **THEN** the hook denies it and the reason contains `ask-queue add`

### Requirement: The launch gate fails open and can be turned off
`wait-gate` SHALL let the command go ahead and log the error when its input, its configuration or its own code fails,
and SHALL print nothing when `wait_gate_enabled` is false. Every deny SHALL be logged with time, session and rule.

#### Scenario: Unparseable input
- **WHEN** the hook receives `{not json`
- **THEN** it exits 0 and prints nothing

#### Scenario: Turned off
- **GIVEN** `wait_gate_enabled` false in the supervision piece
- **WHEN** an unbounded background loop is launched
- **THEN** the hook prints nothing

### Requirement: Watchdog settings are configuration with stated defaults
The watchdog keys and defaults of design D17 SHALL be read from the `supervision` config piece; a value of the wrong
type or out of range SHALL fall back to its default with one stderr line. A project MAY declare a longer
`wait_max_bound_min` or `wait_max_canonical_bound_min` in its `.claude/toolkit-override/supervision.json`, which SHALL apply only while the machine's
owner has approved that file.

#### Scenario: Defaults
- **GIVEN** an empty `supervision` piece
- **WHEN** the settings are loaded
- **THEN** `waits_poll_s` is 60, `wait_unbounded_after_min` 20, `wait_max_bound_min` 120, `wait_max_canonical_bound_min` 480, `wait_stale_output_min` 10,
  `deadwait_reannounce_min` 30, `waits_stop_blocks_max` 2, `developer_wait_paths` is
  `["$XDG_DOWNLOAD_DIR", "$XDG_DESKTOP_DIR"]` and `wait_gate_enabled` is true

#### Scenario: Wrong value
- **GIVEN** `wait_max_bound_min` is `"long"` in the override
- **WHEN** the gate runs
- **THEN** it uses 120 and stderr says so

#### Scenario: Unapproved project bound
- **GIVEN** a project override declares `wait_max_bound_min` 300 and the file is not approved
- **WHEN** a background `timeout 14400 bash -c 'until [ -f out.json ]; do sleep 30; done'` is launched in that project
- **THEN** the hook denies it
