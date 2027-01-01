# cloud-local-route Specification

## Purpose

TBD - created by archiving change route-by-capacity. Update Purpose after archive.

## Requirements

### Requirement: LR1 — A suite says how it runs on a developer's machine
A suite of the recipe MAY declare `here`: a command, or an object with `command` and optionally `timeout_min` and
`need_memory`. The command SHALL be one the recipe already declares as the same suite. `affected` MAY declare `here: true`,
which runs the selected steps without `setup`. A suite without `here` SHALL never run here by itself. A run that stays QUEUED
SHALL say in its line why it did not start here.

#### Scenario: No key, no change
- **GIVEN** a recipe without `here`, a busy runner and a machine with free slots
- **WHEN** `cloud-tests request --suite unit` runs
- **THEN** it prints QUEUED, the line says that the recipe has no `here` for `unit`, and no local job starts

### Requirement: LR14 — A wrong or unfit `here` never breaks a request
A wrong `here` SHALL print one line that says what is wrong, and the run SHALL go to the cloud. The real command, and each step
of an affected run, SHALL be judged with the classifier of `heavy-job`: an app build, an emulator or a render SHALL never run
here by this route, whatever the recipe says, and the job SHALL have the kind the classifier gives.

#### Scenario: A command that is not the suite
- **GIVEN** `here: "make other"`, which is neither the command nor one of `local_commands`
- **WHEN** the suite is requested with the runner busy
- **THEN** one line names the suite and the problem, and the run is QUEUED

#### Scenario: A command that builds an app
- **GIVEN** a suite whose `here` command builds an app
- **WHEN** it is requested with the runner busy
- **THEN** no local job starts and the line says why

### Requirement: LR2 — With a wait in the cloud and room here, the suite starts here in the same request
When the cloud does not take the run now, for any reason (runner busy, account out of usage, launch backoff, a launch that
fails), and the suite has `here`, `request` SHALL ask `heavy-job` for immediate admission and, if admitted, print
`HERE <run>` with the checkout and exit 0. The line SHALL say that changes in the checkout make the result void. With the
runner free the run SHALL go to the cloud as today.

#### Scenario: Busy runner, free machine
- **GIVEN** a run in the cloud, a suite with `here`, the checkout at the pushed tree and a free slot
- **WHEN** the suite is requested
- **THEN** the output has `HERE <run>`, the command runs in the checkout, and `wait <run>` prints `DONE … source=local`

#### Scenario: Account out of usage
- **GIVEN** the same with no run in the cloud and the account at its limit
- **WHEN** the suite is requested
- **THEN** it runs here

#### Scenario: The cloud cannot start
- **GIVEN** no runner, and a launch that fails
- **WHEN** a suite with `here` is requested with room here
- **THEN** it runs here; without room, or without `here`, the answer is LAUNCH_FAILED with exit 5 as today

#### Scenario: Free runner
- **GIVEN** a free runner and a free machine
- **WHEN** the suite is requested
- **THEN** it is SENT to the cloud and no local job starts

### Requirement: LR3 — Room means now
The suite SHALL start here only if `heavy-job` admits it at once under its own rules. It SHALL NOT take a place in the queue
of `heavy-job`, and SHALL NOT start while somebody waits in it. Not admitted, the run SHALL stay QUEUED with its place.

#### Scenario: No free slot
- **GIVEN** every slot taken
- **WHEN** a suite with `here` is requested with the runner busy
- **THEN** it is QUEUED, and the queue of `heavy-job` has no new waiter

#### Scenario: Somebody waits
- **GIVEN** a free slot and a job waiting in the queue
- **WHEN** the suite is requested
- **THEN** it is QUEUED

### Requirement: LR4 — A queued run is looked at again
Each pass of the pump SHALL try the oldest queued run that can run here, with what `heavy-job` says of the machine in that
pass. One run per pass. A pass without room SHALL NOT create a job.

#### Scenario: A slot frees later
- **GIVEN** a run QUEUED because every slot was taken
- **WHEN** a slot becomes free and the pump makes its next pass
- **THEN** the run starts here without a new request

