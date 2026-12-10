# Tasks — supervisor-fallback-relay

Requirement references: **RP** = `specs/reserve-provider-relay/spec.md`, **SR** =
`specs/supervisor-reserve-relay/spec.md`. Decisions: **D1**–**D12** in `design.md`, with the facts **F1**–**F33**.

Rules for every task:
- One goal per task, with its own check, run before the next task starts. One implementing agent works through a
  section in order; do not launch one agent per task.
- Tests run only in a temporary `HOME`, with a fake CLI (`FALLBACK_CLAUDE_BIN`) that records its arguments and
  environment, a fake usage answer and a simulated clock (`FALLBACK_MODE_NOW`). A synthetic token value only; never a
  real one. Run only the touched test files locally; the whole suite is the `full` cloud suite.
- Never copy a real base URL, token, account, host or price into code, defaults, tests or documentation. A provider
  name appears only in an example marked as such.
- Nothing in these tasks installs the module on a machine, writes its private configuration or changes a running
  session.

## 0. Hypotheses (settle before the code that depends on them; record the answer in `design.md`)

- [x] 0.1 H1: with a throwaway endpoint and a throwaway credential, start the CLI once with `ANTHROPIC_BASE_URL` set
  and the credential supplied through the `apiKeyHelper` setting, and once through the environment. Check: written
  answer to «does the CLI authenticate against a custom base URL with the helper only?»; if yes, D3 uses the helper and
  the token is in no environment; if no, D3 keeps the environment and its limit stays written.
- [x] 0.2 H2: read the shape of one live `get_usage` answer (field names only, no account data). Check: a written list
  of its fields; when it has extra-usage fields, task 2.2 keeps them in the capture, and `design.md` U1 is answered.
  *Done 2026-12-10:* field names of both shapes in `design.md` (H2); U1 is answered there, and the capture reads
  `monthlyLimit` (test «an answer of the live desktop shape keeps its summary»).
- [ ] 0.3 **[prod-verify]** H3: on a reserve endpoint whose quota is spent, send one minimal request. Check: the HTTP
  status and a line of the body written in `design.md`; `credit_refusal_pattern` is set from it in the machine's
  private configuration, never in the defaults.
- [x] 0.4 H4, H5: with the real CLI, a temporary `HOME`, the loopback endpoint that records every request and a canary
  in each location of section 12, start one run as the launcher starts it today and list what the recorded requests
  contain (canaries, never real data). Then start it once with a private home for the child and once with a choice of
  the settings sources. Check: a written list in `design.md` of what the run of today sends, of the mechanism D12
  uses, and of the lines the preamble has to gain; a canary in the brief or the worktree is in a request and the
  others are not.

## 1. Detection per window (RP: threshold per window; paid extra usage reported)

- [x] 1.1 `threshold_pct_by_window` in `config.py` and `decide.entering` / `decide.recovered` (D1), default 90 for
  both keys. Check: tests «the weekly window alone», «different thresholds», «an older override with one number»,
  «the shipped default», «exit»; the existing decide tests pass with the new default.
- [x] 1.2 Remove the capped-extra clause of `entering` (F4). Check: tests «a capped extra usage does not keep the mode
  off» and the former test of that clause rewritten to the new rule.
- [x] 1.3 `usage` and `extra` in the state (`state.STATE_FIELDS`, `decide.decide`), the reading keeping the
  extra-usage block (D2). Check: tests «the state carries each window», «each field null when absent»,
  «hooks read the state only» (a test double fails on any socket).
- [x] 1.4 `status` line and `--json`, the flip notice, the gate's notice and the typed-prompt context with the
  paid-extra sentence (D2). Check: tests «the figures are shown as read», «a reading without the block says
  unknown», «extra usage off», and that no text computes a price.

## 2. The reading sources (RP: paid extra usage is never hidden)

- [x] 2.1 `fallback-usage-capture` and `session_usage` keep the extra-usage summary of a `get_usage` answer when the
  answer has one (depends on 0.2). Check: tests «an answer with extra usage keeps its summary», «an answer without it
  keeps none»; the existing probes of `global/contracts/fallback-usage-capture.yaml` pass.
- [x] 2.2 `app_history` reads `xu` as «extra usage used», when a sample has it, and marks `enabled` unknown. Check:
  test «a sample with `xu` gives the percentage and enabled unknown».

## 3. Provider and credential (RP: any endpoint; credential from a file; two tiers)

- [x] 3.1 New shape of `provider` in `config.py` and `global/config/fallback-mode.json`: `model_small`, `auth`
  (`token_file`, `token_env`), empty defaults for `base_url`, `health_url`, `service`; no `auth_token` (D3). Check:
  tests «the defaults are empty», «a value of the wrong shape keeps the default», «no base URL fails doctor»; the
  existing tests that set the old keys are rewritten to the new ones.
- [x] 3.2 The launcher reads the token file, puts it under `token_env` in the child's environment only, refuses a
  missing, empty or multi-line file (D3; the form depends on 0.1). Check: tests «the child gets the token from the
  file», «a caller's token is not inherited», «an empty file», «a multi-line file», «no token file means no
  credential variable».
- [x] 3.3 `redact()` applied to every text the module writes (`runner`, `sandbox` error record, hook logs, notices),
  and the token file in the sandbox read denials. Check: tests «an error that echoes the credential», «the reserve
  process cannot read the file back», and a test that walks the run folder and the state directory after a refused
  run and finds the synthetic token in no file.
- [x] 3.4 `doctor`: warns on a leftover `auth_token`, on a token file readable by others, fails on an empty
  `base_url`. Check: tests «the token is not in the configuration», «a world-readable file», «no base URL».
- [x] 3.5 Model tiers: small-tier variables from `model_small`, `run add --tier`, the runner passing it to the
  launcher (D4). Check: tests «the small tier», «a run without a tier», «an unknown tier is a usage error».
- [x] 3.6 The launcher passes no credential on a command line. Check: a test over a whole run with the fake CLI
  asserting that no argument of the CLI process contains the synthetic token.

## 4. Optional health and service (RP: optional health; known by its runs)

- [x] 4.1 `provider.check` with empty `health_url` or `service`; `doctor` and the notices accordingly (D5). Check:
  tests «a provider without health URL» (no socket, no `systemctl`), «a provider with health URL», «a local
  service», «the notice names a start attempt only with a unit».
- [x] 4.2 Failure streak (`runs.fail_streak`) and the unavailable latch (D5). Check: tests «three runs in a row with a
  provider error», «the provider answers again», «a run that ends in any other way resets the count».
  *Done with section 5:* both need the same latch (`design.md`, «Tasks 4.1 to 5.4»).

## 5. Quota exhausted (RP: the work waits; nothing falls through)

- [x] 5.1 A run refused for credit returns to `pending` with `attempts` and `credit_refused` until
  `runs.max_attempts`; the added preamble line of a retried brief (D6). Check: tests «first refusal», «too many
  attempts», «the retried brief says a previous attempt was cut».
- [x] 5.2 The latch lasts `credit_retry_min`; the dispatcher releases one pending run, the oldest, as the probe (D6).
  Check: tests «the work waits», «one probe per interval», «the quota is back».
- [x] 5.3 No path changes provider or mode on a refusal; notices «out of credit, work waits» and «answering again».
  Check: tests «nothing is moved to another provider», «the gate stays on», «the notices»; the test of the notices
  asserts that no provider name appears.
- [x] 5.4 This replaces the latch of F14. Check: the existing tests of the latch that assumed it never clears are
  rewritten, and the test «the latch is gone after the episode ends» passes.

## 6. Gate (RP: delegation refused; verification let through; one review)

- [x] 6.1 `relay_denied_tools` with the default list, denied before any budget is counted; `advisor` in the PreToolUse
  registration of the hook (D7); every denial written to the gate's log with time, session and tool (the gate logs
  only errors today). Check: tests «a subagent», «a message to another session», «the advisor»,
  «the developer types», «every denial is logged».
- [x] 6.2 Budget per turn: every admitted prompt sets `calls` to zero; default `handoff_max_calls` 40 (D8.2).
  Check: tests «integration during an episode», «the budget is per turn», «the budget is spent», «the developer's
  prompt renews it».
