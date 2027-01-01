# heavy-job-quiet-slots Specification

## Purpose

TBD - created by archiving change route-by-capacity. Update Purpose after archive.

## Requirements

### Requirement: LR21 — A job that hardly uses the processor leaves its place
With `quiet_extra_slots` above 0 (0 by default), the compile-and-test pool SHALL have that many slots more than its count, and a job SHALL be
admitted when it finds free slots and the weights of the running jobs that are not quiet, plus its own, do not exceed the count.
Every other rule (memory, disk, I/O, CPU, turn in the queue) SHALL apply as before. A job in a place that a lowered setting closed
SHALL go on counting until it ends.

#### Scenario: Two quiet jobs, somebody waiting
- **GIVEN** a count of 3, three running jobs, two of them quiet for a minute, and one waiting
- **WHEN** the waiting one looks again
- **THEN** it starts

#### Scenario: They work again
- **GIVEN** four running jobs, all of them using the processor
- **WHEN** another one waits
- **THEN** it waits until fewer than three of them use it, and none of the running ones is stopped

#### Scenario: Turned off
- **GIVEN** `quiet_extra_slots` 0
- **WHEN** jobs run and wait
- **THEN** admission is the same as before this change

#### Scenario: Turned off with jobs in the extra places
- **GIVEN** a count of 1 and two running jobs, the second one in the extra place
- **WHEN** `quiet_extra_slots` goes back to 0 and the first one ends
- **THEN** `status` still shows the second one, and who waits does not enter until it ends

### Requirement: LR23 — Quiet is measured, never supposed
A running job SHALL be quiet only when everything that hangs from its wrapper used, and waited for a processor to use, less than
`quiet_job_max_cores` (0.5) threads over the last minute or more. One whose use or wait cannot be measured, or without a readable
cgroup of its own, SHALL count, and so SHALL one that covers an emulator outside the semaphore. A job that holds two slots SHALL be measured once.

#### Scenario: A job without its turn
- **GIVEN** a full machine and a running job that used 0.1 threads over the last minute and waited for a processor for 0.6 more
- **WHEN** another one waits
- **THEN** it counts as a job that uses the processor

#### Scenario: A job without a cgroup of its own
- **GIVEN** a running job that was started as a plain child (no `systemd`, or `scope` false) and hardly uses the processor
- **WHEN** another one waits
- **THEN** it counts: the wait of its processes that ended is nowhere

#### Scenario: What a command leaves behind
- **GIVEN** a running job whose command only waits while a process whose parent ended keeps a thread busy
- **WHEN** what the jobs use is measured, for the count or for the CPU escape
- **THEN** the use of that process is in it

#### Scenario: A job in a container
- **GIVEN** a running job that works through a container client
- **WHEN** another one waits
- **THEN** it counts as a job that uses the processor, and for a whole minute after the client ends

#### Scenario: A job of weight 2
- **GIVEN** a running job with two slots
- **WHEN** what the jobs use is measured, for the count or for the CPU escape
- **THEN** its use is added once

### Requirement: LR22 — A wait names what it waits for
For the first job of the queue, `status` SHALL say the rule that holds it with its measured value and its limit, and when there is no room
for it, which running jobs count and how much each one uses and wants. An empty slot that nobody can take SHALL NOT be shown as free.

#### Scenario: Full pool
- **GIVEN** three running jobs that use the processor and one waiting
- **WHEN** `status` is asked
- **THEN** it says the three that count, with the threads each one uses

### Requirement: LR24 — A reserved first one does not keep a slot empty
A `run` of weight 2 or more, first of the compile-and-test queue with its turn reserved, SHALL enter with the slots there are once it has
seen some free, but not all of its own, for `reserved_partial_after_min` (10; 0 turns it off) in a row. The other rules SHALL be asked with
its whole weight, and the time in which one says no SHALL NOT count, save the pause after another start. While one says no, no short job
SHALL enter. A `hold` and a `--no-wait` try SHALL stay as before.

#### Scenario: Three slots, two long jobs
- **GIVEN** a count of 3, two running jobs, a reserved first one of weight 2, and four of weight 1 behind it
- **WHEN** ten minutes pass with one slot free
- **THEN** the first one enters with one slot, marked as one that gave slots back, and none of the four entered before it

#### Scenario: The slot is taken meanwhile
- **GIVEN** the same queue after five minutes
- **WHEN** the free slot is taken and then free again
- **THEN** the ten minutes start again

#### Scenario: Another rule says no
- **GIVEN** the same queue and too little memory for weight 2
- **WHEN** ten minutes pass
- **THEN** it does not enter, and `status` names that rule

#### Scenario: Short jobs one after another
- **GIVEN** the same queue and a short job that starts every 40 seconds in its own lane
- **WHEN** ten minutes pass
- **THEN** the lane closes until the first one has entered, which it does after one pause

### Requirement: LR25 — A job that works in a container is not called stalled
When the tree of a running job has a live container client, its `vitals` in `status` SHALL carry `container: true`, and its `verdict` SHALL be
`unknown` where it would have been `stalled`: what works there hangs from another process. The values of `verdict` SHALL stay the same three.

