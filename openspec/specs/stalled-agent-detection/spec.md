# stalled-agent-detection Specification

## Purpose

TBD - created by archiving change detect-stalled-child-agents. Update Purpose after archive.

## Requirements

### Requirement: The session that launched a task reviews it

Each live helper or background command that does not run a test or a build SHALL become due for review `task_review_min`
minutes after its goal was first asked for and every `task_review_min` after, whether or not it advanced
(`bounded-background-work` adds an earlier one and the audit of a test). Its session SHALL be told, with one text for all:
time alive, minutes in waits, newest progress, what it does now, and hints of a loop or a dead task. `0` SHALL turn it off.

#### Scenario: Helper that chains waits

- **GIVEN** a child session with a helper alive for 15 minutes whose last progress was 6 minutes ago
- **WHEN** its watcher looks
- **THEN** that session is woken with the time of the last progress, and the supervisor is told nothing

#### Scenario: Helper that advances

- **GIVEN** a helper that keeps writing files
- **WHEN** 15 and 30 minutes go by, with a review recorded in between
- **THEN** a review is asked for both times

#### Scenario: Long test

- **GIVEN** a helper that has been running a test for 40 minutes, within the limit of that test
- **WHEN** the session's watcher and the supervisor's look
- **THEN** nobody is told anything; past that limit both are (`bounded-background-work`, R2)

#### Scenario: The same order in a loop

- **GIVEN** a helper that writes files and repeats the same command
- **WHEN** its review is due
- **THEN** the text carries the hint of a loop

### Requirement: Waiting is not running a test

A machine queue and a wait SHALL NOT count as a test or a build. The watchers of the supervision (`supervisor-lock wait`,
`wait-closer` and `review --watch`) SHALL NOT be judged by age; a helper that chains them, and a wait through `heavy-job
wait` or `cloud-tests wait`, SHALL be a task.

#### Scenario: Helper queued for a slot

- **GIVEN** a helper whose test has been waiting in the machine queue for 15 minutes
- **WHEN** the watcher of its session looks
- **THEN** its review is due

### Requirement: A review is recorded with content

`supervisor-lock review --task` SHALL ask for what the task is doing, whether it is what was ordered, a verdict
(`correcto`, `bucle`, `zombi`, `atascada`) and what was done, and SHALL refuse empty, generic or repeated text, and any
answer the machine or a lack of progress contradicts (`bounded-background-work`). Without
`--task` it SHALL list the live tasks and change no clock.

#### Scenario: Generic record

- **GIVEN** a review that is due
- **WHEN** it is recorded with «todo bien»
- **THEN** it is refused and stays due

### Requirement: A turn does not end with unattended background work

The `Stop` hook SHALL hold a turn that ends with a review due, or with live background work and no watcher, and SHALL let
it end after `waits_stop_blocks_max` times. An error of the hook SHALL neither hold a turn nor wake a session.

#### Scenario: Live task without a watcher

- **GIVEN** a session with a live helper and no watcher
- **WHEN** it ends its turn three times
- **THEN** it is held twice, with the command that arms the watcher, and let go the third time

#### Scenario: The command fails

- **GIVEN** a `supervisor-lock` that ends with an error
- **WHEN** the watcher hook runs it
- **THEN** the hook ends with 0

### Requirement: The supervisor is the backup

The supervision watcher SHALL emit `TASKREVIEW` for the supervisor's own tasks, and `TASKOVERDUE` for a session that
left a review unattended for `task_review_grace_min` minutes, or that owes the answer of work past its limit (`bounded-background-work`, R9).

#### Scenario: Child that does not attend

- **GIVEN** a review of a child session that was due at 15 minutes and that nobody answered
- **WHEN** the supervisor's watcher polls every minute
- **THEN** one line names that session at 25, and none before

### Requirement: A session that only waits is signalled

The watcher SHALL emit one `WAITLOOP` line per episode when the own thread of a session made no progress (a file written,
a commit, a work command finished) for `stall_window_min` minutes, spent at least `stall_wait_share` of them in wait
commands and is in one now. The line SHALL say what it waits for and since when, and say so when it is the heavy-job
queue.

#### Scenario: Waits in pieces

- **GIVEN** a session that only chains waits of three minutes in the foreground
- **WHEN** the watcher polls, and polls again after being armed anew
- **THEN** the first poll emits one `WAITLOOP` and the second none

#### Scenario: Real work is not a wait

- **GIVEN** a session waiting for a long test that holds a slot, one that commits, or one with an open dialog
- **WHEN** the watcher polls
- **THEN** none of them is signalled

### Requirement: A run being requested is not a dead wait

A command whose shell is still running `cloud-tests request` SHALL NOT be classified as a dead wait.

#### Scenario: Request before the wait

- **GIVEN** a command that requests a run and then waits, whose text cites a finished run
- **WHEN** it is classified while the request is alive
- **THEN** it is live

### Requirement: The newest progress is available on demand

`supervisor-lock waits --agents` SHALL print one line per live thread with its state, its newest progress and what it
waits for, and change nothing.

#### Scenario: Listing

- **GIVEN** a helper that only waits and one that wrote a file four minutes ago
- **WHEN** the command runs
- **THEN** the first line says `WAITLOOP` and the second `ACTIVE` with that file as its newest progress

### Requirement: A timeout does not count the queue

`heavy-job-gate` SHALL deny a command that puts `heavy-job run|hold` under a `timeout`, directly or through a shell
script it runs, unless the run has `--max-wait`, `--no-wait` or `--detach`. Only the subcommand of the script being run
counts.

#### Scenario: Script that asks for its slot

- **GIVEN** a script whose `capture` subcommand runs `heavy-job run` and whose `list` does not
- **WHEN** `timeout 900 bash script capture x` and `timeout 60 bash script list` are launched
- **THEN** the first is denied, naming the alternatives, and the second passes