- [x] 6.3 The review exception `[relay-review <run id>]`, `relay_reviews_per_run`, per run and episode (D8.3).
  Check: tests «the first review», «a second review of the same run», «a review that is not marked», «the limit set
  to zero».
- [x] 6.4 The exclusion reason: a refused delegation tool in an excluded project says that the work waits for the plan
  (D8). Check: tests «an excluded project», «an unknown project gives the command of today»; the gate still answers
  within its timeout with the lookup failing.
- [x] 6.5 The prompt gate knows `FALLBACK_RUN` (SR: the run signal reaches the turn). Check: tests «the background
  completion of the watcher», «a marker of another episode is held».
- [x] 6.6 Fail open with the new code paths. Check: tests «malformed input», «no episode», «a state with no `usage`
  field» (a state written by the previous version).

## 7. Watcher signals (SR: `FALLBACK` with its reading; `FALLBACK_RUN`; nothing else)

- [x] 7.1 `FALLBACK` with its fields (D9). Check: tests «the signal carries the reading», «the reading says nothing
  of extra usage», «once per episode».
- [x] 7.2 `FALLBACK_RUN` while the watcher holds: run metadata read per poll, delivered runs kept in the watcher's
  marker, in `GUARD_EVENTS` and `SIGNALS` (D9). Check: tests «a run ends», «a run is held for credit», «a run of
  another project», «a run that ended while no watcher was armed», «not repeated», «no brief is read», «a run of
  another subproject scope».
- [x] 7.3 No other signal during an episode, except the skill-change line, computed at each poll while the watcher
  holds (F31); a paused project emits none (F21, F22). Check: tests «a child ends its turn during an episode», «the
  episode ends», «the skill changes during an episode», «a paused project»; the existing watcher tests pass.

## 8. Skill, rule and lint (SR: the text; D10, D11)

- [x] 8.1 Rewrite `global/skills/supervisa-sesiones/reference/modo-reserva.md`: generic provider, thresholds read from
  the configuration, the table of wakes of D10, the spend rules, the billed-turn line in the report, the one marked
  review; the manual procedure removed; the title and the first paragraph without a provider name. Check: tests on
  the shipped text «each wake has an entry», «no subagent in the hand-off», «the spend rules», «the threshold is not
  in the text», «no provider name outside an example».
- [x] 8.2 `reference/vigilancia.md`: the `FALLBACK` row with its fields and a `FALLBACK_RUN` row with its remedy.
  Check: tests «the lint passes» and «the lint fails without the row»; a piece test runs `skill-lint` on the
  repository's skill.
- [x] 8.3 One row of `SKILL.md` rewritten (no provider name, no percentage) and one entry at the top of
  `reference/cambios.md` (D11). Check: `wc -c` of `SKILL.md` is not larger than before the change; test «the entry
  exists»; test «a paused supervisor» on the entry's text.
- [x] 8.4 `global/rules/proveedor-de-reserva.md`: one line for the credential file, one for paid extra usage, the
  budget per turn, and one for what a reserve run sends (the brief, its worktree and the rules of its project).
  Check: the toolkit validator and the tests of the installed rule pass; the rule names no
  provider.
- [x] 8.5 `global/modules/provider-fallback.yaml` summary and `README.md` (the section of the module, if it names a
  provider or a fixed threshold). Check: `python3 scripts/validate-toolkit.py` exits 0; `python3
  scripts/privacy-check.py --range origin/develop..HEAD` exits 0.

## 9. Wiring, contracts and examples

- [x] 9.1 `examples/override-full/config/fallback-mode.json` with the new keys and synthetic values; its `try.sh`
  step still runs with a fake endpoint. Check: the `full` cloud suite covers it (task 10.2); locally, a test loads
  the example and asserts its shape.
- [x] 9.2 Contracts: probes in `global/contracts/fallback-gate.yaml` (a denied `Agent`, a marked review that passes, a
  state of the previous version that passes) and in `global/contracts/fallback-mode.yaml` (`status` prints the
  paid-extra status; `doctor` passes with no health URL; `doctor` prints the context check). Check:
  `python3 scripts/validate-toolkit.py` exits 0 and the probes run in the `full` suite.
- [x] 9.3 `project-override keys` still lists `excluded` for the piece, and no new key of this change is a key a
  project may grant itself. Check: the output of `project-override keys` for `fallback-mode` is unchanged.

## 10. Checks before integration

- [x] 10.1 `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` and
  `python3 scripts/privacy-check.py --range origin/develop..HEAD`. Check: all exit 0.
- [x] 10.2 The `full` cloud suite on the pushed branch (`cloud-tests request --suite full --ref <branch>`, then
  `cloud-tests wait <run> --timeout 7200`). Check: a green `cloud-tests result <run>` for the branch head.
  Evidence: cloud suite `20261210-235230-909d` on the branch head `27a8899` (tree `fd850cb`): 4801 tests,
  0 failures, 0 errors. The same tree was merged unchanged into develop (#184) and main (#185).
- [x] 10.3 After installation, with the module disabled: one supervised project runs a full cycle. Check:
  `fallback-mode status` says disabled, the gate's state directory gained no `active` flag and no session record in
  the period (the gate logs no denial: add that line to the hook in task 6.1), and the supervisor's cycle is the
  ordinary one. Evidence: installed from main `a42fa4d` on 2026-12-11 at 00:30, with the module disabled.
  `fallback-mode status` says `anthropic, disabled`. The gate's state directory (`~/.claude/state/fallback-mode/`)
  has no `denials.log`, no new file in `sessions/` since the install and no `active` flag; `state.json` says mode
  `anthropic`, problem `disabled`. The supervisor's cycle went on as usual: the subagents launched after the install
  passed the gate.

## 12. The context of a reserve run (RP: no context of the machine; the sandbox denies it; a detector)

- [x] 12.1 The launch of D12 with the mechanism chosen in 0.4: the child loads no global instruction file, no rule,
  no memory and no user-level server; the sandbox stays mandatory and the hooks the launcher names keep running
  (depends on 0.4). Check: with the fake CLI, tests «the child's home is the private one», «the sandbox settings are
  still passed», «a caller's settings argument is still discarded».
- [x] 12.2 `sandbox.mandatory_deny_read`: added to the sandbox denials and to the file-tool denies whatever the
  machine's piece says; the launcher checks the settings it built and refuses to start when one is missing (D12).
  Check: tests «a machine piece that names none of them», «a missing denial», «an older override».
- [x] 12.3 The preamble gains the lines listed by 0.4 (D12). Check: tests «a commit of the run carries no attribution»
  (the fake CLI reads the preamble from its input), «the preamble names no project».
- [x] 12.4 `fallback-mode doctor`: the context check, one line per mandatory location, a failure naming the ones not
  denied, and a line on `other_checkouts` (D12; since 14.3 an `ok` line, the home being denied whole, instead of the
  warning on an empty list). Check: tests «every location denied», «one location not denied», «checkouts under the
  home are denied with it».
- [x] 12.5 The canary test with the real CLI (the class of the credential test): a canary file in each mandatory
  location and in another checkout, and the recording loopback endpoint. Check: no recorded request body contains a
  canary; the test fails when the test removes one denial; the test is skipped where the real CLI is absent, as the
  credential test is.

## 14. The independent security review (D13; 2026-12-10)

Where D15 deleted a test named here, the check names the test that replaced it. Every check below is a test of `scripts/toolkit/tests/pieces/test_fallback_mode.py`, run with
`python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_mode.<Class>[.<test>]`.

- [x] 14.1 The check runs in the run's sandbox (`guard.check_command`, bubblewrap from the run's settings), and is not
  run without it (D13.1). Check: `RunGuardTests.test_run_guard_the_check_runs_in_the_sandbox` (no home canary, no
  loopback connection, no socket of the user, no session bus, no other process's environment, the worktree
  writable),
  `RunGuardTests.test_run_guard_without_bubblewrap_the_check_is_refused_never_run_bare`,
  `RunExecTests.test_run_exec_an_error_that_echoes_the_credential_keeps_it_out_of_every_file` (the check no longer
  sees the credential).