### Requirement: LR5 — Only a real result counts
The result SHALL be recorded only if the command ended by itself and the tree of the checkout before and after it is the
tree of the run. Anything else SHALL return the run to the cloud queue, once, with its place, a new queue clock and the reason:
a change of code (the reason names the first paths), a time limit, an exit that says that the suite did not run (75 to 77, 79,
80, 96 to 98, 124, 126, 127, and 128 or more), also of one step of an affected run.

#### Scenario: The suite writes a file git ignores
- **WHEN** the suite exits 0 and leaves an ignored file in the root of the checkout
- **THEN** its green is recorded

#### Scenario: The code changes meanwhile
- **GIVEN** a suite running here
- **WHEN** a tracked file changes before it ends, and the command exits 0
- **THEN** no green is recorded, the run is queued for the cloud and its line names the file

#### Scenario: The suite writes a file git does not ignore
- **WHEN** the suite itself leaves an untracked file
- **THEN** no green is recorded and the reason names that file

#### Scenario: The job is killed, also with the account at its limit
- **WHEN** the process of the job dies by SIGKILL
- **THEN** after the next pass the run is queued for the cloud, once

#### Scenario: A run that had waited almost three hours
- **GIVEN** a run queued for 2 h 50 that then spends 20 minutes here without a result
- **WHEN** the ledger is settled
- **THEN** it is queued, not expired

#### Scenario: Time limit
- **GIVEN** `timeout_min` passed with the command still running
- **THEN** its whole process group is stopped and the run returns to the queue

#### Scenario: A step that does not exist
- **GIVEN** an affected run with two steps, one of them a command that is not installed
- **THEN** there is no result and the run returns to the queue

### Requirement: LR15 — A red from here is evidence, not the last word
A failure of the tests SHALL be a result: `wait` SHALL print it at once with the path of the log. Because `make` and the like
hide a missing tool behind their own exit, a red from here SHALL NOT be reused: a new request of the same code SHALL be a new run
that goes to the cloud.

#### Scenario: Red tests
- **WHEN** the command exits 1 with the code unchanged
- **THEN** `wait` prints `exit=1 source=local` and a path that exists and has the output, and nothing is sent to the cloud

#### Scenario: The same code again
- **GIVEN** that red
- **WHEN** the same suite is requested again
- **THEN** a new run is made, and it is not started here

### Requirement: LR6 — A run here is in flight for everybody
While it runs here, `wait` and `poll` SHALL treat the run as pending, a second request of the same code SHALL WAIT for it, and
the pump SHALL stay alive. `wait` SHALL exit 0 only when every run it waits for is `done` or `local`; a state it does not know
SHALL count as pending.

#### Scenario: An unknown state is not green
- **GIVEN** a run whose state is a word that this version does not know
- **WHEN** `wait --timeout 1` runs
- **THEN** it exits 75, not 0

#### Scenario: Same code, second session
- **GIVEN** a suite running here
- **WHEN** another session requests the same suite for the same commit
- **THEN** it prints WAIT with the same run

#### Scenario: A process that started before this version
- **GIVEN** a run here past its deadline
- **WHEN** the previous version settles the ledger and sends it to the cloud
- **THEN** this version treats it as a cloud run

### Requirement: LR7 — The controls do not stop their own run
`local-guard` SHALL NOT refuse the job that `cloud-tests` starts here, nor a `heavy-job run` inside it, and `stop_redundant` SHALL
NOT stop it. A copy of the same suite started by hand meanwhile SHALL be refused as today, and the text SHALL say that the suite
runs on this machine.

#### Scenario: Wait and guard while it runs
- **GIVEN** a suite running here
- **WHEN** `wait` runs for it, and a session starts the same command with `heavy-job run`
- **THEN** the first job goes on to its end and the second is refused with exit 76

#### Scenario: A suite that wraps itself
- **GIVEN** a `here` command that calls `heavy-job run` with a command of the same suite
- **THEN** it runs inside the slot of its own job

### Requirement: LR8 — It starts once, and who lost the run does not write
A run SHALL be reserved with a token under the lock of the ledger, and its job SHALL start outside the lock. The launcher, the
job (at its start and at its end) and `settle` SHALL change the run only if the token is still the one they know. A reservation
that nobody fulfils in HERE_START_S SHALL return to the queue. The tree of the checkout SHALL be read outside the lock.

