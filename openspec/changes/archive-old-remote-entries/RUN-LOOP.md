# RUN LOOP — archive-old-remote-entries

| Key | Value |
|-----|-------|
| slug | `archive-old-remote-entries` |
| mode | `inline` |
| no_deploy | `true` (a supervised session: whoever supervises the project integrates and installs) |
| max_iter | `3` |
| iteration | `1` |
| started | `2027-01-01T11:40:00` |
| updated | `2027-01-01T12:00:00` |
| verdict | `RUNNING` |

## Phases

| Phase | Delegate | Status | Evidence | Updated |
|-------|----------|--------|----------|---------|
| P0 parse+state | — | done | this file | 11:40 |
| P1 bootstrap | `prepara-tarea` | done | `proposal.md`, `design.md`, `tasks.md`, `specs/`, `VERIFY.md` | 11:20 |
| P2 review | `repasa-spec` | done | `GAPS.md`, G1 to G11 | 11:39 |
| P3 gap-closure | inline, tests first | done | tasks 1.1 to 2.4 | 11:44 |
| P4 confirm | independent review | done | `GAPS.md`, G12 to G17 | 11:58 |
| P5 feature tests | `test_remote_entries` | done | `VERIFY.md` | 11:55 |
| P6 regression | the tests the change reaches, in the cloud | pending | task 3.1 | — |
| P7 publish | `git commit` + `git push` of the branch | pending | the branch of the change | — |
| P8 deploy | installation by whoever integrates | pending | tasks 3.2, 3.3 | — |

## Blockers

| Phase | Blocker | Smallest next action |
|-------|---------|----------------------|
