# Tasks — mail-gate-names-usage-status

One goal per task, its check before the next. Synthetic data and a temporary `HOME` only; never read or time the real
state of a machine. **TM** = `python3 -m unittest scripts.toolkit.tests.pieces.test_mail_send_gate`, **TW** =
`python3 -m unittest scripts.toolkit.tests.pieces.test_usage_watch`.

## 1. mail-send-gate

- [x] 1.1 Failing tests for the prefixed sends, corrupt config included (MG requirement 1).
  Check: `TM -k prefixed_send` fails against the unchanged hook.
- [x] 1.2 Add the D1 pattern to `DEFAULTS['send_tools']` and `global/config/mail-send-gate.json`.
  Check: `TM -k prefixed_send` and `TM -k shipped` pass.
- [x] 1.3 Tests for `ccd_*`, read verbs, local mailer plus `exempt_paths` (MG requirement 2).
  Check: `TM -k prefixed_exemptions` passes.
- [x] 1.4 Test with the three name lists of design D2 (MG requirement 3).
  Check: `TM -k prefixed_reach` passes.
- [x] 1.5 Hook docstring (what it denies, «Known limits»: the misses and false positives of D2), two probes in
  `global/contracts/mail-send-gate.yaml` (a prefixed send denied, a `ccd_*` prefixed name silent) and the `core` row of
  `README.md`. Check: `TM` (whole file) passes.

## 2. usage-watch

- [x] 2.1 Factor the deduplicating call reader out of `Data.__init__` (no behaviour change). Check: `TW` passes.
- [x] 2.2 `usage_watch/aggregate.py`: build, signature, write, validated read (design D3), with tests of the hour
  boundary and of invalid shapes. Check: `TW -k Aggregate` passes.
- [x] 2.3 `collect` writes or refreshes the aggregate; tests for rebuild on damage, interrupted write and pruning.
  Check: `TW -k AggregateCollect` passes.
- [x] 2.4 `status_data` and `status_line` read the aggregate, with `ok`, `stale` and `missing` (design D4); `page`
  keeps passing `Data` (D5). Tests for the equivalence, new prices and the freshness scenarios.
  Check: `TW -k StatusAggregate` passes.
- [x] 2.5 Structural test and CPU-time ratio test (design D6). Check: `TW -k StatusSpeed` passes, and fails when
  `status_data` is pointed back at `Data(cfg, now)`.
- [x] 2.6 Header of `global/scripts/usage-watch` and the `usage` row of `README.md`: `status` shows the figures of the
  last `collect`. Check: `TW` (whole file) and `python3 global/scripts/usage-watch self-test` in a temporary `HOME` pass.

## 3. Gates (local)

- [x] 3.1 Check: `TM`, `TW` and `python3 -m unittest scripts.toolkit.tests.test_installer` pass.
- [x] 3.2 Check: `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` pass.
- [x] 3.3 Check: `openspec validate mail-gate-names-usage-status --strict` and
  `python3 scripts/privacy-check.py --require-private` exit 0.
