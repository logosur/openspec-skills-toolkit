# RUN LOOP — places-from-memory

| Key | Value |
|-----|-------|
| slug | `places-from-memory` |
| mode | `inline` |
| no_deploy | `true` (a supervised session: whoever supervises the project integrates and installs) |
| max_iter | `3` |
| iteration | `1` |
| started | `2027-01-01T10:30:00` |
| updated | `2027-01-01T13:30:00` |
| verdict | `DEPLOYED` |

## Phases

| Phase | Delegate | Status | Evidence | Updated |
|-------|----------|--------|----------|---------|
| P0 parse+state | — | done | this file | 10:30 |
| P1 bootstrap | `prepara-tarea` | done | `proposal.md`, `design.md`, `tasks.md`, `specs/`, `VERIFY.md` | 10:30 |
| P2 review | `repasa-spec` | done | `GAPS.md`, nothing pending | 10:55 |
| P3 gap-closure | inline, tests first | done | tasks 1.1 to 4.1 | 11:10 |
| P4 confirm | independent review | done | two points fixed, `GAPS.md` G23 to G25 | 11:30 |
| P5 feature tests | test classes of the pieces touched | done | `VERIFY.md` | 12:10 |
| P6 regression | load test and full suite in the cloud | done | 7991 tests, 0 failures, 0 errors; `VERIFY.md` | 13:01 |
| P7 publish | `git commit` + `git push` of the branch | done | the branch of the change | 12:46 |
| P8 deploy | installation by whoever integrates | done | installed and watched for fifteen minutes; `VERIFY.md` | 13:22 |

## Iteration log

| Iter | Phase | Note |
|------|-------|------|
| 1 | P3 | the rule for a slot with the stamp of a dead process was dropped while coding: a process that outlived its job leaves the same mark (GAPS, G16) |
| 1 | P3 | two rules broken on purpose, one at a time: each one turned its test red |

## Blockers

| Phase | Blocker | Smallest next action |
|-------|---------|----------------------|
