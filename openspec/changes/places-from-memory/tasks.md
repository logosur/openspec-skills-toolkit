# Tasks — places-from-memory

Each task ends with its test, seen red first. Tests in `scripts/toolkit/tests/pieces/test_heavy_job_places.py` unless another file is named.

## 1. Places
- [ ] 1.1 Two threads for each place (D1); the table of `test_heavy_job.py::SlotCountTest` with the new values, and the scenarios of PM1
- [ ] 1.2 What else reads the count: `here` in `cloud-tests` stays off on a machine with one place

## 2. Pause
- [ ] 2.1 `need` in the json of the slot; weight and need in `slot_holders` (D3)
- [ ] 2.2 `admission_block` skips the pause when the memory covers it, for who waits, for the pass-by and for `status` (D3)

## 3. status
- [ ] 3.1 One look at the cgroups and at `/proc/stat`, and the comparison of two (D4, D5)
- [ ] 3.2 The text and `threads` in the JSON

## 4. Say
- [ ] 4.1 Docstring, rule, module notes, README, behaviour contracts

## 5. Prove
- [ ] 5.1 Load test, in the cloud, of under ten minutes. Written before it runs: with a place for every two threads the batch ends no later than with one for every
  four (5 % of margin), and the work of normal priority beside it takes at most 1.25 times what it takes then. If either fails, the brake of D2 is specified and added
- [ ] 5.2 The same 24 hours replayed: two, three and six places
- [ ] 5.3 Full suite in the cloud, and a review by somebody who did not write it
- [ ] 5.4 On the machine: an hour before and after, with waits, free memory, processor pressure and exits by time limit
