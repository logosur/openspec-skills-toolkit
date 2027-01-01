# RUN LOOP — route-by-capacity

| Key | Value |
|-----|-------|
| slug | `route-by-capacity` |
| mode | `inline` |
| no_deploy | `true` (a supervised session: whoever supervises the project integrates and installs) |
| max_iter | `3` |
| iteration | `2` |
| started | `2027-01-01T05:58:47` |
| updated | `2027-01-01T07:50:00` |
| verdict | `RUNNING` |

## Phases

| Phase | Delegate | Status | Evidence | Updated |
|-------|----------|--------|----------|---------|
| P0 parse+state | — | done | this file | 07:30 |
| P1 bootstrap | `prepara-tarea` | done | `proposal.md`, `design.md`, `tasks.md`, `specs/`, `VERIFY.md` | 05:58 |
| P2 review | `repasa-spec` | done | `GAPS.md` | 06:10 |
| P3 gap-closure | independent review ×1, 17 findings | done | tasks 7.2, 7.2b | 07:25 |
| P4 confirm | independent reviews of sections 8 and 9 | running | section 8 corrected (7.2c); section 9 in progress (7.2d) | 07:50 |
| P5 feature tests | test classes of the pieces touched | running | `VERIFY.md` | 07:30 |
| P6 regression | full suite in the cloud | pending | | |
| P7 publish | `git commit` + `git push` of the branch | pending | | |
| P8 deploy | installation by whoever integrates | skipped | supervised session | |

## Iteration log

| Iter | Phase | Note |
|------|-------|------|
| 1 | P6 | full suite red, 4 of 7754: two old assumptions, one text and one rule already shortened in `main` |
| 2 | P3 | sections 8 (several runners, outdated runs) and 9 (quiet jobs) added to the spec after measuring the queue |

## Blockers

| Phase | Blocker | Smallest next action |
|-------|---------|----------------------|
