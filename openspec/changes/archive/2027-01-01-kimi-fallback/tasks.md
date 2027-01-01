# Tasks — kimi-fallback

One Sonnet implementer, in order; each task has its own check and the next starts only when it passes. Tests first in
each task. All test data is synthetic, in a temporary `HOME` (`FALLBACK_MODE_HOME`, `ACCOUNT_SWITCH_STATE`,
`ACCOUNT_SWITCH_CLI_CREDENTIALS`, `FALLBACK_MODE_ACCOUNT_SWITCH` pointing at a stub module with `usage`, `usage_limit`,
`cli_org`, `load`, `STATE` and `transcript_limit`, as the supervisor self-test already does); the repository is public,
so no real reading, token, path or project name goes into a fixture. Piece tests:
`python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_mode -k <pattern>` (a run of 0 tests is not a pass).
Never run a real `tick`, `install` or `force` on the machine before group 11.

## 0. Probes (settle the hypotheses before code depends on them)

- [x] 0.1 E12: in a scratch folder, run the current launcher with `-p "reply OK"` and `--settings` adding a
      `PreToolUse` hook that writes its environment to a scratch file, with a prompt that makes one `Bash` call. Record
      in `evidence/probes.md` (no values, only names): whether the user's hooks ran and whether `ANTHROPIC_BASE_URL`
      and an extra exported marker reached the hook. Check: the file states both answers with the command used.
- [x] 0.2 E13: header-logging stub on `127.0.0.1` with port 0, temporary HOME with a fake credentials file (synthetic
      token), real CLI with the launcher's variables pointed at the stub. Record which authorisation headers arrived.
      Check: `evidence/probes.md` says whether the synthetic token appeared. If it did, stop and report: D10 changes.
- [x] 0.3 E14: in the app's local transcripts, find the first user entry of one run of each app task and record its
      origin kind and whether its text starts with the task's first words (names only, no content). Check: recorded.
- [x] 0.4 E15: `curl` the provider's `/api/version` and `/api/show` for the configured cloud model; record whether
      `/api/show` answers without a model call. Record the provider's documented answer for lack of credit, or
      UNKNOWN. Check: recorded; the config key `provider.credit_refusal_pattern` gets a provisional value or stays empty.

- [x] 0.6 D13: discover the CLI's Linux Bash sandbox settings from its own help, bundled schema or documentation, then
      use a temporary HOME, synthetic loopback provider and throwaway directories to prove denied reads, denied writes
      outside the working and temporary directories, and denied network to an unlisted host while the CLI still reaches
      its provider. Record the commands and observations in `evidence/probes.md`, without machine or account values.
      Done. The real CLI's sandbox passed the working control and all three denial probes; the provider received every
      tool result. `sandbox.enabled`, `failIfUnavailable` and `allowUnsandboxedCommands: false` are required.

## 1. Config and decision

- [x] 1.1 `global/config/fallback-mode.json` with every key of design D2–D11 (`enabled` false, `model` empty,
      `threshold_pct` 85, `exit_margin_pct` 10, `min_dwell_s` 600, `tick_interval_s` 120, `state_max_age_s` 600,
      `windows`, `provider`, `env_keep`, `deny_tools`, `secret_patterns`, `protected_branches`, `deploy_patterns`,
      `held_prompt_prefixes`, `handoff_max_calls` 25, `deploy_lock_paths`, `runs`, `excluded_projects`, `bin_dir`, `bin_links`, `desktop`),
      loaded with `toolkit_config.load_checked`. Check: `-k config` (defaults, a wrong type keeps the default, corrupt
      file gives defaults) passes; `python3 scripts/privacy-check.py` on the file passes.
      Done. Added keys: `refusal_lookback_s`, `provider.start_wait_s`; `model` lives at `provider.model` (spec
      wording); `credit_refusal_pattern` is `{statuses, body_regex}`. Stub: a minimal `provider-fallback` module
      manifest and its name in `examples/override-full/override.yaml`, so the validator's orphan checks pass; 8.1
      and 8.4 complete them.