#### Scenario: Two at the same time
- **GIVEN** a request and a pump that find the same queued run
- **WHEN** both try it
- **THEN** the command runs once

#### Scenario: The launcher dies, also with the account at its limit
- **GIVEN** a reservation whose launcher died before starting the job
- **WHEN** HERE_START_S passes and the ledger is settled
- **THEN** the run is QUEUED with its original place

#### Scenario: A late result
- **GIVEN** a run returned to the queue while its job goes on
- **WHEN** the job ends with 0
- **THEN** the run stays as it is

### Requirement: LR16 — Newer code comes first
A request of newer code of the same suite and branch SHALL mark the older run that goes on here as `superseded` and stop its job.
A run that returns from here when a newer one of its kind exists SHALL become `superseded`, not go back to the queue.

#### Scenario: Edit, commit and ask again
- **GIVEN** a suite running here
- **WHEN** the same branch is requested with another commit
- **THEN** the first run is superseded, its job ends and its slot is free

### Requirement: LR9 — A green from here is not a proof to publish
A cloud proof is a run in state `done`. `request --cloud` SHALL never use this machine, SHALL NOT reuse a `local` result nor wait
for a run here, and SHALL keep for the cloud a queued run of the same code. The stored result SHALL say `source: local` and
`where: here`.

#### Scenario: Forced to the cloud
- **GIVEN** a green from here for this code
- **WHEN** `request --suite unit --cloud` runs with the runner busy and room here
- **THEN** a new run is QUEUED and it is never started here

#### Scenario: Forced while it runs here
- **GIVEN** the same code running here
- **WHEN** `request --suite unit --cloud` runs
- **THEN** a second run is made for the cloud and the first goes on

#### Scenario: Reuse in daily work
- **GIVEN** the same green
- **WHEN** `request --suite unit` runs
- **THEN** it prints REUSE with `source=local`

### Requirement: LR10 — Each machine decides
The config key `here` of `cloud-tests` SHALL accept `auto` (default), `off` and `when-queued`. `auto` SHALL be `when-queued` where
the count of `heavy-job` for the threads and memory installed gives more than one job at once, and `off` otherwise. A wrong
value SHALL count as `auto` and say so.

#### Scenario: A small machine
- **GIVEN** 8 threads, 15 GiB and the setting `auto`
- **WHEN** a suite with `here` is requested with the runner busy
- **THEN** it is QUEUED and no local job starts

### Requirement: LR11 — It can be measured
Each run SHALL keep when it was asked for, when it started and when it ended, in both places. `status` SHALL print, for the
last 7 days, how many runs each place did and the median wait to start and time to the result. `check` SHALL print the mode of
the machine and the names of the suites with and without `here`.

#### Scenario: Both places
- **GIVEN** two cloud runs and one run here in the last 7 days
- **WHEN** `status` runs
- **THEN** one line has the count and both medians of each place

### Requirement: LR12 — The job has the environment of who asked, without the marks of another job
The job SHALL run in the checkout of the request, with its `PATH` and the other names of a fixed list, whoever launches it. It
SHALL NOT have the marks of another heavy job, so that it takes its own slot. The settings of `heavy-job` (state directory,
slots) SHALL stay.

#### Scenario: A request made inside a heavy job
- **GIVEN** a request made from a command that already holds a slot
- **WHEN** the suite starts here
- **THEN** it holds a slot of its own

#### Scenario: Started later by the pump
- **GIVEN** a request made with a directory of its own in `PATH`
- **WHEN** the pump, started with another `PATH`, launches the suite
- **THEN** the suite finds the tools of that directory

### Requirement: LR19 — A busy runner does not hold back the next run
The system SHALL keep in the cloud as many runs of a project at once as `runners_max` of the `cloud-tests` piece says (3 by default, 1 or
more). A queued run SHALL go to a runner of the project that is usable and has no run, the last used first; when there is none and
fewer than `runners_max` have a run, a new runner SHALL be launched. Each run SHALL keep its own deadline and its own result.

#### Scenario: Two requests at once
- **GIVEN** a project with a run in the cloud and `runners_max` 3
- **WHEN** other code is asked for
- **THEN** it answers SENT, on another runner, and the first run is not touched

