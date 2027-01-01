# Tasks — places-from-memory

Each task ends with its test, seen red first. Tests in `scripts/toolkit/tests/pieces/test_heavy_job_places.py` unless another file is named.

## 1. Places
- [x] 1.1 Two threads for each place, and four when the memory cannot be read (D1): the scenarios of PM1. Tests that change because the count does: the table of
  `test_heavy_job.py::SlotCountTest` (12 threads and 62 GiB, 3 → 6; 32 and 62, 6; 64 and 250, 16 → 30; 8 and 31, 2; 8 and 15.3, 1; 32 and 4, 1) and
  `test_a_missing_or_wrong_value_is_auto` (3 → 6)
- [x] 1.2 `here` of `cloud-tests` with 4 threads and 24 GiB, and with one place

## 2. Pause
- [x] 2.1 The stamp of a slot carries the places asked for and the need; `slot_holders` reads them and counts a job once (D3)
- [x] 2.2 `resource_block` skips the pause when what is left covers the one that waits (`pause_covered`), for who waits, for the pass-by and for `status`. No test
  changes: `admission_block` itself is as it was
- [x] 2.3 A first waiter in the pause is not passed

## 3. status
- [x] 3.1 One look at the cgroups and the comparison of two (D4, D5)
- [x] 3.2 The text, and `threads` in the JSON: `total`, `busy`, `jobs`, `sessions`, `by_project` (`project`, `threads`), `containers`, `rest`, `seconds`

## 4. Say
- [x] 4.1 Docstring, rule (what a place means now, and that to be alone a job asks for more places than there are), module notes, README, new behaviour contracts
  (the existing ones stay true as written)

## 5. Prove
- [ ] 5.1 Load test in the cloud (`scripts/cloud/places-load.py`), of about fifteen minutes. The places are a plain first-come queue, which is what the shipped config leaves
  when there is memory: with the real program its other rules, and the cost of twenty that wait, would hide the number of places. Written before it runs:
  - 12 threads are the scale: on a machine with others, what each job and each piece of work beside uses is scaled by threads / 12, and the places are literally 3, 4 and 6.
  - Two batches of 24 jobs asked for at once. The mix, as measured (F3): 8 of 0.25 threads, 1 of 1.25, 5 of 3.5, and 10 that use a container for 1.3. The worst: each calm for a third of
    its time and then with 4 threads, half of them in containers. Each job has a fixed amount of work, so it lasts longer when the threads do not reach.
  - Beside them, as measured, work of normal priority: three sessions of 2.5 threads and containers of 2.
  - Priorities with cgroup weights: 20 for each job, 100 for each session and each container. Where the cgroups have no weight, the nice value that gives each process its part
    of it. A run where neither does anything is void (exit 2), as one where the places were not in use. (The first run was void before any batch: the cloud machine took the
    weights and shared one core 1 to 1. The nice values are since then; what is measured and the margins are as written.)
  - Each number of places twice, in the order 3, 4, 6, 6, 4, 3, and the mean of both. Said for each: the end of the last job, of the median one and of the mean, and the work done beside.
  - Passes with 6 when the last end and the median end are at most 1.05 times those of the best of the others in both batches, and in the worst one the work beside takes at most
    1.25 times what it takes with 3. What a failure leads to: D2
- [x] 5.2 The same 24 hours replayed with two, three, four and six places: the wait, and from asked to ended (design, F2)
- [ ] 5.3 Full suite in the cloud, and a review by somebody who did not write it
- [ ] 5.4 On the machine: an hour with three places (from the history kept) against an hour with six. For each kind of job, the wait, the length and from asked to ended; free
  memory, processor pressure, and the jobs that end other than 0, reading the new ones
- [ ] 5.5 After installing: the fixed number of the machine is taken away, `status` still says 6, and its figures of a known load in a scope are right
