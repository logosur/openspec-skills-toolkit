# Proposal — heavy-job-io-admission

## Why

The developer's orders: «Quiero al menos un 50% más de eficiencia, rendimiento y optimización que repercuta en
resultados disponibles el doble de rápido» and «no quiero más cuelgues en este portatil».

An audit of one machine with the disk almost full and its I/O saturated found that the physical brake is the disk, not
the memory:

- system I/O pressure (`/proc/pressure/io`) `some` avg300 between 72 % and 85 %, with peaks of `some` at 98.85 %, and
  `full` avg300 between 35 % and 55 %;
- the root filesystem between 94 % and 96 % full, and swap in continuous use;
- memory pressure low on average (3.3 %).

`heavy-job` admits a build-and-tests job by memory only: the threshold and settle rules (`admission_block`) and the
user's memory pressure (`pressure_block`). So it starts heavy jobs into a saturated disk, or into a filesystem that is
almost full, and each new job makes every running job, and the desktop, slower. Nothing in `status` or `report` shows
the disk, so nobody can tell whether that is what makes the queue slow.

A second, smaller fault: the installer writes files in sorted path order, so `scripts/heavy-job` is replaced before the
`scripts/lib/heavy_job_*.py` modules it imports. A job launched in that window runs the new script against old modules
and can die with `ImportError`.

## What Changes

- **R1 — I/O pressure admission.** A job of the build-and-tests group, of the short lane, or an install of the «rest»
  group waits while the system I/O pressure (`full` avg60) is above `admission_io_full_max_pct`. Off by default (0).
- **R2 — Free disk admission.** A job of any group waits while the filesystem of its working directory or of `$HOME`
  has less free space than `admission_disk_min_free_gib` or `admission_disk_min_free_pct`. Off by default (0).
- **R3 — Bounded waits.** Waiting for these rules holds no slot, and nothing that runs is stopped. After
  `admission_io_escape_after_min` (20) of continuous I/O-pressure waiting, while no `run` job that the I/O rule gates
  holds a slot, one job is admitted despite the pressure. A job held only by low disk for `admission_disk_max_wait_min` (30) exits 75. Both
  bounds must be above 0.
- **R4 — Visible.** `status` and `status --json` give each reading, its limit, which rule holds the queue, and since
  when it has waited on I/O or on disk.
- **R5 — Measured.** The ledger records how long each job waited for each reason and whether it entered through the
  I/O escape. `report` sums the waits by reason. `sample` records I/O pressure and free disk, and `samples` summarises
  them so each machine can choose its limits from data.
- **R6 — No broken window during an install.** The installer writes every file under a `lib/` directory before the
  other files, and a heavy-job module change keeps the names the previous script imports. `heavy-job`, when run as a
  program, retries its module imports once and then exits 70 with a clear message.
- **R7 — Tests, contract and docs.** Readings are replaced by environment variables in tests. New promises go to the
  `heavy-jobs` behaviour contract. The docstring and the public rule `global/rules/trabajos-pesados.md` say what
  changed.

The spec splits R1, R3, R4, R5 and R6 into numbered parts (R1.1, R1.2, …) so that each states one behaviour. Each task
names the requirements it covers.

## Capabilities

### New Capabilities

- `heavy-job-io-admission`: I/O pressure and free-disk admission, their bounds, their visibility and their
  measurement.

### Modified Capabilities

- `global-install`: one added requirement, module files written before the pieces that import them.

## Impact

- Code: `global/scripts/heavy-job`, `global/scripts/lib/heavy_job_history.py`, `global/scripts/lib/heavy_job_policy.py`
  (one optional field of `Ticket`), `scripts/toolkit/apply.py`, `global/config/heavy-job.json` (five keys).
- Docs: the heavy-job docstring and `global/rules/trabajos-pesados.md`.
- Tests: a new `scripts/toolkit/tests/pieces/test_heavy_job_io.py`, new cases in `test_heavy_job_history.py`,
  `test_heavy_job_report.py`, `test_heavy_job_samples.py` and `scripts/toolkit/tests/test_installer.py`, and sandbox
  defaults in `scripts/toolkit/tests/__init__.py`. No existing test is edited to pass.
- Registry: new entries in `scripts/toolkit/behaviors/heavy-jobs.yaml`.

## Out of scope

- Stopping, pausing or slowing jobs that already run.
- Changing the number of slots of any group.
- Freeing disk space.
- The memory-pressure rule, which keeps waiting with no cap.
- The private configuration of any machine. Each machine's supervisor sets the real limits at install time, following
  design D9. The detailed rule text kept outside this repository is not edited here.
