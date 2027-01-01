# heavy-job-places Specification

## Purpose

TBD - created by archiving change places-from-memory. Update Purpose after archive.

## Requirements

### Requirement: PM1 — The memory decides how many jobs run at once
Without a fixed number, the places of the compile-and-test pool SHALL be one for every 8 GiB of installed memory once 8 GiB are set apart, and never more
than one for every two threads nor fewer than one; a system that does not say its memory SHALL have one for every four threads. A fixed number SHALL be used
as it is. The rules that hold a job for the memory, the disk or the processor at that moment SHALL stay as they are.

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

#### Scenario: The installed memory cannot be read
- **GIVEN** a machine of 12 threads that does not say how much memory it has
- **WHEN** the places are counted
- **THEN** there are 3, as before

#### Scenario: Few threads and much memory
- **GIVEN** a machine of 4 threads and 24 GiB, and `here` of `cloud-tests` at `auto`
- **WHEN** the places are counted
- **THEN** there are 2, and a suite may be tried there when the cloud has a queue

#### Scenario: A fixed number
- **GIVEN** the first machine with `default_slots` at 3
- **WHEN** the places are counted
- **THEN** there are 3

#### Scenario: A full processor still holds who waits
- **GIVEN** 6 places with 4 jobs past their pause, 40 GiB available, `admission_cpu_some_max_pct` at 75 and a processor pressure of 90 %
- **WHEN** a fifth job waits
- **THEN** it waits, and the reason is the processor

#### Scenario: The same work ends no later
- **GIVEN** a batch of jobs in the proportions measured, beside work of normal priority, with the processor rule off
- **WHEN** it runs with one place for every four, every three and every two threads
- **THEN** with one for every two, neither the last job nor the median one ends more than 5 % later than with the best of the others

#### Scenario: Jobs that rise together
- **GIVEN** a batch in which every job is calm at first and then as busy as the busiest measured, half of them inside containers
- **WHEN** it runs with the same three numbers of places
- **THEN** the same holds, and the work of normal priority beside it takes at most 1.25 times what it takes with one for every four

### Requirement: PM2 — No pause after a start when the memory is there
A job SHALL NOT wait for the pause after another start when, once 8 GiB for each place asked for by the jobs still in that pause, or what they declared if more,
are taken from the available memory, what is left covers 8 GiB for each of its own places and passes its own memory rules. Otherwise, or with the memory rule
off, the pause SHALL stay as it was. As before, the start of a job of the rest group does not count for one that compiles or tests.

#### Scenario: Enough for both
- **GIVEN** 35 GiB available, a memory minimum of 2.5 GiB, and a job of one place that started 5 seconds ago
- **WHEN** a job of one place waits with a place for it
- **THEN** it starts at once

#### Scenario: Several starts in a row
- **GIVEN** 35 GiB available and three jobs of one place that started in the last 20 seconds
- **WHEN** a job of two places waits with places for it
- **THEN** it waits for the pause: 11 GiB are left and it may take 16

#### Scenario: Two jobs that declare much memory
- **GIVEN** a machine of 62 GiB with 38 GiB available, a reserve of 15 %, and a job with `--need-memory 30` that started 5 seconds ago
- **WHEN** another one with `--need-memory 30` waits
- **THEN** it waits for the pause: 19.4 GiB are left, and its need and the reserve are 27.9

#### Scenario: A job that has taken its place and has not launched its command yet
- **GIVEN** the same machine, and a job with `--need-memory 30` that took its place a second ago and has no json
- **WHEN** another one with `--need-memory 30` waits
- **THEN** it waits for the pause: the need of the first one is already known

#### Scenario: A job that entered with fewer places than it asked for
- **GIVEN** 20 GiB available and a job that asked for two places and entered with one 5 seconds ago
- **WHEN** a job of one place waits with a place for it
- **THEN** it waits for the pause: the first one may take 16 GiB

#### Scenario: The first one waits for the pause
- **GIVEN** 20 GiB available, a job of one place that started 5 seconds ago, a first waiter of two places, and a job of one place behind it that has waited 15 minutes
- **WHEN** there are places for both
- **THEN** the one behind does not pass it: both go in the order they came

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
`heavy-job status` SHALL say how many threads of the machine are busy, without idle nor waiting for a disk, and how many belong to the jobs of the queue, to the sessions
of each project, to the containers, and to the rest. Its JSON SHALL carry the same figures in `threads`. Nothing SHALL be counted twice nor be below zero, and a
figure that cannot be read SHALL be left out of the text and null in the JSON.

#### Scenario: A session that runs its tests by hand
- **GIVEN** 12 threads, 9 of them busy: 1 in a job, 4 in the sessions of one project, 1 in that of another, 2 in containers and 1 in something else
- **WHEN** `status` is asked
- **THEN** it says 9 of 12, jobs 1, sessions 5 with the two projects and their 4 and 1, containers 2, rest 1

#### Scenario: Two sessions of one project
- **GIVEN** a session in a repository that uses 1 thread, and another in a worktree of it that uses 2
- **WHEN** `status` is asked
- **THEN** the project has one line, with 3

#### Scenario: Sessions without a scope of their own
- **GIVEN** a machine where no session has a cgroup of its own
- **WHEN** `status` is asked
- **THEN** the sessions are null in the JSON, and the text of the rest says that they are in it

#### Scenario: A job launched from another job, and a container inside another
- **GIVEN** a test job that uses 2 threads and a light job it launched that uses 1, side by side, and a container that uses 2, one of them in a container inside it
- **WHEN** `status` is asked
- **THEN** the jobs count 3 and the containers 2

#### Scenario: The two layouts of the containers
- **GIVEN** a container that uses 2 threads, in `system.slice/docker-<id>.scope` or in `docker/<id>`
- **WHEN** `status` is asked
- **THEN** the containers count 2 in both

#### Scenario: No containers to read
- **GIVEN** a system without cgroups of containers
- **WHEN** `status` is asked
- **THEN** the text does not name them, the JSON has null for them, and the other figures are there

#### Scenario: Something starts, ends or starts again between the looks
- **GIVEN** a job that starts, another that ends and a container whose counter goes back, between the two looks
- **WHEN** `status` is asked
- **THEN** the first counts what it has used, the other two are in the rest, and no figure is below zero nor do they add up to more than what is busy

#### Scenario: A waiting job does not look
- **GIVEN** a job in the queue, which builds the same state every few seconds
- **WHEN** it looks at the queue
- **THEN** it does not read who uses the threads, and `status` takes at most a second more than before
