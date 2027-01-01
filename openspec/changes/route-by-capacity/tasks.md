# Tasks — route-by-capacity

## 1. The recipe and the setting
- [ ] 1.1 Config key `here` with its three values, `auto` by the count of `heavy-job` (LR10)
- [ ] 1.2 Read and check `here` of a suite and of `affected`, with the classifier (LR1, LR14)
- [ ] 1.3 `check` prints the mode and the suites with and without it (LR11)

## 2. Running here
- [ ] 2.1 What `heavy-job` says of the machine, the reservation and the launch (LR2, LR3, LR8, LR12)
- [ ] 2.2 `here-run`: token, tree before and after, steps, time limit, result and log (LR5, LR15)
- [ ] 2.3 `settle` returns a dead, late or unfulfilled run, before any rule of the limit (LR5, LR8, LR16)

## 3. Where it is decided
- [ ] 3.1 `request`: after the cloud does not take it, also when the launch fails (LR1, LR2)
- [ ] 3.2 The pump, one per pass (LR4)
- [ ] 3.3 `request --cloud`, existing results, newer code (LR9, LR15, LR16)

## 4. Readers
- [ ] 4.1 `wait` ends only with states it knows (LR6)
- [ ] 4.2 `describe`, `poll`, `status` with the two medians; the three texts that say «in the cloud» (LR6, LR7, LR11)
- [ ] 4.3 `local-guard` and the mark of the run; tests of the guard and the cleanup (LR7)

## 5. heavy-job
- [ ] 5.1 The CPU escape by real use, its key and its text (LR13, LR17)
- [ ] 5.2 The escapes are for who waits (LR18)

## 6. Texts and contracts
- [ ] 6.1 `global/rules/trabajos-pesados.md`, the texts of the supervision skill, `README.md`, the help of `cloud-tests`
- [ ] 6.2 Behaviour contracts of `cloud-tests` and `heavy-job`, and the CLI contract
- [ ] 6.3 Validator, privacy check and contract check

## 7. Proof and delivery
- [ ] 7.1 End to end with the real scripts: `heavy-job`, pump and `wait` over a throwaway repository
- [ ] 7.2 Independent review of the code
- [ ] 7.3 Full suite in the cloud
- [ ] 7.4 Integration and installation, with the private copies of the machine (whoever integrates)
- [ ] 7.5 `affected.here` in this repository's recipe and one real request on the machine; then the `here` line offered to the
  projects that wait most