#### Scenario: A suite through `docker exec`
- **GIVEN** a job whose tree has used no CPU for an hour, with a live `docker exec` in it
- **WHEN** `status` is asked
- **THEN** it says that the job works in a container that cannot be measured from outside, and the supervision reads `unknown`

### Requirement: LR26 — A waiter goes on with the version that is installed
A job that waits in a queue SHALL load the program again, in the same process, once two looks in a row see another program, module or
configuration on disk. It SHALL keep its place, job id, environment and waiting time, and SHALL NOT be queued again in the ledger nor pass
again the guards that let it in. It SHALL stay with what it runs when the installed program does not load or does not say that it knows how
to go on. A job that runs already, and a `--no-wait` try, SHALL NOT change.

#### Scenario: A version installed while two jobs wait
- **GIVEN** a pool that is full, and two jobs waiting
- **WHEN** another version is installed
- **THEN** both run it before they enter, in the order in which they arrived, with the ticket and the job id they had

#### Scenario: A detached job
- **GIVEN** a detached job that waits, whose environment is only in its process
- **WHEN** another version is installed
- **THEN** its command gets that same environment, and `wait` answers with its exit code

#### Scenario: A version that cannot go on
- **GIVEN** a job that waits
- **WHEN** the installed program does not load, or is one from before this rule
- **THEN** the job keeps its place with the program it has, and enters when its turn comes

#### Scenario: The limit of the wait
- **GIVEN** a job with `--max-wait` of four seconds that has waited one
- **WHEN** it loads the program again
- **THEN** it leaves three seconds later, with the whole wait in the ledger

#### Scenario: The job that asked for a detached one ends
- **GIVEN** a detached job that waits, asked for by another job, and that has loaded the program again
- **WHEN** the job that asked for it ends, and what it left running is stopped
- **THEN** the detached one goes on waiting, and enters

#### Scenario: A stop while it loads
- **GIVEN** a job that is loading the program again
- **WHEN** it is told to stop
- **THEN** it leaves with the same code, record and turn to come back to as at any other moment of the wait

#### Scenario: A version that changes while it is tried
- **GIVEN** a job that is trying the installed program
- **WHEN** another one is put in its place before the job loads it
- **THEN** the job does not load what it has not tried

### Requirement: LR27 — A long job gives back the slots that others wait for
A `run` that has held two or more slots for `full_pool_hold_max_min` (30; 0 turns it off) SHALL give back all but its first, once, when a
job of its pool waits for a slot and would start with them. It SHALL keep them otherwise. Its command SHALL get no signal. A `hold` SHALL
never give any back, and `status` SHALL mark one of two or more slots `no-demote`. This replaces the condition of
`heavy-job-queue-fairness` that the job fills its pool.

#### Scenario: Two of three slots
- **GIVEN** a pool of 3, a job of weight 2 that has run for longer than the limit, and one of weight 1 in the third slot
- **WHEN** another job waits for a slot
- **THEN** it enters in the one that the first job gave back, and the first job runs on with one

#### Scenario: Who waits lacks memory
- **GIVEN** the same job of weight 2, a free slot, and a job that waits for memory
- **WHEN** the limit passes
- **THEN** the job of weight 2 keeps its two slots, and the same with no slot free, when the one that waits says only that it needs a slot

#### Scenario: Slots that make no room
- **GIVEN** a job of weight 2 that hardly uses the processor, whose slots do not count, and open places for more
- **WHEN** a job of weight 3 waits and the limit passes
- **THEN** the job of weight 2 keeps its two slots

### Requirement: LR29 — A job that writes to disk is not called stalled
The `vitals` of a running job SHALL carry `written_kib`: what its processes sent to disk since the last look, or null without a reading. A
job that would be `stalled` SHALL be `progressing` when that is 1 MiB or more, and `unknown` when it is less but not nothing or when it
cannot be told. On a system that does not count what a process writes, nothing SHALL change.

#### Scenario: A browser that saves pictures
- **GIVEN** a job with 4 % of a thread and no output for 19 minutes, whose processes save files
- **WHEN** `status` is asked
- **THEN** it says `progressing` and how much was written, and nobody takes it for a job to stop

#### Scenario: What cannot be told
- **GIVEN** the same job, and processes that cannot be read, a last look without a figure or of more than ten minutes ago with something
  written since, or no last look of a job that has written
- **WHEN** `status` is asked
- **THEN** it says `unknown`

#### Scenario: Nothing at all
- **GIVEN** a job without CPU, without output and without one more byte on disk since the last look
- **WHEN** `status` is asked
- **THEN** it says `stalled`, as before, also when it had written something and the last look was eleven minutes ago

### Requirement: LR30 — A slot is free as soon as its command ends
The process that watches over a scoped job SHALL never hold the lock of a slot that `sh` can name, not even between its birth and its
first instruction, so a job that ends at once leaves its slot free at that instant.

#### Scenario: The command ends before the watcher has run
- **GIVEN** a job whose command ends at once, and a watcher the machine has not given a turn yet
- **WHEN** somebody asks for the slot right after the command ends
- **THEN** it is free
