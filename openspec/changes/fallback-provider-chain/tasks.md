# Tasks — fallback-provider-chain

Rules: tests first where practical, then the code. Run only the named tests, through the short lane
(`~/.claude/scripts/heavy-job run --short --kind test --label 'fallback chain tests' -- python3 -m unittest -k chain
scripts.toolkit.tests.pieces.test_fallback_mode`); the whole suite runs in the cloud. `T` stands for
`scripts/toolkit/tests/pieces/test_fallback_mode.py`. Every chain test has `chain` in its name.

## 1. The change documents

- [x] 1.1 `proposal.md`, `design.md`, this file and `specs/fallback-provider-chain/spec.md` (R1 to R11).

## 2. Config (R1)

- [x] 2.1 Tests in `T`, `ProviderChainConfigTests`: `test_chain_config_without_providers_is_a_chain_of_one_called_default`,
  `test_chain_config_valid_providers_win_and_the_provider_object_is_ignored`,
  `test_chain_config_drops_each_bad_entry_and_keeps_the_rest`,
  `test_chain_config_an_empty_or_wholly_invalid_list_is_today_s_behaviour`,
  `test_chain_config_the_module_is_active_when_any_provider_names_a_model`.
- [x] 2.2 `global/scripts/lib/fallback_mode/config.py`: `providers` default and comment, `_providers`, `chain`,
  `explicit`, `names`, `provider_named`, `for_provider`, `current_name`, `ignored_provider`; `model_set` and `base_url`
  read the chain; `decide.py` asks `config.model_set`. `global/config/fallback-mode.json` gains `"providers": []`
  (`test_config_shipped_file_matches_the_code_defaults` stays green).

## 3. Selection and the per-provider latch (R2, R3, R5)

- [x] 3.1 `state.py`: per-provider latch, streak and health (`default` on the old fields, the others in
  `provider_latches`, `provider_streaks`, `provider_oks`, written only when not empty), `latch_phase(…, name)`, the
  credential record per provider. New `chain.py`: `states`, `pick`, `launchable`, `dispatch_pick`, `describe`,
  `summary_ok`.
- [x] 3.2 `runs.py`: `dispatch` starts each run on the first provider that is ready or whose probe it may take;
  `release_probe` and `_clear_probe` per provider.
- [x] 3.3 Tests, `ProviderChainRunTests`: `test_chain_run_the_first_provider_of_the_list_serves_the_run_and_the_record_names_it`,
  `test_chain_run_an_earlier_provider_is_tried_again_when_its_latch_expires`,
  `test_chain_run_a_provider_without_a_credential_is_skipped_and_does_not_block`,
  `test_chain_run_no_usable_provider_for_want_of_credentials_ends_blocked_credential_naming_them`,
  `test_chain_run_a_provider_out_of_credit_with_the_others_unusable_keeps_the_work_waiting`,
  `test_chain_run_the_old_single_latch_state_is_read_as_the_default_provider`.

## 4. Passing a run on (R4, R5)

- [x] 4.1 `runner.py`: `execute` loops over the chain on a credit refusal (`record_end(…, provider)`, `refused_by`,
  `--provider NEXT`, the retry line, attempts untouched); the last refusal takes the unchanged `pending credit_refused`
  branch; notices only when the whole chain changes; `no_provider_ending`.
- [x] 4.2 Tests: `test_chain_run_a_credit_refusal_latches_that_provider_and_the_same_run_goes_on_at_once`,
  `test_chain_run_the_retry_brief_says_the_attempt_was_cut_and_the_notice_waits_for_the_last_provider`,
  `test_chain_run_every_provider_refusing_leaves_the_run_pending_and_contacts_nothing_else`,
  `test_chain_gate_says_the_work_waits_only_when_every_provider_of_the_chain_is_latched` (gate: `waiting_sentence`).

## 5. Records, `status`, `doctor`, the launcher (R6, R7, R8, R9)

- [x] 5.1 `runner.py` and `runs.py`: `provider` and `refused_by` in `run.json` and `result.json`; `cli.py`: `run list`,
  `run result`, `run wait` text; `status` (`providers`, `provider_waiting`, `provider_ignored`, the summary), `tick`
  (each provider probed on its own), `doctor` (each provider, fails only when none is usable), the rejected credential
  names its provider.
- [x] 5.2 `claude-fallback`: `--provider NAME`, the first usable provider otherwise, the selected provider's URL,
  models and credential, the gate receives `FALLBACK_MODE_PROVIDER`; `redact.py` reads the selected provider's token
  settings in a reserve process.
