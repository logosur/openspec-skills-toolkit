# Tasks — heavy-job-low-priority

## 1. Priority of launched commands

- [x] 1.1 Write `scripts/toolkit/tests/pieces/test_heavy_job_priority.py` first (niceness, `nice_by_kind`, never lowered,
      I/O priority, setsid detach, invalid values) and see it fail on the old code.
      Check: `python3 -m unittest scripts/toolkit/tests/pieces/test_heavy_job_priority.py` failed 13 of 16 tests with
      assertion errors, none with an import or setup error.
- [x] 1.2 Add `priority_settings` and `priority_hook` to `global/scripts/heavy-job`; use the hook as `preexec_fn` in
      `cmd_run` and in-process before `exec` in `cmd_hold`. `run --detach` reaches it through `cmd_run`.
      Check: the same test file passes (16 tests), and the existing heavy-job test files still pass.
- [x] 1.3 Add `nice`, `io_priority` and `nice_by_kind` to `global/config/heavy-job.json`; describe the behavior in the
      script docstring and in `global/rules/trabajos-pesados.md`.
      Check: `python3 scripts/validate-toolkit.py` passes.
- [x] 1.4 Verify the systemd back end of `run --detach` on a machine with a user systemd bus. Verified 2026-12-02 on the
  developer's laptop: `heavy-job run --detach --kind light -- sh -c 'echo nice=$(nice); ionice -p $$'` reported
  `desacoplado (systemd)` and its log showed `nice=10` and `best-effort: prio 7`, exit code 0.