- [x] 1.2 Pure `decide(reading, refusal, state, cfg, now)` in `global/scripts/lib/fallback_mode/decide.py` with every
      scenario of «Mode is decided…», «Extra usage…» and «Hysteresis…». Check: `-k decide` passes.

## 2. Reading and state

- [x] 2.1 Usage reader: loads `account-switch` as a module, organisation guard, `--fresh` (ignores cache age), refusal
      through `transcript_limit`; absent `account-switch` gives "unknown, accounts module missing". Check: `-k reader`
      passes, including org mismatch and absent script.
      Done. The CLI's organisation is cached an hour per token hash (so a tick usually makes no network call), and
      refusals are looked for only `refusal_lookback_s` back (transcripts are scanned every tick).
- [x] 2.2 State file (atomic write, stale and corrupt read as `anthropic`), `flips.log`, notices through `routines
      notify` or `notify-send` (both stubbed by `PATH`). Check: `-k state` and `-k notice` pass.
- [x] 2.3 Provider probe and one service start attempt (stub server on port 0 and a stub `systemctl`). Check:
      `-k provider` passes.

- [x] 2.4 Add one freshness-filtered read for every state writer and run-metadata writer; stale, missing and corrupt
      state is absent, never refreshed into a live episode. Check: `-k cli_tick_does_not_revive`,
      `-k run_add_does_not_copy` and `-k stale` pass after failing on the old tick and metadata paths.
      Done. Grep shows `read_raw()` only inside the state module; all eight stale-state tests pass.
- [x] 2.5 Preserve episode continuity when `tick` re-evaluates stale state from a trusted reading, discard it on an
      unknown reading, judge one snapshot in `fresh_raw()` and hold a common lock around every state read-modify-write.
      Check: `-k credit_refusal_does_not_revive_stale_episode_between_reads` fails before and passes after; the whole
      `test_fallback_mode.py` file passes, including both tick regressions and every stale-writer case.

## 3. CLI

- [x] 3.1 `global/scripts/fallback-mode`: `tick [--fresh]`, `status [--json]`, `doctor`, `force on|off`, `--help`,
      disabled behaviour. Check: `-k cli` passes; `python3 global/scripts/fallback-mode --help` lists every subcommand.
      Done. Stub: `runs_queued()` returns false until 6.1, so `tick` probes the provider only in fallback or forced
      mode. `force on` is refused (exit 3) while the module is disabled; `run …` subcommands arrive with section 6.
- [x] 3.2 `install [--print]` and `uninstall` (units, links, backups, refusal of `claude`), all under a temporary HOME
      with a stub `systemctl`. Check: `-k install` passes.
      Done. A link name other than `claude-desktop-provider` points to the `claude-fallback` launcher; `install`
      refuses (exit 3) when that launcher is not installed yet; `uninstall` also restores the renamed old file.
- [x] 3.3 `global/contracts/fallback-mode.yaml`: help, status without state, status `--json`, `install --print`
      writes nothing, corrupt config. Check: `python3 -m unittest scripts.toolkit.tests.test_installer` passes.
      Done. The full-example install test runs these probes (the manifest stub from 1.1 installs the script); two
      extra probes: a forced fallback over 30 minutes exits 2, and the shipped `tick` says disabled.

## 4. Launchers

- [x] 4.1 `global/scripts/claude-fallback` from today's launcher: config values, environment allow-list, marker,
      `--disallowedTools`, exit 3 without a model, `--if-fallback`; `FALLBACK_CLAUDE_BIN` selects a fake CLI. Check:
      `-k launcher` passes.
      Done. Seven launcher tests pass; the child environment is rebuilt before the health check, and caller deny rules
      are merged with the configured ones.
- [x] 4.2 The header test of «The claude.ai login never reaches the provider», skipped without the real CLI. Check:
      `-k launcher_auth` passes on this machine and is reported as skipped in CI.
      Done. The real-CLI loopback test passes here and skips with an explicit reason when that executable is absent.
      It covers the OAuth variable path; the synthetic file is not a valid login, so the credentials-file path remains
      unproved, as probe 0.2 states.
