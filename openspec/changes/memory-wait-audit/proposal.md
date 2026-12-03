# Proposal — memory-wait-audit

## Why

Before a memory-hungry local step that is not one heavy job (opening the sessions of a live test with several
supervisors, a local load), a supervisor required free RAM of at least 45 % of the total, swap used of at most 50 %,
memory pressure (PSI) of at most 10 % and load of at most 150 % of the cores. Those numbers lived only in that
supervisor's private registry: no code checked them, no other session could reuse them, and the swap criterion was
wrong in kind.

Asked about it, the developer answered that a session should wait while memory is temporarily full, have a fresh
session audit whether the wait is justified or memory is held by zombie processes, and let the model — not a fixed
swap percentage — decide between waiting and freeing swap, because swap can fill up without being released efficiently.

Two earlier orders still bind this change: every limit is a percentage of the maximum, never a fixed figure; and the
toolkit stays agnostic to any project or machine, so nothing here names one.

## What Changes

- **`heavy-job memory [--need PCT] [--wait [--max-wait S] [--interval S]] [--json] [--brief]`**, a new subcommand of
  the existing `heavy-job` (module `heavy-jobs`). It reuses what heavy-job already has: the meminfo reader and its test
  injection, the orphan scan (`scan`) and the config piece `heavy-job`.
  - Report: RAM available as % of MemTotal, PSI some/full avg10, load per core, swap used/total, the biggest
    memory holders of the uid by RSS + swap (VmSwap) flagged `orphan` (with the kill line `scan` prints), `reparented`
    (parent is init or systemd), `session`, `job` and `container`, the orphans `scan` lists and the zombies.
  - Verdict (last line + exit code): GO (0) when available % >= PCT + `memory_reserve_pct` and PSI some avg10 <=
    `memory_psi_some_max_pct`; otherwise WAIT (75). No PSI in the kernel: RAM alone, said so. Unreadable meminfo:
    UNKNOWN (3), never GO. Swap and load are data and never decide.
  - `--wait` re-measures until GO or `--max-wait` (75); `--brief` prints the fixed brief of the audit agent.
- **Config piece `heavy-job`**: `memory_reserve_pct` 15, `memory_psi_some_max_pct` 10, `memory_top_holders` 10. No
  swap key exists. A wrong value falls back to its default with one stderr line.
- **Waiting procedure** (heavy-job docstring, shown by `heavy-job memory --help`): on WAIT the session waits in the
  background with a bounded `--wait` and, when the wait starts, launches ONE read-mostly audit agent with the brief.
  The audit may stop only the orphans `scan` lists, by PID with their own kill line, and reports justified / not
  justified / partial (`JUSTIFICADA | NO JUSTIFICADA | PARCIAL` in the brief) with the evidence. With the audit's
  facts the waiting session decides whether to keep waiting or to try to free swap by the means allowed without root,
  before continuing.
- **Docs**: one line in the rule `trabajos-pesados.md`, one paragraph in the supervisor reference
  `piezas-opcionales.md` with its reload entry in `cambios.md` (the skill core is untouched), the README module row,
  two contract probes.
- **Consumer**: task 8.3 of the change `supervisor-subprojects` (the live test with several supervisors on one laptop)
  will use this gate instead of the figures of a private registry. That change is not edited here.

## Capabilities

### New Capabilities

- `memory-wait-audit`: memory admission before a memory-hungry local step, the bounded wait and its audit.

### Modified Capabilities

None: `run`, `hold`, `status` and `scan` keep their behaviour; the job admission rules are untouched.

## Impact

- `global/scripts/heavy-job`, `global/config/heavy-job.json`, `global/contracts/heavy-job.yaml`,
  `global/rules/trabajos-pesados.md`, `global/skills/supervisa-sesiones/reference/piezas-opcionales.md` and `cambios.md`, `README.md`.
- New tests: `scripts/toolkit/tests/pieces/test_heavy_job_memory.py`.
