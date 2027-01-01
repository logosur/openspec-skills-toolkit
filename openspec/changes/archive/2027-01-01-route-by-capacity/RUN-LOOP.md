# RUN LOOP — route-by-capacity

| Key | Value |
|-----|-------|
| slug | `route-by-capacity` |
| mode | `inline` |
| no_deploy | `true` (a supervised session: whoever supervises the project integrates and installs) |
| max_iter | `3` |
| iteration | `3` |
| started | `2027-01-01T05:58:47` |
| updated | `2027-01-01T12:20:00` |
| verdict | `RUNNING` |

## Phases

| Phase | Delegate | Status | Evidence | Updated |
|-------|----------|--------|----------|---------|
| P0 parse+state | — | done | this file | 07:30 |
| P1 bootstrap | `prepara-tarea` | done | `proposal.md`, `design.md`, `tasks.md`, `specs/`, `VERIFY.md` | 05:58 |
| P2 review | `repasa-spec` | done | `GAPS.md` | 06:10 |
| P3 gap-closure | independent review ×1, 17 findings | done | tasks 7.2, 7.2b | 07:25 |
| P4 confirm | independent reviews of sections 8 and 9 | done | tasks 7.2c, 7.2d | 08:35 |
| P5 feature tests | test classes of the pieces touched | done | `VERIFY.md` | 08:35 |
| P6 regression | full suite in the cloud | done | 8451 tests, 0 failures, 0 errors, 50 skipped; the affected ones again after merging `main` | 09:06 |
| P7 publish | `git commit` + `git push` of the branch | done | the branch of the change | 08:40 |
| P8 deploy | installation by whoever integrates | done | LR1 to LR30 installed by 11:34; LR26 seen on a real waiter; a request that the cloud would have queued started here at once (7.5) | 11:50 |

## Iteration log

| Iter | Phase | Note |
|------|-------|------|
| 1 | P6 | full suite red, 4 of 7754: two old assumptions, one text and one rule already shortened in `main` |
| 2 | P3 | sections 8 (several runners, outdated runs) and 9 (quiet jobs) added to the spec after measuring the queue |
| 2 | P4 | five important findings in the first quiet jobs, corrected; a reserved first one enters with the slots there are (LR24) |
| 3 | P3 | installed with three jobs waiting, which kept the old program: LR26 |
| 3 | P4 | independent review of LR26: seven findings, six of them reproduced; each one has its test, seen red first |
| 3 | P5 | a flaky test of the partial entry: it replaced the clock of the whole process, also the one of `subprocess`; it has its own now |
| 4 | P3 | measured: the full suite used 48 % of the cloud processor and ran its contract tests twice; pool of files, LR27 and LR28 |
| 4 | P3 | a healthy job read as `stalled` while it wrote 8 MiB a second: LR29; the guard of the suite compares names, not only numbers |
| 5 | P5 | review of LR27 to LR29 and the pool: a long job gave a slot back to who waited for memory; seven minor ones; all corrected, each seen red first |

## Blockers

| Phase | Blocker | Smallest next action |
|-------|---------|----------------------|
