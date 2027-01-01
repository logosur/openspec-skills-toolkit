# Proposal — places-from-memory

## Why

`heavy-job` takes a place for every four threads of the machine, or for every 8 GiB of memory, whichever gives less. Measured for two days on
a machine of 12 threads and 62 GiB:

- The processor gave three places and the memory six. Of 88 finished jobs of more than 30 seconds, 64 used less than half a thread, 19 more than
  two and none more than four: a place for every four threads is the size of the largest job, not of the usual one.
- Somebody waited for 673 minutes of a day. 46.9 hours of waiting were for a place, 1.4 for the pause after another start, and nearly none for memory,
  disk or processor. The free memory was never under 32 GiB.
- Replaying that day, a job ends 58.8 minutes after it is asked for with two places, 23.0 with three, 18.7 with four and 17.5 with six (means, with every job
  slowed when the threads do not reach). Letting jobs in by the threads they really use, on top of three places, hardly improves on three: while somebody
  waited, about nine of the twelve threads belonged to work outside the queue.

What counts is when the work ends, not how long it waits.

## Current and expected behaviour

| Situation | Today | After this change |
|---|---|---|
| 12 threads, 62 GiB | 3 places | 6 places |
| 8 threads, 15 GiB | 1 place | 1 place |
| 4 to 7 threads, 24 GiB or more | 1 place | 2 or 3, and `cloud-tests` may try a suite there when the cloud has a queue (`here: auto`) |
| A system that does not say its memory | a place for every four threads | the same |
| A job starts 5 s after another one, and the free memory covers both | it waits for the rest of 45 s | it starts |
| The same with little free memory | it waits | it waits |
| Somebody asks who is using the processor | `status` names the jobs | it also names the sessions of each project, and the containers |

## What Changes

- **The memory decides the places.** The count by threads stays as a safety cap, at two threads for each place instead of four.
- **No pause after a start when the memory is there**: once what the jobs that have just started may still take is set apart, what is left passes every
  memory rule of the one that waits.
- **`status` says who keeps the threads busy**: the jobs of the queue, the sessions of each project, the containers and the rest.

The rules that stop a job for what is happening now stay as they are: free memory, memory pressure, disk, and the wait for the processor. The last one is off in
the shipped config (`admission_cpu_some_max_pct`), so there the only brake for the processor is the number of places: the load test runs without it.

## Scope

Included: `heavy-job`, its rule, the behaviour contracts, their tests, and a short load test that runs in the cloud.

Excluded: letting jobs in by the threads measured, or by what earlier runs used (see `design.md`); stopping or slowing a running job; the cloud; the
number of places of the light and short lanes; the weight a job declares.
