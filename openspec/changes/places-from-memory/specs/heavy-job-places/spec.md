# heavy-job-places

## ADDED Requirements

### Requirement: PM1 — The memory decides how many jobs run at once
Without a fixed number, the places of the compile-and-test pool SHALL be one for every 8 GiB of installed memory once 8 GiB are set apart, and never more
than one for every two threads nor fewer than one. A fixed number SHALL be used as it is. The rules that hold a job for the memory, the disk or the
processor at that moment SHALL stay as they are.

#### Scenario: Plenty of memory for its threads
- **GIVEN** a machine of 12 threads and 62.7 GiB, and no fixed number
- **WHEN** the places are counted
- **THEN** there are 6

#### Scenario: A small machine
- **GIVEN** a machine of 8 threads and 15.3 GiB
- **WHEN** the places are counted
- **THEN** there is 1, as before

#### Scenario: More memory than threads
- **GIVEN** a machine of 8 threads and 64 GiB
- **WHEN** the places are counted
- **THEN** there are 4: half its threads

#### Scenario: A fixed number
- **GIVEN** the first machine with `default_slots` at 3
- **WHEN** the places are counted
- **THEN** there are 3

#### Scenario: A full processor still holds who waits
- **GIVEN** 6 places with 4 jobs, `admission_cpu_some_max_pct` at 75 and a processor pressure of 90 %
- **WHEN** a fifth job waits
- **THEN** it waits, and the reason is the processor

#### Scenario: Jobs that start calm and then rise together
- **GIVEN** a machine with a job in every place, each calm at first and then with four busy processes, beside work of normal priority
- **WHEN** the same batch runs with one place for every four threads and with one for every two
- **THEN** with more places the batch does not end later, and the work beside it takes at most a quarter more time than with fewer

### Requirement: PM2 — No pause after a start when the memory is there
A job SHALL NOT wait for the pause after another start when the available memory covers 8 GiB for each of its places and for each place of every job still
in its pause, counting for a job what it declared with `--need-memory` if that is more. Otherwise, or with the memory rule off, the pause SHALL stay as it was.

#### Scenario: Enough for both
- **GIVEN** 35 GiB available, a memory minimum of 2.5 GiB, and a job of one place that started 5 seconds ago
- **WHEN** a job of one place waits with a place for it
- **THEN** it starts at once

#### Scenario: Several starts in a row
- **GIVEN** 35 GiB available and three jobs of one place that started in the last 20 seconds
- **WHEN** a job of two places waits with places for it
- **THEN** it waits for the pause: the five places may take 40 GiB

#### Scenario: Two jobs that declare much memory
- **GIVEN** a machine of 62 GiB with 35 GiB available, and a job with `--need-memory 30` that started 5 seconds ago
- **WHEN** another one with `--need-memory 30` waits
- **THEN** it waits for the pause: both may take 37.2 GiB

#### Scenario: A small machine
- **GIVEN** 12 GiB available and a job that started 5 seconds ago
- **WHEN** another one waits with a place for it
- **THEN** it waits for the rest of the pause, as before

#### Scenario: The memory rule is off
- **GIVEN** a memory minimum of 0, 35 GiB available, and a job that started 5 seconds ago
- **WHEN** another one waits
- **THEN** it waits for the rest of the pause, as before

#### Scenario: The memory cannot be read
- **GIVEN** a system that does not say how much memory is available
- **WHEN** a job waits 5 seconds after another start
- **THEN** it waits for the rest of the pause, as before

### Requirement: PM3 — status says who keeps the threads busy
`heavy-job status` SHALL say how many threads of the machine are busy and how many belong to the jobs of the queue, to each session by its project, to the
containers, and to the rest, which is never below zero. Its JSON SHALL carry the same figures in `threads`. Nothing SHALL be counted twice, and a figure
that cannot be read SHALL be left out of the text and null in the JSON.

#### Scenario: A session that runs its tests by hand
- **GIVEN** 12 threads, 9 of them busy: 1 in a job, 4 in the session of one project, 1 in that of another, 2 in containers and 1 in something else
- **WHEN** `status` is asked
- **THEN** it says 9 of 12, jobs 1, sessions 5 with the two projects and their 4 and 1, containers 2, rest 1

#### Scenario: A job inside another job
- **GIVEN** a job that uses 2 threads, 1.5 of them in the cgroup of a job it launched inside its own
- **WHEN** `status` is asked
- **THEN** the jobs count 2

#### Scenario: No containers to read
- **GIVEN** a system without cgroups of containers
- **WHEN** `status` is asked
- **THEN** the text does not name them, the JSON has null for them, and the other figures are there

#### Scenario: A look from long ago
- **GIVEN** a last look of 10 minutes ago
- **WHEN** `status` is asked
- **THEN** it does not compare with it: it looks twice, and answers in less than 2 seconds more than before