- [x] 4.3 `global/scripts/claude-desktop-provider` with paths from config `desktop`; `status` test against a temporary
      app config; the scan test that no other piece runs it. Check: `-k desktop_provider` passes.
      Done. Four selected tests pass, including the static no-automatic-execution scan. Design limit: the original
      on-disk mode schema is not recorded; the faithful reading copies the selected config into the configured profile
      folder and passes that folder to the reopened app.

- [x] 4.4 D13: add generic `sandbox` config keys for denied stores, other checkouts and network; build CLI settings that
      require the Linux Bash sandbox, allow writes only in the working and private temporary directories, and strip
      caller settings that could weaken it. Check: `-k launcher_sandbox` and `-k launcher_caller_settings` pass.
      Done. The settings test checks both write roots, all read denies, provider-only networking and mandatory flags;
      the caller override test proves there is exactly one authoritative settings argument.
- [x] 4.5 D13: probe bubblewrap and socat before provider work, refuse exit 3 without starting the CLI when either is
      absent or fails, record a generic reason shown by status, and cover a real-CLI denied read with explicit skips
      when executables are absent. Check: `-k launcher_missing_bubblewrap`, `-k launcher_failed_sandbox`,
      `-k launcher_real_sandbox` and `-k launcher` pass.
      Done. All 15 launcher-focused tests pass, including the real CLI's hidden-file result and the provider header
      test. The temporary directory is private to the child and removed after it exits.

- [x] 4.6 Launcher allow-list: sensitive `*_TOKEN`, `*_KEY`, `*_SECRET` and `*_PASSWORD` suffixes beat every wildcard;
      only variables set by the launcher itself survive that exclusion. Check: `-k launcher_wildcards` fails before and
      passes after; `-k launcher` passes.
      Done. The reviewer's `XDG_SESSION_TOKEN` and `FALLBACK_MODE_API_KEY` cases plus secret/password variants pass;
      all 16 launcher tests pass.

- [x] 4.7 D15: probe `--settings` inheritance and Read/Edit/Write permission rules with a throwaway HOME and synthetic
      paths, then emit exact and recursive double-slash denies for configured and inherited paths, require the
      outside-write block and grant only the private temporary directory as this launch's additional directory.
      Done. Probe 0.7 records that empty arrays do not clear inheritance and that Edit denies also cover Write.
- [x] 4.8 D15 tests: generated settings cover a configured path, and a launcher run with an inherited user-settings
      directory is contained. Check: both new tests fail before the launcher change and pass after; the complete
      `test_fallback_mode.py` file passes.
      Done. `test_launcher_file_tool_denies_cover_configured_paths_and_write_boundary` and
      `test_launcher_run_with_inherited_directory_is_contained` showed the missing `permissions` key before the fix
      and pass with the generated denies and write boundary.

## 5. Gate

- [x] 5.1 `global/hooks/fallback-gate`, `UserPromptSubmit` branch: hold, journal, markers once per episode,
      account-switch marker, typed prompt context and budget reset. Check: `-k gate_prompt` passes.
      Done. Seven prompt tests pass; held entries use the watcher's `held-<episode>.jsonl`, and per-session records
      are locked, private and reset by episode or a typed prompt.
- [x] 5.2 `PreToolUse` branch for desktop sessions: denies of subagent and session tools, first-call notice, budget
      and its allowed tools, session-scoped force. Check: `-k gate_desktop` passes.
      Done. Six desktop tests pass; the first-call notice does not consume the budget, typed prompts reset it, and
      only the specified hand-off tools and commands pass after the cap.
- [x] 5.3 `PreToolUse` branch for Kimi processes: secrets, test-account store, protected branches, deploy patterns,
      all ask-queue use and direct queue-storage access, pauses and priorities; fail-open on errors. Check:
      `-k gate_kimi` and `-k gate_failopen` pass.
      Done. Five safety tests and four fail-open tests pass. Only the marker selects this branch; the sole subprocess
      is the protected-current-branch read, and each deny names its rule and the way out.
