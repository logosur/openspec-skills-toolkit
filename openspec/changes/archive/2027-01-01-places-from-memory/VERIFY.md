# VERIFY — places-from-memory

State on 2027-01-01: implemented and measured; the full suite in the cloud and what can only be seen once installed are pending. Tests in `scripts/toolkit/tests/pieces/test_heavy_job_places.py`.

| Req | Proof required | Task | State |
|-----|----------------|------|-------|
| PM1 the count | `SlotCountTest` of `test_heavy_job.py`; `CountTest`, with the processor rule over six places | 1.1, 1.2 | passed |
| PM1 the work ends no later | the load test in the cloud, below; the replay | 5.1, 5.2 | passed |
| PM2 no pause with memory | `CoveredTest`, the pure function; `PauseTest`, the real program over made memory figures | 2.1 to 2.3 | passed |
| PM3 who uses the threads | `ThreadsTest` over made cgroups; once on the machine with a known load in a scope | 3.1, 3.2, 5.5 | passes |
| When the work ends | an hour on the machine before and one with six, below | 5.4 | passed |

## The load test (5.1)

Cloud, 4 threads, 880 s, commit `7d89a2b1`, margins written before it ran. The priorities were the nice values: the cgroups of that machine take the weights and share a core 1 to 1.
Seconds from asked to ended, mean of two passes; beside, the threads of 12 that the normal work got, of 9.5 it asked for.

| Batch | Places | Last | Median | Mean | Beside |
|-------|--------|------|--------|------|--------|
| mix | 3 | 66.8 | 38.3 | 38.1 | 7.96 |
| mix | 4 | 55.4 | 33.5 | 32.7 | 7.74 |
| mix | 6 | 47.6 | 32.0 | 30.1 | 7.48 |
| worst | 3 | 92.7 | 52.9 | 51.0 | 7.54 |
| worst | 4 | 89.2 | 54.0 | 50.9 | 7.48 |
| worst | 6 | 81.9 | 53.1 | 48.9 | 7.17 |

Six against the best of the others: last 0.86 and 0.92, median 0.96 and 1.00 (limit 1.05). The normal work beside takes 1.05 of its time in the worst one (limit 1.25). It passes, so D2
adds no brake by threads.

## The hour on the machine (5.4)

12 threads, 62.7 GiB. The places of processor work only; minutes, mean / median / longest. The jobs are the real ones, not the same in both hours.

| Hour | Asked | Entered | Wait | From asked to ended | Ended other than 0 |
|------|-------|---------|------|---------------------|--------------------|
| three places, and two more for quiet jobs in its last half | 9 | 6 | 16.3 / 16.9 / 25.8 | 38.5 / 26.1 / 103.9 | 3 of 6 |
| six | 20 | 18 | 0.8 / 0.2 / 9.0 | 11.7 / 2.0 / 62.8 | 5 of 17 |

With six: 30.8 GiB free at the least, 4.8 places in use on average, processor pressure 48 % on average and 78 % at the most, a queue in 29 of 156 looks. Nobody was ended for memory. Of the
five that ended badly, four gave a code of their own program and one was cut by its time limit: the tests of a change, ten files in one process, 674 of 803 tests in 30 minutes. That
one is no proof against six places: the same ten files had not ended after 15 minutes alone in a cloud session either, where the whole suite takes as long because it runs in parts.

## Joined, reviewed and installed (5.3 and 5.5)

Full suite in the cloud on the joined version: 7991 tests, 0 failures, 0 errors, 4 expected failures. Somebody who did not write it ran real jobs against the version before: with six
running and the number brought down to three and to one, nobody was ended and nobody entered until there was room; with the reading of memory absent, empty, cut or absurd the number
was never zero nor above six. What failed was a pressure file that is not text (`GAPS.md`, G26). Their own case, repeated on the corrected code, passes.

Installed 2027-01-01 13:06 and the fixed number taken away: `status` says 6. Fifteen minutes after, 30 looks: 6 places always, 5.5 held, 18.8 GiB free at the least and 27 on average,
processor pressure 55 to 71 % over five minutes. Nobody was ended for memory and no job of these places by its time limit. 7 to 12 waited: the processor was full, most of it by work outside the
queue (at 82 % only three of these jobs were running), and the pressure rule held the rest back, as it must.

The figures of `status` against the kernel, with the real jobs of that moment instead of a made load (loops that fill a processor are not run on this machine): the whole, 12 of 12 threads
against 11.9 by `/proc/stat`; the jobs, 0.85 as the mean of ten looks of half a second against 0.73 by the `cpu.stat` of their scopes over the same minute.
