# Proposal — places-from-memory

## Why

`heavy-job` takes a place for every four threads of the machine, or for every 8 GiB of memory, whichever gives less. Measured for two days on
a machine of 12 threads and 62 GiB:

- The processor gave three places and the memory six. Of 88 finished jobs of more than 30 seconds, 64 used less than half a thread, 19 more than
  two and none more than four: a place for every four threads is the size of the largest job, not of the usual one.
- Somebody waited for 673 minutes of a day. 46.9 hours of waiting were for a place, 1.4 for the pause after another start, and nearly none for memory,
  disk or processor. The free memory was never under 32 GiB.
- Replaying that day, the mean wait is 42 minutes with two places, 6.2 with three, 1.8 with four and 0.4 with six. Letting jobs in by the threads they
  really use, on top of three places, leaves it at 6.1: while somebody waited, about nine of the twelve threads belonged to work outside the queue.

## Current and expected behaviour

| Situation | Today | After this change |
|---|---|---|
| 12 threads, 62 GiB | 3 places | 6 places |
| 8 threads, 15 GiB | 1 place | 1 place |
| A job starts 5 s after another one, and the free memory covers both | it waits for the rest of 45 s | it starts |
| The same with little free memory | it waits | it waits |
| Somebody asks who is using the processor | `status` names the jobs | it also names each session, and the containers |

## What Changes

- **The memory decides the places.** The count by threads stays as a safety cap, at two threads for each place instead of four.
- **No pause after a start when the memory is there**: what each job that has just started may still take, and the one that waits, fit in what is free.
- **`status` says who keeps the threads busy**: the jobs of the queue, each session, the containers and the rest.

The rules that stop a job for what is happening now stay as they are: free memory, memory pressure, disk, and the wait for the processor.

## Scope

Included: `heavy-job`, its rule, the behaviour contracts, their tests, and a short load test that runs in the cloud.

Excluded: letting jobs in by the threads measured, or by what earlier runs used (see `design.md`); stopping or slowing a running job; the cloud; the
number of places of the light and short lanes; the weight a job declares.