- [x] 5.4 Exemptions of «An operation half done is never cut»: merge, rebase or cherry-pick in progress in the session's
      working tree; a `deploy_lock_paths` lock held (per a `/proc/locks` file the test can override) by a descendant of
      the session's CLI process. Check: `-k gate_exempt` passes.
      Done. Three tests pass for linked-worktree rebase, merge/cherry-pick and a real descendant holding a synthetic
      lock record; the notice or cap starts on the first call after the operation ends.
- [x] 5.5 `global/settings/hooks.fallback.json` (`UserPromptSubmit`; `PreToolUse` with matcher `.*`), each command a
      shell fast path (design D12): `{ [ -e "$HOME/.claude/state/fallback-mode/active" ] || [ "${CLAUDE_FALLBACK_RUN:-}"
      = 1 ]; } && exec python3 "$HOME/.claude/hooks/fallback-gate"; exit 0`, with stdin passed through. Measure the real
      subprocess (`sh -c '<command>' < payload`), 200 calls each: without the flag, and with it. Check: the installer
      tests pass; the median without the flag is under 10 ms and with it under 200 ms (both reported in
      `evidence/probes.md`).
      Done. All 29 installer tests pass; 200-call medians are 1.19 ms without the active flag and 64.02 ms with it,
      recorded in `evidence/probes.md`.

- [x] 5.6 D13: make fallback-process command checks tokenized and deny-when-uncertain; deny Git checkout switches,
      redirection and configuration, require an explicit push refspec, and inspect interpreter one-liners for queue
      paths. Check: the reviewer scenarios in `-k gate_kimi_quoting`, `-k gate_kimi_git_cannot`,
      `-k gate_kimi_push_requires` and `-k gate_kimi_interpreter` fail before and pass after; `-k gate_kimi` passes.
      Done. The exact quoted, switched-checkout, environment-redirection, configured-push and inline-source probes are
      regression tests; all 26 gate safety, desktop, fail-open and exemption selections pass.
- [x] 5.7 D13: after the hand-off cap allow only exact `fallback-mode` and `supervisor-lock` invocations resolved to
      their installed paths, with no shell operators, substitutions or interpreter wrappers. Check:
      `-k gate_desktop_after_cap` fails before and passes after; `-k gate` passes.
      Done. All 35 gate tests pass; the 200-call hook timing remains below both limits.
- [x] 5.8 D14: allow-list every fallback Bash segment, with configurable first words and Git subcommands, plain
      unquoted command names, no prefixes or `cd`, safe redirection roots and restricted interpreter forms. Check:
      `-k gate_kimi_allowlist` passes and the ordinary `git status`, `python3 -m unittest` and `openspec validate`
      commands remain allowed; a non-fallback process is unaffected.
      Done. Both lists are in the shipped config and code defaults, and all six new allow-list tests pass.
- [x] 5.9 D14: regress the third review's `command cd`, `builtin cd`, ANSI-C quoting and attached interpreter-flag
      bypasses. Check: `-k gate_kimi_shell_wrappers`, `-k gate_kimi_ansi_c` and `-k gate_kimi_attached` fail before
      and pass after; `-k gate_kimi` passes.
      Done. All three reviewer tests failed with no hook output before the fix and pass after; all 18 safety tests pass.

## 6. Runs

- [x] 6.1 `run add|list|cancel` with every refusal of «A run is queued…». Check: `-k run_add` passes.
      Done. Private per-run folders, brief copies, linked-worktree validation and queue metadata; 7 focused tests pass.
- [x] 6.2 Runner: ordering, limits, transient unit through a stub `systemd-run`, preamble, timeout, check through a
      stub `heavy-job`, `result.json`, credit refusal. Check: `-k run_exec` passes.
      Done. Added detached unit dispatch and the private runner; 12 focused tests pass, including the credit latch.
- [x] 6.3 `run wait|logs|result|stop` and the end-of-episode behaviour. Check: `-k run_wait` and `-k run_episode`
      pass.
      Done. Added wait codes, read-only logs/results and unique-unit stop; both focused checks and all 142 file tests pass.