- [x] 14.2 Refs: the gate denies branch rewrites and protected names; the runner snapshots and restores every other
  ref and `HEAD` and fails the run with reason `refs` (D13.2). Check:
  `GateKimiTests.test_gate_kimi_branch_rewrites_and_protected_branch_names_are_denied`,
  `GateKimiTests.test_gate_kimi_a_commit_or_cherry_pick_on_a_protected_branch_is_denied`,
  `RunGuardTests.test_run_guard_refs_the_run_moves_stay_in_its_private_clone`,
  `LauncherContextRealCliTests.test_launcher_real_cli_the_developers_repository_is_out_of_the_runs_reach`
  (the real CLI on a linked worktree: the refs of the common directory are writable in its sandbox, so the
  snapshot is the guarantee).
  *Superseded by D15 (section 16): the run works in a private clone; the snapshot, the restore and the linked
  worktree test are gone.*
- [x] 14.3 The home denied whole, an allow-list for what a run reads, mandatory denials the machine's piece cannot
  weaken, `doctor` without the empty-`other_checkouts` warning (D13.3, D12). Check:
  `LauncherTests.test_launcher_the_machines_piece_cannot_weaken_the_mandatory_denials` (replaces the test that
  accepted an empty `deny_read`), `LauncherTests.test_launcher_a_worktree_that_holds_a_denied_location_refuses_to_start`,
  `DoctorContextTests.test_doctor_checkouts_under_the_home_are_denied_with_it`,
  `LauncherContextRealCliTests.test_launcher_real_cli_sends_no_canary_of_the_machine_context` (the real CLI; canaries
  in the configuration directory, the module's state, the account store, the question queue, the test-account store,
  the vault, a forge login, a file of the home that no rule names, the per-user temporary root of Claude Code, and
  the environment of another process).
- [x] 14.4 Authorship: the runner checks author, committer and message of every new commit (reason `authorship`);
  the launcher wires the authorship hook into the child; the gate checks a push (D13.4). Check:
  `RunGuardTests.test_run_guard_a_commit_with_another_identity_never_reaches_the_store` (since D18 the runner writes
  the one commit with the repository identity; the import still refuses another author or committer),
  `RunGuardTests.test_run_guard_a_commit_message_with_attribution_fails_the_run`,
  `GateKimiTests.test_gate_kimi_every_push_is_denied_the_runner_publishes`.
  *The gate's push check is superseded by D15.6 (the gate denies every push; the runner pushes): 16.5.*
- [x] 14.5 The gate fails closed in a reserve process; the launcher exits 3 without the gate (D13.5). Check:
  `GateKimiTests.test_gate_kimi_any_error_of_the_gate_denies_in_a_reserve_process`,
  `GateKimiTests.test_gate_kimi_a_gate_that_cannot_load_its_library_blocks_a_reserve_process`,
  `GateFailopenTests.test_gate_failopen_a_git_error_denies_in_a_reserve_process`,
  `LauncherTests.test_launcher_without_the_gate_installed_refuses_to_start`, and the contract probe «malformed input in
  a reserve process is denied».
- [x] 14.6 A run whose runner died ends `runner_lost`, its refs restored and its probe released (D13.6). Check:
  `RunGuardTests.test_run_guard_a_run_whose_runner_died_ends_runner_lost_and_frees_the_probe`,
  `RunGuardTests.test_run_guard_a_run_whose_runner_lives_is_left_alone`.
  *Under D15 its commits are imported with every check and its clone removed: 16.3.*
- [x] 14.7 A timeout kills the whole process group (D13.7). Check:
  `RunGuardTests.test_run_guard_a_timeout_kills_the_whole_process_group`.
- [x] 14.8 A credit refusal is looked for on standard output too, when there is no `RESULT` line (D13.8). Check:
  `RunGuardTests.test_run_guard_a_credit_refusal_on_standard_output_is_recognised`,
  `RunExecTests.test_run_exec_credit_refusal_ignores_http_status_in_model_output`.
- [x] 14.9 The resolved credential path reaches the child (D13.9). Check:
  `LauncherTests.test_launcher_hands_the_resolved_token_path_to_the_reserve_process`.
- [x] 14.10 Spec conformance (D13.10): the launcher adds `--strict-mcp-config` and no test passes it; the real-CLI
  canary test runs on a linked worktree; a marked review needs a cheap model and a read-only agent type; the cloud
  setup installs the CLI best-effort and says `claude absent` otherwise. Check:
  `LauncherTests.test_launcher_no_mcp_server_of_the_caller_or_the_worktree_is_started`,
  `LauncherContextRealCliTests` (linked worktree), `GateRelayTests.test_gate_relay_a_review_must_be_cheap_and_read_only`,
  the contract probe «a marked review on an expensive model is refused», `bash -n scripts/cloud/setup.sh`. Whether
  the cloud session installs the CLI is measured by the next `full` cloud run (10.2), not here.
  *Under D15 the real-CLI tests run in the run's private clone of a linked worktree's branch: 16.4.*
- [x] 14.11 The two probes of the review (`probe_review`, `gate_probe`) re-run against bubblewrap and a loopback
  endpoint after the fixes. Check: every decoy of the read probe blocked (forge login, account state, held prompts,
  test-account store, question queue, Claude login, vault); on the linked worktree the commit works and the
  configuration, hooks, main checkout and session bus are refused, while `update-ref` on `main` succeeds inside the
  CLI's sandbox and is put back by the snapshot; the gate probe denies `branch -f`, `branch -D`, `update-ref` and a
  push to `main`, and leaves a commit with another author or a trailer to the runner, which ends it `failed`
  (`authorship`). The probes are kept as the regression tests of 14.1-14.8.
  *Re-run against D15 in 16.8.*

## 15. The second security review (D14; 2026-12-10)

Where D15 deleted a test named here, the check names the test that replaced it. Every check below is a test of `scripts/toolkit/tests/pieces/test_fallback_mode.py`, run with
`python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_mode.<Class>[.<test>]`; each reproduces a probe of
the review and now defeats it.

- [x] 15.1 Git outside the sandbox runs nothing a repository file names: hardened calls in the guard, the runner, the
  queue and the gate, with the directories and identity recorded before the model started; the check mounts `.git`
  read-only, refuses without it and gets private temporary directories (D14.1). Check:
  `RunIsolationTests.test_isolation_hardened_git_runs_no_program_a_planted_git_dir_names` (probe test_d, with a
  control that the plant runs a program for ordinary git),
  `RunIsolationTests.test_isolation_the_check_cannot_write_the_git_directory_of_the_clone` (probe test_c end to
  end), `RunIsolationTests.test_isolation_the_check_needs_a_real_git_pointer_and_gets_private_temporary_directories`,
  `RunIsolationTests.test_isolation_without_its_own_repository_the_model_never_starts` (a record of the
  older format: refs put back, remote-tracking refs left alone, commits not trusted).
  *The record of git directories is superseded by D15.1 (the isolation record); the hardening stays: 16.2.*