- [x] 5.3 Tests: `ProviderChainStatusTests` (`test_chain_status_lists_every_provider_in_order_with_one_state_each`,
  `test_chain_status_not_answering_and_the_summary_says_provider_ok_while_one_is_usable`,
  `test_chain_status_says_when_the_provider_object_is_ignored_and_names_no_credential`,
  `test_chain_status_a_rejected_credential_names_its_provider`,
  `test_chain_doctor_checks_each_provider_and_fails_only_when_none_is_usable`), `ProviderChainLauncherTests` (first
  usable provider and only its settings, `--provider`, unknown name, skipped providers, the single provider is
  `default`), `ProviderChainRedactTests`, and `test_chain_run_a_chain_of_one_default_keeps_the_legacy_state_fields` (R9).
- [x] 5.4 The existing latch, exec, launcher, gate, status and queue classes pass unchanged (`RunLatchTests`,
  `RunExecTests`, `LauncherTests`, `GateLatchTests`, `CliTests`, `StateTests`, `DecideTests`, …); two tests that fail
  on a clean tree for machine reasons (a real sandbox, and a machine config with 80 % thresholds) are not touched.

## 6. Documents, example, contract (R10, R11)

- [x] 6.1 `global/rules/proveedor-de-reserva.md` (chain, skip without credential, never outside the list,
  `--provider`), `global/skills/supervisa-sesiones/reference/modo-reserva.md` (reading the per-provider status; the
  core `SKILL.md` is untouched), `global/modules/provider-fallback.yaml` summary, comments in `config.py`.
- [x] 6.2 `examples/override-full/config/fallback-mode.json` and its README row: two providers with placeholder hosts
  and placeholder token files.
- [x] 6.3 `global/contracts/fallback-mode.yaml`: three probes of the status of a chain. Check: all probes of the piece
  pass in a sandbox home.

## 7. Checks

- [x] 7.1 `python3 scripts/privacy-check.py` and `python3 -m unittest scripts/test_validate_toolkit.py` and
  `python3 scripts/validate-toolkit.py`, and `python3 -m unittest scripts.toolkit.tests.pieces.test_supervisor_reserve_text`.
- [x] 7.2 The whole `discover` suite and `examples/override-full/try.sh`: run in the cloud by the supervisor, not here.
  - Done 2026-12-13: cloud full suite on main `8a512b8`: all steps green, 5860 tests, 0 failures, 0 errors (27
    skipped); validator, privacy, behaviour contracts and `try.sh` ok (run `20261213-083403-8406`).

## 8. On the real machine, after install

- [x] 8.1 [prod-verify] `fallback-mode doctor` and `fallback-mode status` on the real config with two real reserve
  plans: each provider shows its state, and a missing credential file shows `no credential (skipped)`.
- [x] 8.2 [prod-verify] `claude-fallback --provider <name>` against each real provider with the real CLI: a one-line
  answer from each, with the base URL, models and credential of that provider only.
  - 2026-12-13: `zai` answered one line with `glm-5.4` and `byteplus` with `deepseek-v4.1-flash`. `opencode-go`
    answered its allowance refusal (429); its one-line answer is still to be seen after the weekly reset.
  - 2026-12-14 02:48: after the reset, `claude-fallback --provider opencode-go` answered one line (`ok`, exit 0,
    model `glm-5.3`; the CLI warns that it does not know that model and assumes a 1m context window).
- [ ] 8.3 [prod-verify] The `credit_refusal_pattern` of each real provider matches what that provider really sends
  when its allowance is spent (status code and body); until then a provider whose refusal is not recognised is not
  latched and the run ends as a failed attempt.
  - 2026-12-13: `opencode-go` checked against its real refusal (429, "usage limit reached", weekly allowance): the
    configured pattern matches. `zai` and `byteplus` still have allowance, so their real refusal has not been seen.
- [x] 8.4 [prod-verify] One real episode in which the first provider runs out: the same run is served by the second,
  and the first is tried again after its retry time.
  - Done 2026-12-13 (real episodes): run `20261212-164437-4928c5` was refused for credit by the first provider
    and the same run ended `done` on the second (`refused_by: ["opencode-go"]`, `provider: zai`). Later runs that day
    contacted the first provider again after its retry time and were refused again (weekly allowance still spent).

## 9. Passing a run on after a rejected credential (R12)

- [x] 9.1 A provider that rejects the run's credential passes the same run on (design D9): `runner.py` (the loop,
  `rejected_by`, the ending), `state.py` (one rejection per provider), `chain.py` (`credential_rejected`, no way back
  for that run), `runs.py`, `cli.py` (records, `status`, `doctor`), `notify.py` (the notice text). Tests in `T`,
  `ProviderChainRunTests`: `test_chain_run_a_rejected_credential_passes_the_same_run_on_at_once`,
  `test_chain_run_every_provider_rejecting_ends_blocked_credential_naming_each`,
  `test_chain_run_a_rejection_with_the_others_out_of_credit_waits_without_starting_again`.
