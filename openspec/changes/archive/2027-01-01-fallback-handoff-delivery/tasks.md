# Tasks — fallback-handoff-delivery

Rules: write the named test first and see it fail for the right reason, then the code. Run only the named tests
(`python3 -m unittest scripts/toolkit/tests/pieces/test_fallback_mode.py -k <name>`); the whole suite runs in the
cloud. `T` stands for `scripts/toolkit/tests/pieces/test_fallback_mode.py`.

## 1. The signal in a task notice's output file (R1)

- [x] 1.1 Tests in `T`, `GateRelayTests` 6.7, with the notice in the form the app sends (no output in the text) and
  the output file as the CLI lays it out: `test_gate_relay_a_watcher_signal_in_the_output_file_of_a_task_notice_opens_the_turn_once`,
  `test_gate_relay_the_run_and_end_signals_in_an_output_file_reach_the_turn`,
  `test_gate_relay_an_output_file_that_is_not_this_sessions_own_is_held`. Check: the first two fail on the old gate
  (the notice is held).
- [x] 1.2 `global/hooks/fallback-gate`: `watcher_signal`, `task_output_tail`, `task_output_signals`; `prompt_decision`
  admits the text signal and the file's signal through the same record. Check: 1.1 and every `watcher`,
  `GatePromptTests` and `test_gate_relay` test pass.
- [x] 1.3 Contract `global/contracts/fallback-gate.yaml`: a probe that admits the file's signal and one that holds
  another session's file; `scripts/toolkit/contracts.py` gains `{uid}` and placeholders in paths and `stdin`. Check:
  the probes of both fallback contracts pass in a sandbox home.

## 2. The CLI's variable for the credential (R2)

- [x] 2.1 Tests in `T`: `test_launcher_an_env_file_line_the_cli_does_not_read_reaches_it_as_its_own_variable` (another
  tool's env file; the hooks run with the CLI's environment; the detector without the unset),
  `test_launcher_a_variable_the_cli_reads_is_kept_as_configured`,
  `test_gate_the_credential_of_another_tools_env_file_is_redacted_and_named_for_the_cli`. The three tests that pinned
  the old behaviour (the line name in the CLI's environment) now pin the new one. Check: they fail on the old launcher
  with `KeyError: 'ANTHROPIC_AUTH_TOKEN'`.
- [x] 2.2 `redact.CLI_CREDENTIAL_VARS`, `redact.cli_token_env`; the launcher sets that variable, never the line's
  name, and hides every credential name from the hook commands. Check: 2.1 and the `test_launcher_` credential tests.
- [x] 2.3 Keep the credential out of a run's own commands (design D3): a CLI-level mechanism proven with the real CLI
  (`LauncherContextRealCliTests`), e.g. a command that prints its environment through a script in the clone.
  Measured on 2026-12-13 with CLI 2.1.346 and a stub provider, outside a reserve run: the CLI starts the commands of a
  run without its credential under either name (`test_launcher_real_cli_a_runs_own_commands_do_not_inherit_the_credential`,
  both subtests pass) and the control that sets the value under another name is caught
  (`test_launcher_real_cli_the_credential_detector_fails_with_a_name_the_cli_does_not_withhold`). The launcher is not
  changed (design D3, F7). The class cannot run from inside a reserve run (design, Limits). Measure again when the
  CLI changes major or minor version.

## 3. Honest status (R3) and the notice (R4)

- [x] 3.1 Test in `T`: `test_run_exec_a_refused_credential_is_in_the_status_and_the_doctor_until_a_run_signs_in`.
  Check: it fails on the old code (`provider ok` in the status after a refused run).
- [x] 3.2 `state.credential_rejected|mark_credential|clear_credential` (`credential.json`), `runner.record_credential`,
  `notify` kind `credential-rejected`, `cli.status_data|status_line|cmd_status|cmd_doctor`. The doctor test of the
  credential file also checks the line `the CLI receives the credential as ANTHROPIC_AUTH_TOKEN`. Check: 3.1 and the
  `test_cli_doctor`, `test_cli_status`, `NoticeTests` and `not_logged_in` tests.
- [x] 3.3 Contract `global/contracts/fallback-mode.yaml`: status with a recorded refusal. Check: as 1.3.

## 4. Documentation

- [x] 4.1 The launcher's header, the module's rule (`global/rules/proveedor-de-reserva.md`), the supervision reference
  `modo-reserva.md` and the configuration example name the line and the CLI's variable, the output-file signal and
  the refusal in `status`.

## 5. On the machine (the owner, after installing)

- [x] 5.1 **[prod-verify]** An episode: each supervisor gets its hand-off turn from the watcher's `FALLBACK` notice,
  and `held-<episode>.jsonl` holds no watcher notice.
  - Done 2026-12-13: episode 4 — the supervisor outside `plan_projects` got its hand-off turn from the watcher's
    `FALLBACK 4` notice; `held-4.jsonl` (23 entries: scheduled tasks and task notices) holds no watcher notice.
- [x] 5.2 **[prod-verify]** A run with the machine's credential file: it signs in and ends with its `RESULT:` line;
  `status` says `provider ok`. 2026-12-13: runs `20261213-003136-4ada11` and `20261213-004306-8224ec`.
