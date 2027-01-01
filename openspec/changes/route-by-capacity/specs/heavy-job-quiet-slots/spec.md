## ADDED Requirements

### Requirement: LR21 — A job that hardly uses the processor leaves its place
With `quiet_extra_slots` above 0 (0 by default), the compile-and-test pool SHALL have that many slots more than its count, and a job SHALL be
admitted when it finds free slots and the weights of the running jobs that are not quiet, plus its own, do not exceed the count.
Every other rule (memory, disk, I/O, CPU, turn in the queue) SHALL apply as before.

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

### Requirement: LR23 — Quiet is measured, never supposed
A running job SHALL be quiet only when its tree used less than `quiet_job_max_cores` (0.5) threads over the last minute or more. One that
cannot be measured SHALL count as a job that uses the processor. A job that holds two slots SHALL be measured once.

#### Scenario: A job in a container
- **GIVEN** a running job that works through a container client
- **WHEN** another one waits
- **THEN** it counts as a job that uses the processor

#### Scenario: A job of weight 2
- **GIVEN** a running job with two slots
- **WHEN** what the jobs use is measured, for the count or for the CPU escape
- **THEN** its use is added once

### Requirement: LR22 — A wait names what it waits for
For the first job of the queue, `status` SHALL say the rule that holds it with its measured value and its limit, and for a full pool it SHALL
say which running jobs count and how much each one uses.

#### Scenario: Full pool
- **GIVEN** three running jobs that use the processor and one waiting
- **WHEN** `status` is asked
- **THEN** it says the three that count, with the threads each one uses
