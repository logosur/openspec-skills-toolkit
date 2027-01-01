# Design — places-from-memory

`HJ` is `global/scripts/heavy-job`.

## Evidence map

FACT: read in the code or measured. INFERENCE: follows from facts.

- **F1 (FACT)** `auto_slot_count` is the lowest of `threads // 4` and `(MemTotal − 8 GiB) // 8 GiB`, at least 1. On 12 threads and 62 GiB: 3 and 6. On 8
  threads and 15 GiB: 2 and 0, so 1.
- **F2 (FACT, measured)** The same 67 jobs of a day, replayed with their own arrival, weight and length. Mean and longest wait, in minutes: 2 places 42.1
  and 196; 3 places 6.2 and 87.5; 4 places 1.8 and 43; 6 places 0.4 and 15; 8 places 0.2 and 0.3. Three places and a limit by measured threads: 6.1 and
  87.5; with the limit at 150 %, 5.1. For 40 of the 67 the use was supposed from their kind, and neither the peaks inside a job nor the time limits of the
  tests inside it are in the replay.
- **F3 (FACT, measured)** 88 jobs of more than 30 s: 64 under half a thread, 5 between half and two, 19 over two, none over four.
- **F4 (FACT)** The jobs run with a lower priority (`nice` 10) and, with `scope`, with a fifth of the processor share of a session. What a job does inside a
  container does not: the container is not in the cgroup of the job.
- **F5 (FACT)** The pause after a start exists because the memory of a job that has just started is not yet missing from `MemAvailable`. It cost 1.4 h in
  254 waits with two and three places. With more places there are more starts one after another.
- **F6 (FACT)** A job in its pause is known by the time its slot was taken. `--need-memory` travels in the ticket of who waits, and is not in the json of
  who has the slot.
- **F7 (FACT)** Each session, each job and each container has a cgroup with the processor it has used. Reading all of them takes some milliseconds.

## What known projects do

- **Kubernetes** admits by what each pod requests, memory first because it cannot be taken back, and lets the processor be promised several times over:
  a full processor slows, a full memory kills. PM1.
- **HTCondor** tells the load of its own jobs from that of the owner of the machine. PM3.
- **Ninja and Make** stop at a load limit. Here the load is mostly work that is not in the queue, and waiting does not make it go away (F2).

## Decisions

- **D1 — Memory decides, threads cap.** Voted 2-1 by a panel of three, after a first vote for admission by measured threads that the replay (F2) and an
  independent review did not support. `THREADS_PER_SLOT` goes from 4 to 2: no machine gets more places than half its threads.
- **D2 — What the third member asked for** is a brake by the threads that the jobs of the queue use themselves, for places beyond a quarter of the threads. It
  is added only if the load test (PM1, last scenario) shows that it is needed. The limits are written before the test runs, in `tasks.md`.
- **D3 — No pause with memory (PM2)** counts 8 GiB, the size of a place, for each place of the one that waits and of every job in its pause, or what it
  declared with `--need-memory` if that is more. It needs the memory rule: with the minimum at 0 (the rule off) the pause stays as it was. No setting: a
  machine without that much memory keeps its pause by itself. The json of a slot carries `need`, a percentage, as the ticket does. A holder whose json
  cannot be read counts one place.
- **D4 — Who uses the threads (PM3)** comes from the cgroups, with no process launched: jobs (`heavy-job-*`), sessions (`claude-session-*.scope`), and
  containers (`docker-*.scope`). A cgroup inside another that already counts is not counted again. What is busy and belongs to nobody is the rest, never below 0. A session is
  named by its project, the directory of its `claude` process. What the containers of a job use is in the line of the containers, and the line says so.
- **D5 — Two looks.** `status` keeps its last look in a small file and compares with it if it is between 10 and 120 seconds old; otherwise it looks twice, half
  a second apart. Only the command looks: a waiter that builds the same state does not.
- **D6 — Nothing changes for who fixes the count by hand.** `default_slots` with a number, `$HEAVY_JOB_SLOTS` and the `slots` file are as before.

## Risks

- More jobs at once share the same threads, so each may take longer. The replay does not see it; the load test and an hour on the machine do. Undone with a
  number in `default_slots`, without restarting anything.
- A suite with time limits of a second or two may fail on a full machine. Exits by time limit are counted before and after.
- A job that grows past 8 GiB after it starts: the memory rules (pressure, minimum, `memory_high`) act as before.