- [x] 15.2 The common git directory is written only where a run works (`denyWrite`), and files planted there are
  moved aside with reason `git_state` (D14.2). Check:
  `LauncherContextRealCliTests.test_launcher_real_cli_the_developers_repository_is_out_of_the_runs_reach`
  (the real CLI: commit, log, status, diff, stash, rebase, worktree list and push work; fifteen plants refused by
  the sandbox and the other two moved aside; the main checkout's next commit has one parent),
  `RunIsolationTests.test_isolation_merge_head_locks_and_state_files_of_the_run_never_reach_the_developer`,
  `LauncherContextRealCliTests.test_launcher_real_cli_the_main_checkout_stays_usable_while_a_run_works` (no mask
  that makes git report a merge, bisect or rebase under way appears on the disk during a run; the developer's
  `status`, `log`, `fsck` and `rebase` are clean after it).
  *Superseded by D15 (no `denyWrite`, no `git_state`): 16.4.*
- [x] 15.3 The authorship check walks the history the objects hold and hashes every commit again (D14.3). Check:
  `RunIsolationTests.test_isolation_authorship_sees_the_history_the_objects_hold` (one subtest each for grafts,
  a shallow file and a replace ref, each with a control that the plant hides the commit from ordinary git).
- [x] 15.4 A run never reads another run's temporary files nor the system temporary directories (D14.4). Check:
  `LauncherContextRealCliTests.test_launcher_real_cli_a_run_never_reads_another_runs_temporary_files` (probe test_f),
  `LauncherContextTests.test_launcher_the_sandbox_settings_are_still_passed`,
  `LauncherContextRealCliTests.test_launcher_real_cli_sends_no_canary_of_the_machine_context` (a canary in the runs'
  parent and in each system temporary directory).
- [x] 15.5 Remote-tracking refs are recorded and put back without failing the run; a queued run's push is checked
  from its recorded boundary (D14.5). Check:
  `RunIsolationTests.test_isolation_the_runner_pushes_a_done_run_and_nothing_else`,
  `GateKimiTests.test_gate_kimi_every_push_is_denied_the_runner_publishes` (with a control that a
  forged remote-tracking ref hides the commit outside a run).
  *Superseded by D15.6: 16.5.*
- [x] 15.6 A gate that does not decide in time blocks the call (D14.6). Check:
  `LauncherContextRealCliTests.test_launcher_real_cli_a_gate_that_does_not_answer_in_time_blocks_the_call` (the real
  CLI, a gate that sleeps), `GateDeadlineTests.test_gate_command_blocks_when_the_gate_does_not_answer_in_time`,
  `GateDeadlineTests.test_gate_with_a_hanging_git_the_call_is_denied_within_the_bound`,
  `LauncherContextTests.test_launcher_the_gate_of_a_reserve_process_keeps_running_and_commits_carry_no_attribution`.
- [x] 15.7 The restore is compare-and-swap against the record taken when the model ended (D14.7). Check:
  `RunIsolationTests.test_isolation_a_branch_the_developer_moved_during_the_run_is_not_touched`,
  `RunGuardTests.test_run_guard_a_run_whose_runner_died_ends_runner_lost_and_frees_the_probe`.
  *Superseded by D15.5 (the import moves only the run's branch, compare-and-swap or fast-forward): 16.3.*
- [x] 15.8 The review's probes re-run against the final head: `probe2` test_c (the check's plant of `.git` is
  refused, no program runs on a later `git status`), test_d (the plant is refused and the runner's walk runs
  nothing), test_f (another run's files are not found), the graft probe (the foreign commit is reported with grafts
  planted), and the `denyWrite` matrix of 15.2.
  *Re-run against D15 in 16.8.*

## 16. The third security review: each run in a repository of its own (D15; 2026-12-10)

Every check below is a test of `scripts/toolkit/tests/pieces/test_fallback_mode.py`, run per class with
`python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_mode.<Class>[.<test>]`.

- [x] 16.1 The runner clones the run's branch alone into a 0700 directory under the run temporaries' root, with no
  alternate and no shared inode, records `isolation.json`, starts the model there, and does not start it without the
  clone (reason `isolation`) (D15.1-3). Check:
  `RunIsolationTests.test_isolation_the_clone_shares_nothing_with_the_developers_store_and_is_removed`,
  `RunIsolationTests.test_isolation_without_its_own_repository_the_model_never_starts`,
  `RunExecTests.test_run_exec_sends_the_preamble_and_brief_and_records_a_done_result`.
- [x] 16.2 The export runs git only inside bubblewrap, before the check; hardened git runs nothing a planted git
  directory names; the check cannot write the clone's `.git` and refuses a symlinked one (D15.4, D15.9). Check:
  `RunIsolationTests.test_isolation_hardened_git_runs_no_program_a_planted_git_dir_names`,
  `RunIsolationTests.test_isolation_the_check_cannot_write_the_git_directory_of_the_clone`,
  `RunIsolationTests.test_isolation_the_check_needs_a_real_git_pointer_and_gets_private_temporary_directories`.
- [x] 16.3 The import goes through a quarantine (`index-pack --strict`, ancestry, the raw-object authorship walk)
  and moves only the run's branch; a branch the developer moved is not touched; a lost runner's run is imported the
  same way (D15.5). Check: `RunIsolationTests.test_isolation_a_poisoned_or_malformed_object_of_the_run_is_refused`,
  `RunIsolationTests.test_isolation_a_foreign_commit_hidden_in_the_clone_is_never_imported`,
  `RunIsolationTests.test_isolation_authorship_sees_the_history_the_objects_hold`,
  `RunIsolationTests.test_isolation_a_symbolic_ref_cannot_move_a_protected_branch`,
  `RunIsolationTests.test_isolation_a_branch_the_developer_moved_during_the_run_is_not_touched`,
  `RunIsolationTests.test_isolation_merge_head_locks_and_state_files_of_the_run_never_reach_the_developer`,
  `RunGuardTests.test_run_guard_refs_the_run_moves_stay_in_its_private_clone`,
  `RunGuardTests.test_run_guard_a_run_whose_runner_died_ends_runner_lost_and_frees_the_probe`.
- [x] 16.4 The real CLI cannot read or write the developer's repository: loose and packed objects, `MERGE_HEAD`,
  lock files, hooks, configuration, the worktree's git directory and the main checkout are refused; ordinary git
  works in the clone; a full listing of the developer's `.git` is unchanged during the run and after it changes only
  by the import; `git fsck --full` is clean before and after (D15.10). Check:
  `LauncherContextRealCliTests.test_launcher_real_cli_the_developers_repository_is_out_of_the_runs_reach`,
  `LauncherContextRealCliTests.test_launcher_real_cli_the_main_checkout_stays_usable_while_a_run_works`.
- [x] 16.5 The gate denies every push; the runner pushes a `done` run with new commits and nothing else (D15.6).
  *Superseded by 17.1 (D16.2): the runner no longer pushes.* Check:
  `GateKimiTests.test_gate_kimi_every_push_is_denied_the_runner_publishes`.
- [x] 16.6 The launcher refuses to start inside a repository outside its run's clone (m3, D15.8). Check:
  `LauncherContextTests.test_launcher_refuses_to_start_in_a_repository_outside_its_runs_clone`.
- [x] 16.7 The identity comes from `GIT_AUTHOR_*` when the environment names it, else from the configuration; no
  other `GIT_*` variable reaches the run's git, and the tests strip them (D15.1). Check:
  `RunIsolationTests.test_isolation_the_identity_comes_from_the_environment_when_it_names_one`,
  `HermeticGitTests.test_hermetic_the_tests_that_failed_in_the_cloud_pass_under_its_git_environment` (the tests that
  failed in the cloud, run under a fake `GIT_AUTHOR_*`, `GIT_COMMITTER_*` and `GIT_CONFIG_*`).
- [x] 16.8 Every probe of the three reviews (`probe_review`, `gate_probe`, `probe2` and `probe2b` a-f, the graft
  probe, `probe3` 1-7, the hardened, symbolic-ref and packed probes) re-run against D15 with the real CLI, bubblewrap
  and a loopback endpoint: each attack fails. The probes were throwaway scripts; their per-finding results are in
  the project's `Estado.md` entry of 2026-12-10 in the vault, and the tests of 16.1-16.7 and 16.9 are their
  regression tests in this repository.
- [x] 16.9 The export reads only a real `.git` directory with real `objects` and `objects/info` directories: a
  `gitdir:` file or a symbolic link in their place (which made git or bubblewrap read a git directory of the run's
  choosing) fails the run `import` and imports nothing (D15.4). Check:
  `RunIsolationTests.test_isolation_a_git_file_or_link_in_place_of_the_clones_git_directory_is_never_read` (with a
  control: without the check, the symbolic links were followed and the run was imported),
  `RunExecTests.test_run_exec_git_variables_of_the_runners_environment_never_reach_the_child`.

## 17. The fourth security review: nothing outside a sandbox runs what a run wrote (D16; 2026-12-10)

- [x] 17.1 The import moves the branch ref only, by a compare-and-swap `update-ref`; a checkout on the branch is
  detached at the starting commit with its index and files unchanged; the runner never pushes; the result lists the
  detached checkouts and the paths to review; a failed run is imported the same way (B1, B2, minor 3; D16.1-2).
  Check: `RunIsolationTests.test_isolation_the_import_moves_the_ref_only_and_nothing_the_run_wrote_runs` (in-tree
  `core.hooksPath`, a required filter, a remote, the developer's own push afterwards: no marker),
  `RunIsolationTests.test_isolation_a_failed_run_reaches_the_ref_only_too`,
  `RunIsolationTests.test_isolation_the_next_brief_goes_on_the_checkout_an_import_detached` (queued on the detached
  checkout without switching back),
  `LauncherContextRealCliTests.test_launcher_real_cli_the_developers_repository_is_out_of_the_runs_reach` (only the
  ref, the pack and the worktree's `HEAD` change).
  *The branch move and the detached checkout are superseded by D17.1 (a quarantine ref only):
  `RunIsolationTests.test_isolation_the_next_run_starts_from_the_published_branch_never_from_quarantine`.*
- [x] 17.2 The supervisor publishes after review: `global/rules/proveedor-de-reserva.md` («commitea; la publica la
  supervisora tras revisarla») and `reference/modo-reserva.md` (diff without a checkout, `review_paths` first, the
  check in its sandbox or the cloud, never locally unsandboxed); the gate's push denial says so (D16.2). Check:
  `GateKimiTests.test_gate_kimi_every_push_is_denied_the_runner_publishes`.
- [x] 17.3 A commit with an `encoding` header other than UTF-8, bytes that are not strict UTF-8, a NUL in its
  message or more than 1 MiB is refused; the attribution pattern is matched on the message, its NFKC form and the
  raw object (B3, D16.4). Check:
  `RunIsolationTests.test_isolation_a_message_encoding_cannot_hide_an_attribution_trailer` (IBM037 with a `git log`
  control, UTF-7, Latin-1 bytes, NUL).
- [x] 17.4 The read view is an allow-list: the CLI sandbox denies every other entry of `/` and `/etc`; the export and
  the check build the view on an empty root; `doctor` checks that `/home`, `/root`, `/mnt`, `/media`, `/srv`,
  `/opt`, `/var` and `/run` are outside it, and its FAIL test no longer depends on the host (B4, D16.5). Check:
  `LauncherContextRealCliTests.test_launcher_real_cli_the_read_view_is_an_allow_list` (fails on the deny-list: a
  canary in `/run/user/<uid>`, `/etc/passwd`, `/etc/hostname`, listed `/mnt`),
  `DoctorContextTests.test_doctor_every_location_is_denied`,
  `DoctorContextTests.test_doctor_a_system_place_left_visible_fails`,
  `DoctorContextTests.test_doctor_one_location_not_denied_fails_and_names_it`.
- [x] 17.5 What a run wrote reaches a model as data: `untrusted_fields` in the result, a first line of `run logs`,
  `blocked_why` for a blocked run's text, token-only reasons in `run result`, `run wait` and `FALLBACK_RUN`
  (minor 5, D16.3). Check: `RunIsolationTests.test_isolation_what_the_run_wrote_reaches_a_model_as_data`,
  `FallbackWatchTest.test_a_reason_the_run_wrote_never_reaches_the_signal`.
- [x] 17.6 A new gitlink or `.gitmodules` is refused against each parent; removing one is allowed (minor 6, D16.6).
  Check: `RunIsolationTests.test_isolation_a_submodule_of_the_run_is_never_imported`.
- [x] 17.7 The gate reads a `.git` file through 4 KiB; index-pack is bounded (memory, CPU, input size, one thread);
  git's errors keep their last 600 characters and the grafts hint is gone; the runner's unit has `MemoryHigh`, never
  `MemoryMax` (minors 1, 2, 4; D16.7). Check:
  `RunIsolationTests.test_isolation_the_gate_reads_a_bounded_git_file`,
  `RunExecTests.test_run_exec_add_now_probes_the_provider_and_starts_immediately_in_anthropic_mode`,
  `RunIsolationTests.test_isolation_index_pack_is_bounded_and_git_keeps_its_reason` (a 64 KiB pack whose delta
  expands to 6 GiB).
- [x] 17.8 The launcher's refusal is tested with a valid provider configuration and for the isolation reason itself:
  a main checkout, a folder of it or above it, a run id without a clone, the run id in the main checkout or in the
  developer's worktree, a link to the worktree; controls start outside every repository and in the run's own clone
  (minor 7). Check: `LauncherContextTests.test_launcher_refuses_to_start_in_a_repository_outside_its_runs_clone`.
- [x] 17.9 The review's probes re-run against D16 with bubblewrap (`r4_plumb` T1-T8 and T4b, `probe_r4` a, b, d,
  f): each attack fails. The probes were throwaway scripts; their results are in the project's `Estado.md` entry of
  2026-12-10 in the vault, and the tests of 17.1-17.8 are their regression tests.

## 18. The fifth security review: unreviewed run output never feeds anything automatic (D17; 2026-12-10)

- [x] 18.1 The import writes a create-only quarantine ref `refs/fallback/<run>/<n>` and never a branch; detach and
  reattach are gone, and so is the next brief on a detached checkout (B1, minor 1; D17.1). Check:
  `RunIsolationTests.test_isolation_the_import_moves_the_ref_only_and_nothing_the_run_wrote_runs`,
  `RunIsolationTests.test_isolation_a_failed_run_reaches_the_ref_only_too`,
  `RunIsolationTests.test_isolation_a_symbolic_ref_cannot_move_a_protected_branch`,
  `RunIsolationTests.test_isolation_a_branch_the_developer_moved_during_the_run_is_not_touched`,
  `LauncherContextRealCliTests.test_launcher_real_cli_the_developers_repository_is_out_of_the_runs_reach` (only
  packs and `refs/fallback` change).
- [x] 18.2 Every run starts from the published branch; a retry after a credit refusal too, with a preamble line that
  says the earlier commits are not on the branch (B1; D17.2). Check:
  `RunIsolationTests.test_isolation_the_next_run_starts_from_the_published_branch_never_from_quarantine`,
  `RunLatchTests.test_run_latch_a_retry_starts_again_from_the_published_branch`.
- [x] 18.3 The CLI loads no setting source (`--setting-sources ''`), `CLAUDE.md` and `.claude/rules` reach it only
  from the reviewed base through `--append-system-prompt-file`, its home and temporary directory are private and out
  of the run's reach, the hooks run `python3 -I`, and the import refuses `.claude/**`, `.mcp.json` and
  `CLAUDE.local.md` (B1, B2, P1, P7a, P8b; D17.3). Check, one layer each:
  `RunIsolationTests.test_isolation_a_run_cannot_import_configuration_the_cli_would_load` (import),
  `RunIsolationTests.test_isolation_the_reviewed_instructions_come_from_the_base_only` (base),
  `LauncherContextRealCliTests.test_launcher_real_cli_sends_no_canary_of_the_machine_context` (launcher: the base
  canaries leave, the clone's do not, the planted hook and `disableAllHooks` do nothing),
  `LauncherContextRealCliTests.test_launcher_real_cli_the_clone_configuration_detector_fails_without_the_restriction`,
  `LauncherContextRealCliTests.test_launcher_real_cli_the_clis_own_home_is_out_of_the_runs_reach` and
  `LauncherContextRealCliTests.test_launcher_real_cli_the_home_detector_fails_with_the_home_writable_and_user_settings_loaded`
  (hot reload and `.pth` through the CLI's home).
- [x] 18.4 Bounds: `prepare` measures the base tree and clones with `--no-checkout`, then checks out inside bubblewrap;
  the import caps blob size and tree growth in bytes and entries, counted with multiplicity; an export stopped by
  its size or time limit names the exit and the signal (B3; D17.4). Check:
  `RunIsolationTests.test_isolation_the_import_bounds_what_the_runs_objects_expand_to`,
  `RunIsolationTests.test_isolation_a_base_larger_than_the_checkout_allows_never_reaches_a_checkout`.
- [x] 18.5 Credit is read only from the CLI's structured result (`--output-format json`, `is_error`,
  `api_error_status`), never from text the run wrote (minor 3; D17.5). Check:
  `RunExecTests.test_run_exec_structured_cli_credit_error_is_recognised`,
  `RunExecTests.test_run_exec_credit_is_never_read_from_text_the_run_wrote`.
- [x] 18.6 Review procedure: data-only diff, `run commits`, escapes removed from `run logs`, `run result` and
  `run commits`; review, then fast-forward and push, then the cloud check, then the next brief
  (`reference/modo-reserva.md`, `proveedor-de-reserva.md`; minor 5, minor 6; D17.6). Check:
  `RunOutputTests.test_run_output_terminal_escapes_are_removed_from_logs_results_and_commits`,
  `ReserveReferenceTest.test_a_finished_run_is_checked_before_it_is_integrated` (in `test_supervisor_reserve_text.py`).
- [x] 18.7 The relay's own attribution check reads the commit as a reader sees it (format characters, confusables,
  CRLF, spaces) and refuses `Signed-off-by`, `Written by` and `Generated … with` naming Claude or Anthropic; the gaps
  of the global gate are written in D17.7 for the owner, who keeps that gate (minor 2). Check:
  `RelayAttributionTests.test_relay_attribution_refuses_every_bypass_of_the_probe`,
  `RelayAttributionTests.test_relay_attribution_lets_the_owners_name_and_a_topic_through`.
- [x] 18.8 A synthetic `/etc/hosts` in every sandbox; mountinfo and directory names are written as residual (minor 4;
  D17.8). Check: `RunOutputTests.test_run_output_the_check_sees_a_synthetic_hosts_file`.
- [x] 18.9 The run's git, the export and the check work with a system git configuration that exists but is denied
  (`GIT_CONFIG_NOSYSTEM=1`). Check: the `SYSCONFIG` probe of
  `LauncherContextRealCliTests.test_launcher_real_cli_the_developers_repository_is_out_of_the_runs_reach`.
- [x] 18.10 Every probe of rounds 1 to 5 fails against the new code; probes written for removed APIs are adapted to
  the new ones. Check: the probe runs listed in the report of this round.

## 19. The sixth security review: the run never writes git, and the CLI runs inside the launcher's sandbox (D18; 2026-12-10)

- [x] 19.1 Lever 1: the CLI's sandbox denies writing the clone's `.git`; the run edits the work tree and writes
  `.fallback-commit-message`; the preamble says so (P4; D18.1). Check:
  `LauncherContextRealCliTests.test_launcher_real_cli_the_developers_repository_is_out_of_the_runs_reach` (every
  write to `.git` refused, `HEAD` unchanged, the quarantine commit carries the message and the identity).
- [x] 19.2 The export builds one commit of the final tree in a scratch git directory, parent the base; the import
  requires that one commit and exactly the objects it adds; `export.pack` is removed (P3, P5; D18.2, D18.3). Check:
  `RunIsolationTests.test_isolation_a_hostile_run_plants_every_vector_and_only_the_reviewed_tree_comes_back`. The
  import's own checks stay as the second layer and are fed crafted packs (`RunBase.import_crafted`): the tests of
  message encodings, import bounds, submodules, poisoned objects and a hidden foreign commit check both layers.
- [x] 19.3 Free space and a disk cap per run: checks before prepare, export and import, a watchdog while the model
  works, `RLIMIT_FSIZE` (P3; D18.4). Check: `RunOutputTests.test_run_output_a_run_that_fills_its_clone_is_stopped`.
- [x] 19.4 Lever 2: the whole CLI inside the launcher's bubblewrap with the network shared; the nested probe refuses
  with exit 3 where nesting fails; the gate's records relayed bounded (P4; D18.5). Check:
  `LauncherTests.test_launcher_runs_the_whole_cli_inside_an_outer_sandbox_without_the_host_network` (the network
  shared until 19.10),
  `LauncherTests.test_launcher_refuses_with_exit_3_where_a_sandbox_cannot_start_inside_another`,
  `LauncherTests.test_launcher_relays_the_gates_records_to_the_module_bounded`,
  `LauncherContextRealCliTests.test_launcher_real_cli_sends_no_canary_of_the_machine_context` (both layers) and
  `LauncherContextRealCliTests.test_launcher_real_cli_the_inner_sandbox_alone_sends_no_canary` (lever 1 alone); the
  detector, clone-configuration and home controls are contained with the outer sandbox and succeed without it.
- [x] 19.5 The model and the check run bounded: time limit with the whole group stopped, the head of each stream,
  replacement decoding; `run logs` bounded (P2; D18.6). Check:
  `RunOutputTests.test_run_output_a_process_is_stopped_at_its_limit_with_its_whole_group`,
  `RunOutputTests.test_run_output_is_bounded_and_decoded_with_replacement`,
  `RunOutputTests.test_run_output_logs_prints_a_bounded_regular_file_only`.
- [x] 19.6 The gate: in a run git only reads, inside the clone; `GIT_*=`, `--git-dir`, `--work-tree`, `-C` and `cd`
  outside it refused; `.git` and `HEAD` opened without following links; no path or branch in a refusal (P1;
  D18.7). Check: part 3 of the hostile-run test and
  `GateKimiTests.test_gate_kimi_an_isolated_run_only_reads_git_inside_its_clone`.
- [x] 19.7 The probes of rounds 1 to 6 fail against the new code, each in its two-layer form (refused through the
  real run path; planted from outside and contained; succeeding on the previous head). Check: the probe runs listed
  in the report of this round.
- [x] 19.8 Hosts that cannot nest bubblewrap (the cloud test runner): the nested probe is split out of `preflight`
  (`sandbox.nesting_problem`) and runs after the configuration refusals and before the provider is touched; the tests
  that need both layers for real skip by that same check with the cause in the reason, and the fail-closed exit 3 is
  checked on every host (D18.5). Check: `LauncherAuthTests` (both tests skip where nesting is unavailable),
  `LauncherContextTests.test_launcher_a_missing_denial_refuses_to_start` (passes with nesting forced off; fails
  without the reordering), `LauncherTests.test_launcher_refuses_with_exit_3_where_a_sandbox_cannot_start_inside_another`
  (stub, forced check, no provider request) and
  `LauncherTests.test_launcher_with_the_hosts_own_bubblewrap_refuses_with_exit_3_where_it_cannot_nest` (real
  bubblewrap, skipped where it can nest). Evidence: the three failures of the cloud run 20261210-121135-6f3e.
- [x] 19.9 The seventh review, major 1: the check runs under the disk watchdog (clone and its temporary directory),
  `RLIMIT_FSIZE` and `RLIMIT_AS` (`runs.check_memory_max_mib`); after a disk stop of the model nothing is checked,
  exported or imported (D18.8). Check: `RunOutputTests.test_run_output_the_check_writes_no_file_past_the_cap_and_has_a_memory_bound`,
  `RunOutputTests.test_run_output_a_check_that_fills_the_disk_is_stopped`,
  `RunOutputTests.test_run_output_a_run_stopped_for_disk_is_not_checked_exported_or_imported` (each fails without
  its change). Evidence: the reviewer's disk1 and disk2 scenarios, before `written_mib 700` and reason `import`,
  after `EFBIG` at 64 MiB and `disk_cap` with `check_exit 126`, nothing imported, clone removed.
- [x] 19.10 The seventh review, major 2: `GIT_ALLOW_PROTOCOL` set in every hardened git; no variable of the desktop
  session reaches the CLI; the outer sandbox has no network of the host and reaches the provider through the
  launcher's socket relay (D18.8). Check:
  `LauncherContextTests.test_launcher_the_authorship_hook_git_runs_no_transport_the_clone_allows`,
  `LauncherContextTests.test_launcher_the_hardened_git_of_the_hooks_and_the_runner_runs_no_transport`,
  `LauncherTests.test_launcher_the_cli_gets_no_variable_of_the_desktop_session`,
  `LauncherTests.test_launcher_runs_the_whole_cli_inside_an_outer_sandbox_without_the_host_network`,
  `ProviderRelayTests.test_relay_reaches_the_provider_and_nothing_else`,
  `ProviderRelayTests.test_relay_the_outer_sandbox_reaches_no_service_of_the_host_and_the_provider_through_the_relay`
  (each fails without its change) and `LauncherContextRealCliTests` (11 tests, the real CLI through the relay).
  Evidence: the reviewer's `chain.py … outer`, before two markers (`Seccomp: 0`, X11 `ACCEPTED`), after none; with
  the git change removed the markers come back with X11 `Connection refused`.
- [x] 19.11 The seventh review, minor 1: a queued run's launcher directory carries the run id and the model's
  watchdog counts it (D18.8). Check:
  `RunOutputTests.test_run_output_what_the_model_writes_in_its_cli_temporary_directory_counts_toward_the_cap`,
  `LauncherContextTests.test_launcher_refuses_to_start_in_a_repository_outside_its_runs_clone`. Evidence: the
  reviewer's disk1 (`model-tmpdir`), before 400 MiB written and 70 s unstopped, after `disk_cap` at the first poll.
- [x] 19.12 The seventh review, minor 2: the disk walk opens each directory with `O_NOFOLLOW | O_DIRECTORY`
  relative to its parent and lists it through the descriptor (D18.8). Check:
  `RunOutputTests.test_run_output_the_disk_walk_follows_no_directory_swapped_for_a_link` (a mocked swap; the
  previous walk counted the 4 MiB outside tree).
- [x] 19.13 The seventh review, minor 3: the locations only the gate needs reach its hook command alone (D18.8).
  Check: `LauncherContextTests.test_launcher_the_childs_home_is_the_private_one`,
  `LauncherContextTests.test_launcher_the_gate_of_a_reserve_process_keeps_running_and_commits_carry_no_attribution`,
  `LauncherContextTests.test_launcher_hands_the_resolved_token_path_to_the_reserve_process`,
  `LauncherTests.test_launcher_relays_the_gates_records_to_the_module_bounded`. Evidence: the reviewer's env1, before
  `ASK_QUEUE_DIR`, `CLAUDE_TOOLKIT_CONFIG_DIR`, `FALLBACK_MODE_HOME`, `XDG_RUNTIME_DIR`, `DISPLAY`, `XAUTHORITY`
  and `DBUS_SESSION_BUS_ADDRESS` in the CLI's environment, after none of them; the gate still refuses the real
  question queue.
- [x] 19.14 The seventh review, minor 4: the module's 0755 entry points committed executable; the export keeps a
  bounded tail of its git's output; a failed check's commit stays in quarantine, written in D18.8. Check:
  `InstallTests.test_install_every_entry_point_the_module_installs_executable_is_executable_in_git`,
  `RunOutputTests.test_run_output_the_export_keeps_a_bounded_tail_of_its_gits_output` (544 MB peak before, bounded
  after).
- [x] 19.15 The eighth review, major 1: a directory a run hides by its mode is widened through its own descriptor
  and measured, and whatever the walk cannot open or list counts as past the cap; directory blocks count, a file
  with several links once (D18.9). Check:
  `RunDiskBoundTests.test_disk_a_directory_hidden_with_chmod_is_measured_or_counts_as_past_the_cap`,
  `RunDiskBoundTests.test_disk_the_walk_counts_directories_once_per_hard_link_and_blocks_of_sparse_files` (each
  fails against the runner of 4b5a7d4). Evidence: the reviewer's `hide` scenario (200 MiB in a mode-000 directory,
  cap 64 MiB), before `done` after 57 s, after `disk_cap` with model exit 143, 8 s into the runner; its check
  variant, before check exit 0, after the check stopped (exit -15, `check_failed`), 14 s into the runner.
- [x] 19.16 The eighth review, major 2: every removal of the launcher, the check and the runner restores modes and
  retries; the runner removes the launcher's directory once the model's group is gone and the check's after it;
  the queue sweeps the tagged directories of its own ended runs that no living process holds (D18.9). Check:
  `LauncherTests.test_launcher_removes_its_temporary_directory_whatever_modes_the_cli_left`,
  `RunDiskBoundTests.test_disk_the_runner_removes_what_the_launcher_and_the_check_left_whatever_their_modes`,
  `RunDiskBoundTests.test_disk_the_queue_sweeps_temporaries_no_living_process_holds`. Evidence: the reviewer's
  `kill` scenario with a one-minute timeout, before 89 MiB of the launcher's directory left at the end, after the
  directory gone a minute into the run; a SIGKILL of the launcher, its directory removed by the runner; the `hide`
  scenario's mode-000 directories removed with their runs.
- [x] 19.17 The eighth review, minor 1: the free space of the run's file systems read every second, a walk at once
  when they lost more than the room left; files held open after deletion count (D18.9). Check:
  `RunDiskBoundTests.test_disk_a_burst_is_seen_within_seconds_not_at_the_next_walk` (its bound, `taken < 20`,
  separates the poll of each second, about 3 s here, from the 30-second walk; on a loaded machine it can fail, and
  it is not loosened), `RunDiskBoundTests.test_disk_files_held_open_after_deletion_count_toward_the_cap`. Evidence:
  the reviewer's `burst` scenario (cap 64 MiB), before the free space down at least 770 MiB and the stop at the
  30-second walk, after (400 MiB attempted) its worst sample 174 MiB down, 139 MiB in the run's directories, and
  `disk_cap` 9 s into the runner, the space back once the run ended.
- [x] 19.18 The eighth review, minor 2: every tmpfs of the launcher's, the check's and the export's sandboxes sized
  (`runs.tmpfs_max_mib`, at most an eighth of the cap), their root, `/dev` and hidden directories read-only, the
  check without user namespaces (`--disable-userns`, or not run), and in the run's own cgroup the memory-backed
  files counted every second (D18.9). Check:
  `RunDiskBoundTests.test_disk_every_tmpfs_of_the_launchers_the_checks_and_the_exports_sandbox_is_sized_and_the_rest_read_only`,
  `RunDiskBoundTests.test_disk_a_check_whose_user_namespaces_cannot_be_forbidden_is_not_run`,
  `RunDiskBoundTests.test_disk_without_its_own_cgroup_the_sized_tmpfs_take_their_size_off_the_cap`,
  `RunDiskBoundTests.test_disk_in_the_runs_own_cgroup_files_in_memory_count_toward_the_cap`,
  `RunDiskBoundTests.test_disk_a_runner_in_its_own_cgroup_counts_a_tmpfs_no_walk_sees` (real kernel, a transient
  scope), `LauncherTests.test_launcher_the_outer_sandbox_has_temporary_directories_of_the_configured_size_and_a_read_only_root`
  (each fails with its change undone) and `LauncherContextRealCliTests` (11 tests, the real CLI on the read-only
  root). Evidence: the reviewer's probe, before the check's `/tmp`, `/var/tmp` and `/dev/shm` at 7816 MiB and
  `unshare -Urm … mount -t tmpfs` mounted, after 8 MiB each with ENOSPC, `/`, `/dev`, `/etc` and `/var` read-only
  and `unshare` refused; a run that keeps 96 MiB in the CLI's own `/dev/shm`, `disk_cap` 2 s into a runner in its
  own scope, `done` with 16 MiB in the same scope, and `done` outside a scope (the residual of D18.9).
- [x] 19.19 The eighth review, minor 3: the run's unit carries `TasksMax` and `MemorySwapMax` (D18.9). Check:
  `RunDiskBoundTests.test_disk_the_runs_unit_bounds_its_tasks_and_its_swap`. Evidence: a real `systemd-run --user`
  unit with the dispatcher's properties reads `TasksMax=1024` and `MemorySwapMax=2147483648`, and its cgroup's
  `pids.max` and `memory.swap.max` say the same.
- [x] 19.20 The eighth review, minor 4: the gate of a run refuses with one text every path outside its reach and
  every inline interpreter source, the question queue's path included (D18.9). Check:
  `GateKimiTests.test_gate_kimi_a_run_gets_one_refusal_for_every_path_outside_what_it_reaches` (15 failures against
  the previous gate: the wrong guess passed while the queue's path got the queue's own text).
- [x] 19.21 Follow-up of 19.17: the deleted files a non-dumpable process of a user namespace holds (the CLI's
  `apply-seccomp`) are measured by copying its descriptors with `pidfd_getfd`, every thread's table read, and a
  deleted file that is only mapped counts as unmeasurable (D18.9). Check:
  `RunDiskBoundTests.test_disk_a_process_not_dumpable_in_a_user_namespace_is_measured_through_its_descriptors`.
  Evidence: before, every run with the real CLI stopped as `disk_cap` because that process's descriptor list could
  not be read; after, the real-CLI tests and the scenarios above end as they should.
- [x] 19.22 The ninth review and the cloud failure of the held-open test (D18.9, item 10). Measured in the cloud with
  the `disk-probe` suite (run 20261210-182808-3da0): real root, one ext4, the held file seen and stopped; root reads
  the table of a non-dumpable process, which made the second part of the test expect a stop for a process that holds
  nothing (run 20261210-172934-7544). Major A: what the run's disks lost beyond what the walk measures counts against
  the cap at two polls in a row, with its own reason; the poll of each second reads the free entries (minor B).
  Major B and minor A: iterative removal with one descriptor, every cleanup path and the tick catch any exception,
  the sweep widens a root left mode 000, the runner leaves through `SystemExit` on SIGTERM. Check:
  `DiskWatchdogPollTests` (5, no clock),
  `RunDiskBoundTests.test_disk_a_file_living_only_in_a_message_in_flight_counts_toward_the_cap`,
  `RunDiskBoundTests.test_disk_files_held_open_after_deletion_count_toward_the_cap` (also inside an overlay of a tmpfs
  over an ext4, where the held count alone let 3 MiB through a 1 MiB cap),
  `RunDiskBoundTests.test_disk_removal_goes_to_any_depth_through_any_modes_with_few_descriptors`,
  `RunDiskBoundTests.test_disk_the_sweep_removes_a_temporary_directory_left_mode_000`,
  `RunDiskBoundTests.test_disk_a_runner_stopped_with_sigterm_removes_its_check_s_temporary_directory`,
  `RunGuardTests.test_run_guard_a_lost_run_with_a_chain_deeper_than_the_stack_ends_and_the_queue_goes_on`,
  `RunGuardTests.test_run_guard_a_lost_run_whose_settling_fails_still_ends` and
  `RunOutputTests.test_run_output_a_chain_deeper_than_the_stack_does_not_keep_the_run_from_ending`. Each fails
  against 62439fb (timeout instead of `disk_cap`, `RecursionError`, a run left running, the queue's tick exiting 1, the
  check's temporary directory left after SIGTERM); of the poll tests, run against the old watchdog with only
  `free_entries` added, four fail and the fifth (a loss within the room is not walked) is a guard. In the overlay, the
  held-open test fails at 62439fb (`timeout`) and passes now.
- [x] 19.23 The eleventh review (D18.10): settling records each step (`settled.json`: `exported`, then `removing`
  with what the import found) before the next, so a run taken over after its settler was killed is never exported
  from a half-removed clone (major A); a zombie settler counts as dead and the stop reason names the growth in memory
  (minor D); space others free never hides that growth in the poll of each second (minor C); the disk tests read a
  disk only the run uses and the in-flight test hides new bytes (major B, minor C). Check:
  `RunGuardTests.test_run_guard_a_tick_killed_while_removing_the_clone_never_exports_what_is_left`,
  `…_a_settler_killed_after_breaking_the_clones_git_still_ends_with_its_import`,
  `…_a_stop_killed_while_removing_the_clone_ends_stopped_with_its_import` (each fails against 7a39d33: a second ref
  that deletes the tracked file, or `imported: false`), `…_a_settler_killed_after_the_export_imports_what_was_exported`,
  `…_a_run_started_again_settles_its_new_clone_not_the_record_of_the_old_one`,
  `…_an_export_its_settler_left_half_made_does_not_fail_the_next_one`,
  `…_a_run_whose_settler_is_a_zombie_is_settled_by_a_later_tick`,
  `DiskWatchdogPollTests.test_space_others_free_does_not_hide_the_growth_of_the_runs_files_in_memory` (fails against
  7a39d33), `DiskWatchdogPollTests.test_the_reason_names_the_growth_in_memory_that_counted_toward_the_stop`,
  `DiskWatchdogNetLossTests`, `RunDiskBoundTests.test_disk_a_file_living_only_in_a_message_in_flight_counts_toward_the_cap`
  (fails with the net loss rule switched off), `RunDiskBoundTests.test_disk_a_burst_is_seen_within_seconds_not_at_the_next_walk`
  (fails with the poll of each second switched off) and
  `RunDiskBoundTests.test_disk_in_the_runs_own_cgroup_files_in_memory_count_toward_the_cap`. Evidence: the reviewer's
  `killmid.py` (tick and `run stop`, SIGKILL during the removal), before a second ref deleting the project's files or
  `imported: false`, after the first ref as the run's result and no second one. The whole suite runs in the cloud.
- [x] 19.24 The twelfth review (D18.10): an attempt the queue starts again never settles as the earlier one (the queue
  and the runner forget its record, mark and export before the attempt starts, and the record carries its attempt:
  minor 1, a regression of 19.23); a signal after the export leaves the export to the next settler (minor 2); the
  export's pack, the imported pack files with their directory and the new ref reach the disk before the mark that
  certifies them (minor 3); the quarantines a dead settler of the run left are removed by its next import, and D18.10
  counts one more ref for each settler killed after the ref (minor 4); a `Z` process counts as dead only with a single
  thread left (minor 5). Check: `RunGuardTests.test_run_guard_an_attempt_that_dies_before_its_clone_never_settles_as_the_earlier_one`,
  `…_a_record_of_an_earlier_attempt_is_never_settled_as_this_one`,
  `…_the_runner_forgets_the_earlier_attempt_before_it_makes_its_clone`,
  `…_a_sigterm_after_the_export_leaves_the_export_to_the_next_settler`,
  `…_what_each_settling_mark_certifies_is_on_the_disk_before_it`,
  `…_the_quarantines_a_dead_settler_of_the_run_left_are_swept_by_its_next_import` and
  `…_a_settler_whose_main_thread_ended_while_another_runs_still_lives` (each fails against the code before its fix),
  with `…_an_error_after_the_export_still_ends_the_settling` as the guard that passes on both. Evidence: the
  reviewer's `stale.sh` (before `imported: True` with the earlier attempt's ref, after `imported: False`, no clone
  recorded), `sigterm.sh` (before `imported: False` and no ref, after the commit in `/1`) and `point.sh
  after_update_ref 2` (before two quarantine directories left, after none; `/1`, `/2`, `/3` both times). The whole
  suite runs in the cloud.

## 13. On the context, on a real reserve provider

- [ ] 13.1 **[prod-verify]** One run on the real endpoint, launched as 12.1 launches it, with a brief that asks for a
  read of the worktree and a commit. Check: the run ends with its `RESULT:` line, its commits follow the preamble,
  and `doctor` says every mandatory location denied; what the provider received cannot be read from here, so this
  task proves that the isolated launch works, not what was sent (that is task 12.5).

## 11. On a real reserve provider (nobody has tried these yet)

- [ ] 11.1 **[prod-verify]** A long session: one run of more than 40 tool calls on a remote endpoint. Check: the run
  ends with its `RESULT:` line, `output.log` is complete, and the time per call is written in `design.md`.
- [ ] 11.2 **[prod-verify]** Subagents inside a reserve run: a brief that asks for two read-only subagents. Check:
  whether the CLI starts them against the same base URL or refuses them; the result decides whether the preamble of
  the runner says «no subagents» as a fact or the launcher denies the tool.
- [ ] 11.3 **[prod-verify]** Compaction: a run long enough to compact once. Check: the compaction request goes to the
  configured endpoint (the sandbox allow-list admits no other host), the run continues, and the tier variables used
  by the compaction are written in `design.md`.
- [ ] 11.4 **[prod-verify]** Unattended execution: a run queued by a supervisor, started by the timer with no session
  open, through a logout and login of the desktop session. Check: the run finishes, its result is recorded, and the
  watcher delivers its `FALLBACK_RUN` to the supervisor when the session is back.
- [ ] 11.5 **[prod-verify]** Quota exhausted on the real endpoint (needs 0.3): a run refused, then the quota back.
  Check: the run returns to `pending`, one probe is released after the interval, the notices are sent once each, and
  no plan-model subagent or session was started in between (the gate's log of task 6.1).
- [ ] 11.6 **[prod-verify]** A supervisor through a whole episode with at least three runs: hand-off, three
  `FALLBACK_RUN` wakes, integration, exit. Check: the supervisor's registry shows one short turn per signal, no
  transcript read, and its report carries the paid-extra line when the signal says `paid=on`.
