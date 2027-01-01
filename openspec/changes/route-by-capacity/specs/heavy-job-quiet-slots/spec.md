## ADDED Requirements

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
