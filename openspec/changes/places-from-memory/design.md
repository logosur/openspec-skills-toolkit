# Design — places-from-memory

`HJ` is `global/scripts/heavy-job`.

## Evidence map

FACT: read in the code or measured. INFERENCE: follows from facts.

- **F1 (FACT)** `auto_slot_count` is the lowest of `threads // 4` and `(MemTotal − 8 GiB) // 8 GiB`, at least 1; without `MemTotal`, the threads alone. On 12
  threads and 62 GiB: 3 and 6. On 8 threads and 15 GiB: 2 and 0, so 1.
- **F2 (FACT for the trace, INFERENCE for the use of 40 of its 67 jobs)** The jobs of a day, replayed with their own arrival, weight and length; when the threads do
  not reach, all go slower alike. Minutes:

  | Places | Mean wait | Longest wait | From asked to ended (mean) | The same, if each container job used four threads |
  |---|---|---|---|---|
  | 2 | 42.1 | 196 | 58.8 | 64.0 |
  | 3 | 6.2 | 87.5 | 23.0 | 24.5 |
  | 4 | 1.8 | 43 | 18.7 | 19.6 |
  | 6 | 0.4 | 15 | 17.5 | 18.5 |

  Three places and a limit by measured threads wait 6.1, and 5.1 with the limit at 150 %. Not in the replay: the peaks inside a job, and the time limits of the
  tests inside it.
- **F3 (FACT)** 88 jobs of more than 30 s, by the processor time that systemd wrote down for the unit of each: 64 under half a thread, 5 between half and two, 19
  over two, none over four. It is what the processes of the job used, not what they asked a container for: 36 of the 64 used less than 0.15, and most of those
  work in containers. All the containers of the machine together used 1.3 threads (median of 121 looks; 2.6 at the 90th percentile, 6.4 at most).
- **F4 (FACT)** The jobs run with a lower priority (`nice` 10) and, with `scope`, with a fifth of the processor share of a session. What a job does inside a
  container does not: the container is not in the cgroup of the job.
- **F5 (FACT)** The pause after a start exists because the memory of a job that has just started is not yet missing from `MemAvailable`. It cost 1.4 h in
  254 waits with two and three places. With more places there are more starts one after another.
- **F6 (FACT)** A job in its pause is known by the time its slot was taken: `claim_slots` stamps the lock file. The json of the slot comes after the command has
  started, up to 30 s later. `--need-memory` travels in the ticket of who waits, and is in neither.
- **F7 (FACT)** Each job and each container has a cgroup with the processor it has used, and so has each session when `session_scopes` is on. Reading all of
  them takes some milliseconds. Counters of a cgroup start again when it is made again.

## What known projects do

- **Kubernetes** admits by what each pod requests, memory first because it cannot be taken back, and lets the processor be promised several times over:
  a full processor slows, a full memory kills. PM1, and setting apart in PM2 what was promised and is not yet used.
- **HTCondor** tells the load of its own jobs from that of the owner of the machine. PM3.
- **Ninja and Make** stop at a load limit. Here the load is mostly work that is not in the queue, and waiting does not make it go away (F2).

## Decisions

- **D1 — Memory decides, threads cap.** Voted 2-1 by a panel of three, after a first vote for admission by measured threads that the replay (F2) and an
  independent review did not support. `THREADS_PER_SLOT` goes from 4 to 2: no machine gets more places than half its threads (32 on 64, 30 if it has 250 GiB).
  Without a reading of the memory there is nothing to decide with, so the count stays at one place for every four threads. `here` of `cloud-tests` follows
  the same count: a machine that may run two jobs at once may try a suite.
- **D2 — The number is the one that ends first, and the brake is measured.** The load test (PM1, last scenario) compares a place for every four, three and two
  threads. If the batch ends earlier with fewer places by more than the margin, the number of threads for each place is the one that wins. If it is only when every job
  rises at once that more places lose, or that the work beside them suffers, a brake is specified and added: beyond a quarter of the threads, a place
  opens only while the jobs of the queue keep fewer threads busy than there are places for; a job that cannot be measured (one that works in a container) counts as busy, as it
  does in the CPU escape. The margins are in `tasks.md`, written before the test runs.
- **D3 — The pause (PM2).** `left = available − Σ (jobs in their pause: the larger of 8 GiB × places and the declared need)`. The pause is skipped when `left` reaches the largest of
  8 GiB × places, minimum × places, and declared need + reserve, all of the one that waits: the rules it would meet after the pause. It needs the memory rule: with the minimum at 0
  the pause stays. No setting: a machine without that much memory keeps its pause by itself.
  - What a job may take is in the stamp of its slot from the moment it takes it: the places it asked for (not those it got) and its need. A stamp of an older version
    counts one place for each slot.
  - Between taking a slot and stamping it there is an instant in which others read the stamp of the one before. Nobody of the same queue looks then: who takes a slot keeps its
    turn until it has stamped it. A held slot with the stamp of a dead process is not taken for that instant, because a process that outlived its job leaves the same mark,
    and would hold the queue in the pause for as long as it lives.
  - A first waiter that is in the pause is not passed, as today: a lighter one that started would begin its pause again.
- **D4 — Who uses the threads (PM3)** comes from the cgroups, with no process launched: jobs (`heavy-job-*`), sessions (`claude-session-*.scope`), and the
  containers of Docker in its two layouts, `system.slice/docker-<id>.scope` and `docker/<id>`. Another engine is in the rest. The tree is `/sys/fs/cgroup`, or
  `$HEAVY_JOB_CGROUP_TOP` in the tests. A cgroup inside another that already counts is not counted again.
  - Busy is the time of the root cgroup, which leaves out idle and waiting for a disk; without it, the same from `/proc/stat`.
  - A cgroup that appears between the two looks counts all it has used; one that goes away, and one whose counter goes back, are in the rest. No figure is below 0.
  - Sessions are added by project: the repository of the directory of their `claude` process, so two sessions or two worktrees of one are one line. That name is the only thing
    asked to another program (`git`).
  - A session without a scope of its own is in the rest, and the text of the rest says so. A job without one is in the figure of its session. What the containers
    of a job use is in the line of the containers, and the line says so.
- **D5 — Two looks, half a second apart,** in the same `status`. Nothing is stored, so there is no old look to distrust. Only the command looks: a waiter that builds
  the same state does not.
- **D6 — Nothing changes for who fixes the count by hand.** `default_slots` with a number, `$HEAVY_JOB_SLOTS` and the `slots` file are as before.

## Risks

- More jobs at once share the same threads, so each may take longer. The load test and an hour on the machine look at when the work ends. Undone with a
  number in `default_slots`, without restarting anything.
- A suite with time limits of a second or two may fail on a full machine. It ends its job like any other failure, so the jobs that end other than 0 are counted before and
  after, and the new ones are read.
- A job that grows past 8 GiB after it starts: the memory rules (pressure, minimum, `memory_high`) act as before.
- A job that asked for every place there was, to be alone, now shares the machine unless it asks for more. The rule says so.