#### Scenario: A free runner is used again
- **GIVEN** two runners, one of them without a run
- **WHEN** a request arrives
- **THEN** it goes to the free one and nothing is launched

#### Scenario: All of them busy
- **GIVEN** `runners_max` runs in the cloud
- **WHEN** a request arrives
- **THEN** it starts here if it can (LR2), or answers QUEUED

#### Scenario: One of them goes silent
- **GIVEN** two runners, and the run of one past its deadline
- **WHEN** the queue is settled
- **THEN** only that runner is given up, and the run of the other goes on

#### Scenario: Another one cannot be launched
- **GIVEN** a runner with a run, and a launch of a second one that fails
- **WHEN** a request arrives
- **THEN** the run waits in the queue (or starts here), it does not fail, and it goes to the first runner when that one is free

#### Scenario: Nobody needs the second one any more
- **GIVEN** two runners whose runs all have their results read, and nothing queued
- **WHEN** the pump has read the last result
- **THEN** the last used one stays and the other is archived
- **AND** the next `sweep` archives the last used one too, if it still has no run

### Requirement: LR20 — The queue forgets what nobody needs
A run that returns from the cloud to the queue SHALL be superseded when a newer request of the same suite, branch and kind can still give
a result. A run that returned, or waited longer than `outdated_after_min` (30), SHALL expire as `outdated` before it is sent when no branch
of the remote points to its commit and no `wait` waits for it, for one it replaced, or did in the last 10 minutes. Without an answer
from the remote, or when its waits cannot be known, it SHALL stay.

#### Scenario: The same code with another commit
- **GIVEN** a run queued for 31 minutes, and its branch amended to a commit with the same files
- **WHEN** the suite is asked for again, and then its turn comes
- **THEN** the request waits for that run, and the run is sent with the new commit

#### Scenario: Cut by the limit, with newer code already asked for
- **GIVEN** a run cut by the limit of the account, and a later request of its suite and branch
- **WHEN** it goes back to the queue
- **THEN** it is SUPERSEDED by the later one, and `wait` follows it

#### Scenario: The branch moved on and nobody waits
- **GIVEN** a run that returned to the queue, its branch two commits ahead, and no `wait` on it
- **WHEN** its turn comes
- **THEN** it expires as `outdated` and the next one is sent

#### Scenario: Somebody waits for it
- **GIVEN** the same run with a `wait` on it
- **WHEN** its turn comes
- **THEN** it is sent

#### Scenario: An app build
- **GIVEN** an app build that returned to the queue, with its branch gone and no `wait` on it
- **WHEN** its turn comes
- **THEN** it is sent, because its files are collected later

### Requirement: LR28 — A result says what machine it had
The result of a cloud run SHALL carry `machine`: the model of the processor, `busy_pct` (how much of it worked while the command ran) and
`taken_pct` (how much the host gave to others). The `DONE` line SHALL show both figures when the result has them, and SHALL stay as it was
for a result without them.

#### Scenario: A slow run
- **GIVEN** a run whose tests wait half of their time
- **WHEN** its result is read
- **THEN** the line says `cpu_busy_pct=48`, and whoever reads it knows that more tests at a time fit

#### Scenario: A result of before
- **GIVEN** a result without `machine`, or with something else in it
- **WHEN** it is read
- **THEN** the line is the one of before

### Requirement: LR29 — The map of this repository asks for what a change reaches
Every module of the `supervisor-lock` package SHALL be matched by an entry of `affected.map`, and a module of one of its
subpackages SHALL bring the tests of that subpackage and the ones that cross the package, not the whole suite. A changed test
file SHALL run itself; shared support of the tests SHALL still escalate to the full suite, and so SHALL a request with `--why`.
When several changes need the full suite, it SHOULD be asked once, on the tip of their union, without any of them waiting for it.

#### Scenario: A module of a subpackage with its own test
- **GIVEN** a change of `lib/supervisor/bounded/engine.py` and of one of its test files
- **WHEN** `cloud-tests affected` runs
- **THEN** it says AFFECTED, and the changed test file and the tests of `supervisor-lock` itself are in the list

#### Scenario: A module manifest
- **GIVEN** a change of one file of `global/modules/`
- **WHEN** `cloud-tests affected` runs
- **THEN** it says AFFECTED, and the installer tests are in the list
