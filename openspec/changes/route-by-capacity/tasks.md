# Tasks — route-by-capacity

## 1. The recipe and the setting
- [x] 1.1 Config key `here` with its three values, `auto` by the count of `heavy-job` (LR10)
- [x] 1.2 Read and check `here` of a suite and of `affected`, with the classifier (LR1, LR14)
- [x] 1.3 `check` prints the mode and the suites with and without it (LR11)

## 2. Running here
- [x] 2.1 What `heavy-job` says of the machine, the reservation and the launch (LR2, LR3, LR8, LR12)
- [x] 2.2 `here-run`: token, tree before and after, steps, time limit, result and log (LR5, LR15)
- [x] 2.3 `settle` returns a dead, late or unfulfilled run, before any rule of the limit (LR5, LR8, LR16)

## 3. Where it is decided
- [x] 3.1 `request`: after the cloud does not take it, also when the launch fails (LR1, LR2)
- [x] 3.2 The pump, one per pass (LR4)
- [x] 3.3 `request --cloud`, existing results, newer code (LR9, LR15, LR16)

## 4. Readers
- [x] 4.1 `wait` ends only with states it knows (LR6)
- [x] 4.2 `describe`, `poll`, `status` with the two medians; the three texts that say «in the cloud» (LR6, LR7, LR11)
- [x] 4.3 `local-guard` and the mark of the run; tests of the guard and the cleanup (LR7)

## 5. heavy-job
- [x] 5.1 The CPU escape by real use, its key and its text (LR13, LR17)
- [x] 5.2 The escapes are for who waits (LR18)

## 6. Texts and contracts
- [x] 6.1 `global/rules/trabajos-pesados.md`, the texts of the supervision skill, `README.md`, the help of `cloud-tests`
- [x] 6.2 Behaviour contracts of `cloud-tests` and `heavy-job`, and the CLI contract
- [x] 6.3 Validator, privacy check and contract check

## 8. More room in the cloud
- [x] 8.1 `runners_max`, the list of runners, `dispatch`, `settle` and the failed launch (LR19)
- [x] 8.2 `status`, `runner`, `sweep` and the titles with several runners (LR19)
- [x] 8.3 A run that returns gives way; `outdated`, with the lock of `wait` (LR20)

## 9. Quiet jobs
- [x] 9.1 Use per job, budget and extra slots in the admission (LR21, LR23)
- [x] 9.2 `status` says what the first one waits for and what each job uses (LR22)
- [x] 9.3 A reserved first one enters with the slots there are (LR24)
- [x] 9.4 A job that works in a container is not called stalled (LR25)
- [x] 9.5 A waiter loads the program again when another one is installed (LR26)
- [x] 9.6 A long job gives back the slots that others wait for, in a pool of any size (LR27)
- [x] 9.7 A job that writes to disk is not called `stalled` (LR29)

## 10. What a cloud run costs
- [x] 10.1 The machine of every result: model, processor used, processor taken by the host (LR28)
- [x] 10.2 The full suite of this repository as a pool of files, with the contract tests once

## 7. Proof and delivery
- [x] 7.1 End to end with the real scripts: `heavy-job`, pump and `wait` over a throwaway repository
- [x] 7.2 Independent review of the code: no blockers, 8 important and 9 minor findings
- [x] 7.2b The 17 findings corrected, each reproducible one with its test
- [x] 7.2c Independent review of section 8 (one blocker, three important, ten minor findings), corrected with their tests
- [x] 7.2d Independent review of section 9 (five important findings) and of LR24 (one medium), corrected with their tests
- [x] 7.2e Independent review of LR27 to LR29 and the pool of files (one important and seven minor findings; five broken suites, none
  green), corrected with their tests
- [x] 7.3 Full suite in the cloud (LR1 to LR25)
- [x] 7.3b Full suite in the cloud with LR26
- [x] 7.3c Full suite in the cloud with LR27 to LR29 and the pool of files, under 15 minutes: 7638 tests, 0 failures, 709 s
- [x] 7.3e LR30: the lock of a slot outlived a command that ends at once (1 error in the full suite; 31 of 600 in a probe with
  the shell alone, 0 of 600 corrected)
- [x] 7.3f LR30 in the cloud: the file that failed, 20 times with five others beside it (suite `repeat-slot-release`): 20 rounds, 0 failed; and the full suite: 7801 tests,
  0 failures, 687 s
- [x] 7.3d The names of the tests before and after the pool of files: none lost
- [x] 7.4 Integration and installation, with the private copies of the machine (whoever integrates)
- [x] 7.4b The same for LR26, checked with a job that waits while it is installed: it loaded the new program without losing its place
- [x] 7.5 `affected.here` in this repository's recipe and one real request on the machine: it started at once with the cloud busy, and was cut by its limit of 30 minutes with 674 of 803
  tests done, so it went back to the queue of the cloud by itself. The choice was right and the command is slow: see 7.6
- [x] 7.6 The tests of a change run in parts, as the full suite does: today its files go one after another in one process, and ten of them take longer than the whole suite.
  Done for the chosen files (`suite_shards.py run FILE...`) and for the contract tests that follow them
  (`behavior_check run`), three at a time. Three agents voted it a fix, 3 to 0, with one condition that has its test: a file
  that discover does not load stops the run by name
- [x] 7.7 The `here` line is offered to the projects that wait most, each in its own recipe. Covered by the rule of the
  machine: it already tells every project that sees waits in the cloud queue to add its `here` line.