- [x] 6.4 `mark_credit_refused()` and all other state writers discard stale state first and synchronize the active flag;
      a late refusal records provider health on a base anthropic state. Check: `-k credit_refusal_does_not_revive` fails
      before and passes after; `-k run_exec` passes.
      Done. The reviewer's stale episode 9 becomes anthropic episode 0 with the refusal latched and no active flag;
      all 15 run-execution tests pass.

## 7. Integrations (each guarded by the presence of `scripts/fallback-mode`; behaviour unchanged without it)

- [x] 7.1 `routines`: launcher or `waiting_fallback`, `fallback` key in the registry, report line, run after the mode
      ends. Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_routines -k fallback` passes and the whole
      file still passes.
      Done. Presence-gated launcher/wait routing, post-episode release and reports; 6 focused and all 80 file tests pass.
- [x] 7.2 `session-nudge` (`HELD fallback`) and `cloud-tests` (`LOCAL fallback mode`). Check: `-k fallback` in
      `test_session_nudge` and `test_cloud_tests` passes, whole files still pass.
      Done. Presence-gated holds and LOCAL refusals ignore scoped force and fail open on stale/corrupt state; 3 focused
      tests per file, all 114 nudge tests and all 46 cloud-tests tests pass.
- [x] 7.3 `supervisor-lock` watcher: `providers.fallback_of()`, `FALLBACK`, hold, `FALLBACK_END` with runs and held
      sessions; add both to `GUARD_EVENTS`. Check: `test_supervisor_lock -k fallback_watch` passes and the whole file
      passes.
      Done. Fresh presence-gated state, persistent once-per-episode signaling, indefinite hold and end summaries with
      project runs and held sessions; 3 focused and all 108 file tests pass. The design leaves the journal filename
      unspecified; the watcher reads `held-<episode>.jsonl` from the fallback state directory.
- [x] 7.4 Every other `pause_of` call site of design D5's second table (`hook.py` Stop and SessionStart,
      `guard_report.py`, `watchdog.py`, `revival.py`, `closing.py`, `backlog.py`) also honours `fallback_of()`, with the
      scenarios of «Turns can end in fallback mode». Check: `test_supervisor_lock -k fallback_pause_sites` passes and
      `grep -n pause_of global/scripts/lib/supervisor/*.py` shows a `fallback_of` next to each site except `watch.py`.
      Done. Stop/start, reports, watchdog/nudges, revival with an explicit note, closer and backlog all hold; the related
      `unattended.py` revive site is guarded too. 4 focused tests and all 112 file tests pass; grep coverage is complete.
- [x] 7.5 `handoff-guard` lets every Stop pass in fallback mode. Check: `test_handoff_guard -k fallback` passes and the
      whole file passes.
      Done. Presence-gated Stop pass-through happens before transcript or state work; other events and scoped-force
      behavior stay unchanged. 2 focused and all 47 file tests pass.
- [x] 7.6 `account-switch on-switch` calls `fallback-mode tick --fresh` (stub). Check: `test_account_switch -k
      fallback` passes and the whole file passes.
      Done. Presence-gated fresh tick runs before resume arming; an absent script leaves arming unchanged. 2 focused
      tests with a temporary recording stub and all 153 file tests pass.

- [x] 7.7 Watcher episodes: stale, missing or corrupt state is unknown rather than an episode end; fresh fallback for
      the same episode does not emit another start. Check: `-k fallback_watch_stale` fails before and passes after;
      `-k fallback_watch` passes.
      Done. The synthetic sequence start 4 → stale → fresh 4 → fresh anthropic emits only one start and one real end;
      all four watcher tests pass.

- [x] 7.8 A due `fallback: kimi` routine bypasses primary-provider usage, connectivity and login prechecks even outside
      machine-wide fallback; ordinary plan routines in the same tick remain due when those checks fail. Check:
      `-k fallback_kimi_tick` in `test_routines` fails before and passes after; `-k fallback` passes.
      Done. Synthetic usage-pause, network-down and logged-out ticks each start one forced unit; the mixed tick starts
      only that unit. All eight routine fallback selections pass (with pre-existing lock ResourceWarning messages).

## 8. Module and texts

- [x] 8.1 `global/modules/provider-fallback.yaml` (files, hooks, config, optional binaries, notes: opt-in, `install`
      writes the timer and links, nothing switches the app, content goes to the provider's servers); declare the
      touched pieces' optional use in their manifests' notes. Check: installer tests pass.
- [x] 8.2 `global/rules/proveedor-de-reserva.md` (short, Spanish like the other global rules): what a session does in
      fallback mode, what stays on the plan, no subagents, no new sessions, runs instead, what a run may not do, the app
      is never switched by an agent; pointer line in `global/CLAUDE.md`. Check: the file exists and is under 40 lines.
- [x] 8.3 `global/skills/supervisa-sesiones/reference/modo-reserva.md` (the hand-off turn of D8 and the
      `FALLBACK_END` review: read results, integrate what passed, re-wake held sessions) and one pointer line in
      `SKILL.md`; `subagent-orchestration` is referenced, not repeated. Check: the pointer resolves.
- [x] 8.4 `README.md` (module table row, opt-in list) and `examples/override-full/` (module on, synthetic values).
      Check: `examples/override-full/try.sh` runs green, or its failure is unrelated and reported.
- [x] 8.5 Repository gates. Check: `python3 -m unittest scripts/test_validate_toolkit.py && python3
      scripts/validate-toolkit.py` exits 0 (no catalog change: parity untouched); `python3 -m unittest discover -s
      scripts/toolkit/tests -t .` exits 0 (through `heavy-job run`: it is a full suite); `openspec validate kimi-fallback
      --strict` passes; `python3 scripts/privacy-check.py --staged --require-private` and `--message <file>` exit 0.

## 9. Machine side (the supervisor, after merge; outside the repository)

- [x] 9.1 Override config `fallback-mode.json`: `enabled` true, the developer's chosen model, `bin_links` with the
      current launcher names (`claude-ollama` kept as an alias), `held_prompt_prefixes` from 0.3, `deploy_patterns` and `deploy_lock_paths` from
      the machine's deploy gate, `excluded_projects` from the projects whose rules keep data local or mark production as
      real. Check: `fallback-mode status` reads them.
- [x] 9.2 `./install.sh install` with the module added to the override, then `fallback-mode install`: the old
      launchers in `bin_dir` are renamed with `.bak-<date>` and replaced by links. Check: `fallback-mode doctor` exits
      0 and `claude-ollama -p "reply OK"` answers through the link.
- [x] 9.3 Live check, bounded: `force on --for 5m --session <own id>`; `doctor`; `claude-fallback -p 'Answer only OK'
      --output-format json` answers OK and names the configured model; one `Agent` call from the supervisor's own
      session is denied with the run command; one `run add --now` with a trivial brief in a scratch worktree ends
      `done`; `force off`; `status` is `anthropic` and the next `Agent` call is not denied. Check: each step recorded
      PASS/FAIL with its output line in the machine's decision log; any FAIL is fixed before the module stays enabled.
      Steps up to `force off` passed on 2026-12-01; the exit check waits for the first real episode to end.
      Exit check passed on 2026-12-30, after the real episode that ended on 2026-12-29 (`usage recovered`):
      `status` is `anthropic`, the denial log has no entry since and `Agent` calls run.
- [x] 9.4 Notes: the decision (D5, D6) and the live check in the vault's project notes; the earlier decision about
      the app stays and is linked.

## 10. Refusal evidence fix

- [x] 10.1 D35 entry: `global/scripts/lib/fallback_mode/refusal.py` and `reader.refusal_state`/`read()` keep a refusal
      only with evidence (reset ahead, no answered desktop turn after it, newer than account-switch's last recorded
      switch, unanswered for `refusal_grace_s`) and report `refusal_answered`; new config key `refusal_grace_s` (300) in
      `config.py` (positive check) and `global/config/fallback-mode.json`. Check: `RefusalEvidenceReaderTests`.
- [x] 10.2 `decide()` leaves a refusal-entered episode with reason `refusal_cleared` when no refusal counts and no
      trusted reading is over the threshold, after `min_dwell_s` or at once on an answered turn; other branches are
      unchanged. Check: the `test_decide_refusal_episode_*` tests and `RefusalEvidenceTickTests`.
- [x] 10.3 `runs.cancel_ordinary_pending` and `cmd_tick`: a tick that ends in `anthropic` (no forced fallback) cancels
      pending non-immediate runs with `mode_not_fallback`; one exit-procedure line in
      `global/skills/supervisa-sesiones/reference/modo-reserva.md`. Check: `RunEpisodeTests`.
- [x] 10.4 Tests with synthetic transcripts in a temporary HOME for each rule, and the repository gates. Check:
      `python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_mode` exits 0; `python3 -m unittest
      scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py`, `openspec validate kimi-fallback
      --strict` and `python3 scripts/privacy-check.py --staged` exit 0.
- [x] 10.5 The launcher no longer emits `Write(...)` deny rules (the CLI ignores them and warns on every launch; the
      `Edit(...)` rule already covers writes). Check: no generated deny rule starts with `Write(`.

## 11. App usage history source

- [x] 11.1 D36: `global/scripts/lib/fallback_mode/app_history.py` and `reader.read()` take the newest sample of the
      app's organisation from `plan-usage-history.json` when the CLI is in another organisation (`fh` to `five_hour`,
      `sd` to `seven_day`, `xu` ignored); config keys `app_usage_history_path` and `app_usage_max_age_s` in
      `config.py`, `global/config/fallback-mode.json` and the validation. Check: `AppHistoryReaderTests`.
- [x] 11.2 `decide()` counts a window without a reset time as live and uses the reading's own `max_age_s`; the state
      carries `reading_source` and `reading_summary`. Check: the `test_decide_*` tests of D36 and
      `AppHistoryTickTests` (entry at 85, exit below the exit threshold after `min_dwell_s`).
- [x] 11.3 `status` names the source, the top window and the age; `doctor` reports the source as readable and fresh,
      or a warning when absent or stale. Check: `test_status_names_the_source_of_the_reading` and
      `test_doctor_reports_the_source_and_never_fails_on_its_absence`.
- [x] 11.4 Repository gates. Check: the whole test file, `python3 -m unittest scripts/test_validate_toolkit.py`,
      `python3 scripts/validate-toolkit.py`, `openspec validate kimi-fallback --strict` and
      `python3 scripts/privacy-check.py --staged` exit 0.

## 12. Live usage from get_usage (D37)

- [x] 12.1 Part A: `session_usage.capture()` parses the app's `get_usage` response shapes into a private atomic
      capture; `reader.read()` uses the newer fresh app source when the CLI is in another organisation, and `status`
      and `doctor` expose the source. Check: `SessionUsageCaptureTests`, `SessionUsageInspectTests`,
      `SessionUsageReaderTests` and `SessionUsageDoctorTests`.
- [x] 12.2 Part B: the executable `fallback-usage-capture` PostToolUse hook captures even with the module disabled,
      always exits 0 without output; register its exact matcher in `hooks.fallback.json`, install it from the module
      with mode 0755 and add its contract and usage-source note. Check: `SessionUsageHookTests` runs it as a
      subprocess with a valid payload and garbage stdin in a temporary HOME; config-default tests use deep copies of
      `C.DEFAULTS` instead of the machine override.
- [x] 12.3 `force on --session` rejects a desktop `local_` id with exit 2 and asks for the CLI session UUID from the
      hook input. Check: `test_cli_force_on_rejects_a_desktop_local_session_id` and its spec scenario.
- [x] 12.4 D37 requirement, design and tasks, the supervisor's mode-reserve reference, and the module documentation.
      Check: the requested focused test files, catalog validator, `openspec validate kimi-fallback --strict` and
      privacy check pass.
