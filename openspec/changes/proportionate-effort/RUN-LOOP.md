# RUN LOOP — proportionate-effort

| Key | Value |
|-----|-------|
| slug | `proportionate-effort` |
| mode | `inline` |
| no_deploy | `false` |
| max_iter | `1` (budget of this change: one review round) |
| iteration | `1` |
| started | `2027-01-01T20:08:00` |
| updated | `2027-01-01T20:08:00` |
| verdict | `RUNNING` |

## Phases

| Phase | Delegate | Status | Evidence |
|-------|----------|--------|----------|
| P0 parse+state | — | done | this file |
| P1 bootstrap | `prepara-tarea` | done | spec, `openspec validate --strict` valid |
| P2 review | `repasa-spec` | done | `GAPS.md` 0 pending, `READY-TO-APPLY.md` |
| P3 gap-closure | one implementer | running | `tasks.md` |
| P4 confirm | independent reader | pending | |
| P5 feature tests | modules of `tasks.md` | pending | |
| P6 regression | catalogue checks, one cloud suite | pending | |
| P7 publish | commit, integration, push | pending | |
| P8 install | `./install.sh install` on this machine | pending | |
