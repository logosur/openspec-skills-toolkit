## RENAMED Requirements

- FROM: `### Requirement: Fairness never changes arrival order or memory admission`
- TO: `### Requirement: Fairness bends arrival order only within stated bounds and never memory admission`

## MODIFIED Requirements

### Requirement: Fairness bends arrival order only within stated bounds and never memory admission
No mechanism SHALL move a waiting ticket ahead of an older one, change a job's weight, or admit a job the memory, settle
and pressure rules would not admit, except the bounded pass-by, kept turn and demotion of `heavy-job-queue-fairness`.
A yielded job SHALL take a new ticket at the tail of its pool's queue. Priority SHALL remain only the developer's order
(`heavy-job priority`, `--priority-order`), and a priority ticket SHALL never be passed nor overtaken by a kept turn.

#### Scenario: The yielded job goes to the tail
- **GIVEN** jobs W1 (queued 09:20) and W2 (queued 10:00) waiting, and a resumable holder that yields at 14:00
- **WHEN** the queue is read after the yield
- **THEN** the order is W1, W2, then the yielded job

#### Scenario: Admission still applies to the head
- **GIVEN** the yielded job is at the head and available memory is below its weight times the threshold while another
  job runs
- **WHEN** it probes the slots
- **THEN** it is not admitted and keeps waiting

#### Scenario: A passing job still needs its own admission
- **GIVEN** a weight-1 ticket that waited 30 min behind a weight-2 head that cannot start, one free slot, another job
  running and MemAvailable below the weight-1 threshold
- **WHEN** the weight-1 ticket polls
- **THEN** it is not admitted and keeps waiting with reason `memory`

#### Scenario: Within the defaults arrival order holds
- **GIVEN** the default configuration and waiters that have all waited less than `pass_after_min`
- **WHEN** they start
- **THEN** they start in arrival order, as before this change
