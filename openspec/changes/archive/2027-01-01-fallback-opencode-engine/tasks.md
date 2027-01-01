# Tasks — fallback-opencode-engine

`T` is `scripts/toolkit/tests/pieces/test_fallback_mode.py`; `L` is `global/scripts/lib/fallback_mode/`. New tests have
`opencode` in their name and run alone with `python3 -m unittest -k opencode scripts.toolkit.tests.pieces.test_fallback_mode`;
the whole suite runs in the cloud. Tests use a stand-in binary and a local stand-in provider with a made-up key, never a
real provider. A group starts when the groups it names are done and each of its tasks has passed its check.

## 0. Feasibility probes (before any code; results go into the facts table of `design.md`)

Probes use a private home, a made-up key and a local stand-in server, except 0.2 and 0.9, which make a few real requests
with the launcher's credential file. None opens the user's opencode or codex configuration.

- [x] 0.1 Record the exact lines of `opencode run --pure --format json` for a reply, a tool call that works, one that
  fails, a 401 and a 402, with the exit status of each. Check: one scrubbed fixture per case under
  `scripts/toolkit/tests/fixtures/`, and facts F7 and F8 confirmed or corrected.
  Result: fixtures in `scripts/toolkit/tests/fixtures/opencode/` (reply, tool ok, tool fail, tool denied, 401, 402, two 429, one real task) with their exit statuses; F7 and F8 confirmed with more detail.
- [x] 0.2 Record what a real provider of this kind answers for a wrong key and, if it can be seen without spending, for
  no credit: status, error type and text. Check: the values, without account data, in `design.md`; what cannot be
  provoked is marked unverified.
  Result: a made-up key is a 401 with an `auth_error` body (F22). No credit could not be provoked without spending: unverified.
- [x] 0.3 A 429 without `retry-after`, with 5 s and with 3600 s: time to the end, events, exit status, and whether
  `--print-logs` gives a structured line for each refusal. Check: a table with the nine values, and D8 says whether a
  refusal can be seen before `stall_s`.
  Result: the table is in `design.md` (Probe results); a refusal is seen before `stall_s` only for a small `retry-after`; one structured line per refusal, without status (F9, D8). The 3600 s case ended by the probe's own limit at 61 s, not by the engine.
- [x] 0.4 The configured `shell`: called for every command, with which arguments and directory, also when the call names
  a `workdir`; and whether an inner bubblewrap with its own process namespace starts inside the outer sandbox. Check: a
  wrapper that logs its calls sees all of three commands, and the inner sandbox prints `ok`. If not, D4's fallback
  (shell denied) becomes the design.
  Result: the wrapper is called as `<shell> -c <command>` for every command, also with a `workdir` inside the clone; the inner sandbox prints `ok`. Found: `--clearenv` leaves the key in `/proc/1/environ`, so D4 now clears the environment first (F19).
- [x] 0.5 Requests through the relay with only `HTTP_PROXY` and `HTTPS_PROXY` set and no network, to an `https`
  stand-in. Check: the model's requests reach the stand-in through the relay (the relay's record shows the connection and
  the reply arrives), the provider's name is not resolved inside the sandbox, and the engine's own calls to other hosts
  are refused by the relay and download nothing.
  Result: met (F17, D6). The requests go through the relay, http and https, and nothing is resolved locally. opencode's own calls for its package registry and for a ripgrep download also reach the relay, which refuses them (403): nothing is downloaded.
- [x] 0.6 The stall of F16: twenty starts on a quiet machine and twenty under CPU load in the cloud runner, never on the
  developer's machine. Check: number of stalls and the longest time to the first event in both; more than one in twenty
  on a quiet machine stops the change until the cause is known.
  Result: NOT RUN, by order: `scripts/cloud/opencode-stall-probe.py` is written and must be run in the cloud runner (`scripts/cloud/README.md`). The cause was found meanwhile (F16): a background install that needs a route to the internet.
  Prepared (not run): the suite `opencode-stall-probe` of `.claude/cloud-tests.json` runs `scripts/cloud/opencode-stall-probe.sh`, which installs the pinned opencode 1.19.6 into a temporary prefix and runs the probe with a hard time limit; ask for it with `cloud-tests request --suite opencode-stall-probe`.
  Result (client 1.19.6, file watcher off): 80 of 80 starts measured, 0 stalls, with the network open and none; median
  2.3 s quiet and 6.5 s under load, 8.1 s at most.
- [x] 0.7 `fallback-gate` called by hand with the payload of a `Bash` call in a run's environment, outside the Claude
  CLI. Check: it denies `git commit`, allows a command of the allow-list, and how it says each is written down.
  Result: allow is empty output, deny is one JSON line, exit 0 always, a failed or unparsable call is a deny (F20).
- [x] 0.8 `grep` and `glob` with no network and no `rg` in the sandbox, and then with it. Check: which one works, and
  whether the launcher must bind a binary.
  Result: without `rg` both tools fail and opencode tries a download; with a bound `rg` both work (F18, D5).
- [x] 0.9 One real task of a few steps (read, edit, a test command) with an open model of a real provider in a scratch
  repository. Check: the edit is right, and the usage figures equal those of the provider's own page or are marked as
  not comparable.
  Result: `kimi-k3.1-pro`, seven steps, 36 s, edit right, tests green, message written; usage figures marked not comparable (Probe results).

## 1. Configuration and chain (OE1, OE2, OE15) — after 0

- [x] 1.1 `L/config.py`: `engine`, `wire`, `limit`, `start_s`, `stall_s`, `binary`, `ripgrep` of an entry; an unknown engine or wire kept with
  its reason, never turned into the default. Check: tests of each value; the shipped-defaults test stays green.
  Result: `engine`, `wire`, `limit`, `start_s`, `stall_s`, `binary` and `ripgrep` are in `DEFAULTS['provider']` and the shipped file; an engine or wire that is not known (any type) is kept as text and `C.engine_problem` gives the reason. Tests: `OpencodeConfigTests`.
- [x] 1.2 `L/chain.py`: status `no_engine`, handled as `not_configured` in `states`, `waiting`, `credential_blocked`,
  `pick`, `describe`, `summary_ok` and `dispatch_pick`. Check: both scenarios of OE2 and the second one of OE1.
  Result: status `no_engine` (`C.engine_problem`: unknown engine or wire, `opencode` in the single `provider`, no binary), handled like `not_configured` everywhere the chain lists statuses. Tests: `OpencodeChainTests`.
- [x] 1.3 `launchable` and `claude-fallback --provider`: opencode entries passed over or refused with exit 3. Check: both
  scenarios of OE15.
  Result: `launchable` skips any provider whose engine is not `claude`; `claude-fallback` exits 3 for a named one (and for the single `provider` setting). Tests: the `test_opencode_launcher_*` ones of `ProviderChainLauncherTests`.

## 2. Event adapter and private configuration (OE4, OE5, OE9, OE10, OE16) — after 0.1

- [x] 2.1 New `L/opencode.py`, the adapter: a pure function from lines to the result object of D2. Check: tests over the
  fixtures of 0.1, a line that is not JSON, an unknown type, a cut stream and the two scenarios of OE16.
  Result: `OC.adapt(lines, exit_status, stalled, limit_s)` over the fixtures of 0.1, a line that is not JSON, an unknown type, a cut stream and both scenarios of OE16. Tests: `OpencodeAdapterTests`.
- [x] 2.2 The adapter as a stream with bounded memory. Check: the 4 MiB scenario of OE10, with the memory it keeps
  bounded by the last message and not by the stream.
  Result: `OC.Adapter.feed(line)` / `finish(...)` keep counters, the last error and the last message's text only; a 5.4 MiB stream stays under 1 MiB of traced memory and ends with `RESULT: done`. Test: `test_opencode_adapter_a_long_stream_is_read_as_it_arrives_and_its_memory_does_not_grow`.
- [x] 2.3 The private configuration as a pure function of the provider entry, the tier, the instructions file and the
  shell. Check: the exact object in a test; no value of the credential in it; permissions as in D5.
  Result: `OC.private_config(provider, tier, base_url, instructions, shell, ripgrep, key_env)`; the exact object is in `OpencodePrivateConfigTests`, with only `{env:FALLBACK_OPENCODE_API_KEY}` for the credential. Every key and permission name is in the published configuration schema (read on 2026-12-21, which may be newer than 1.19.6); what the 1.19.6 binary does with each is for task 5.2's stand-in and 9.2.

## 3. Shell wrapper and sandbox (OE6, OE8) — after 0.4 and 0.7

- [x] 3.1 `L/sandbox.py`: a read-only list bound after the writable paths in `outer_command`, empty by default. Check:
  the command without it is identical to today's; with it a write to `.git` fails in a real sandbox.
  Result: `B.outer_command(..., protected=())`, bound read-only after the writable paths. Tests: `OpencodeSandboxTests` (the exact command without it, and a real sandbox where only `.git` and the home refuse a write).
- [x] 3.2 `global/scripts/fallback-opencode-shell`, the gate's decision: denied, failed, timed out or unreadable means
  refused, with the reason for the model. Check: one test per case.
  Result: `fallback-opencode-shell --settings <file> -c <command>`; the settings file is the launcher's, so nothing of the wrapper comes from an environment. Exit 126 with the reason on stderr for a denial, a failed, slow, missing or unreadable gate and a call of another form. Tests: `OpencodeShellTests`, one per case, and one with the real gate.
- [x] 3.3 The wrapper's inner sandbox. Check: the credential scenario of OE8, no network, `.git` read-only, a write in the
  clone works, the exit status of the command is kept.
  Result: the wrapper replaces itself with the command of `G.check_command` (new `directory` argument) in an environment built from the few names a check keeps. Tests: `test_opencode_shell_the_credential_is_in_no_environment_a_command_can_read` and `..._the_inner_sandbox_has_no_network_a_read_only_git_and_a_writable_clone`, both on the real bubblewrap.

## 4. Import checks (OE5, OE13) — after 0

- [x] 4.1 `L/isolation.py`: the engine's configuration paths refused for runs of this engine only. Check: the scenario of
  OE13, and a Claude run that adds the same path is imported as today.
  Result: `I.loads_as_config(path, engine)` (engine from the run's record, written by `I.prepare` for a non-Claude engine only); `.opencode/`, `opencode.json`, `opencode.jsonc` refused for opencode runs, imported for Claude runs. Tests: `OpencodeImportTests` (the path cases, the Claude control and the loader table).
- [x] 4.2 The tree and the message searched for the credential's value before the import. Check: the second scenario of
  OE5, also with the value in a file name and in a binary file.
  Result: `I.credential_in_work(...)` reads the value afresh from the run's provider (`I.credential_of`; the record holds only the provider's name) and searches the commit message, the changed path names and every new blob before the import; an unreadable credential file also stops the import. Tests: `OpencodeImportTests` (text, binary, a long line, file and directory names, commit message). Search is for the literal value only: an encoded copy (base64, split) is not found.

## 5. Launcher (OE3 to OE9, OE12, OE17) — after 1, 2 and 3

- [x] 5.1 `global/scripts/fallback-opencode`: refusals before the start (not a run's clone, no engine, no credential, no
  sandbox), reusing the checks of `claude-fallback` from the library instead of copying them. Check: exit 3 for each and
  a stand-in binary that was never started.
  Result: exit 3 with the reason and nothing started for a wrong argument, a provider that is missing or of another engine, a directory that is no run's clone, a run prepared for another provider, and a missing binary, credential, gate or sandbox. The checks of `claude-fallback` moved to `L/launch.py`, which both launchers import. Tests: `OpencodeLauncherRefusalTests`, and the existing launcher classes unchanged.
- [x] 5.2 The launch: temporary directory, private configuration, project instructions, environment, relay, sandbox, and
  a ripgrep binary bound read-only (D5). Check: scenarios of OE3, OE4 and OE7, the first one of OE5 and the ripgrep one of OE9.
  Result: tests `OpencodeLauncherTests` (stand-in client, real sandboxes) and `OpencodeRealClientTests` (the real 1.19.6 against a local endpoint; skipped where it is not installed). Two findings with the real client. (a) `--pure` and `OPENCODE_DISABLE_PROJECT_CONFIG` do not cover a second configuration loader, which ran a planted `.opencode/plugin/x.js` with the credential in its environment: `.opencode`, `opencode.json` and `opencode.jsonc` of the clone are now covered by empty read-only stand-ins (`outer_command(..., masked=())`) and the clone is left as it was. (b) The client hung at every start when the user had no inotify instance left (`inotify_init1` gives `EMFILE` and its bundled watcher waits for a thread that has ended): `OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER` is set. This is another cause than F16's.
- [x] 5.3 The proof of the wrapper before the model starts. Check: the third scenario of OE8.
  Result: `fallback-opencode-shell --settings <file> --prove` in the run's own sandbox; a failed proof is exit 3, recorded for `status`. Tests: a gate that allows everything, and an inner sandbox with the network or a writable `.git`, each stop the run before the client starts.
- [x] 5.4 The start and stall limits and the stop of the whole group. Check: the silent-start and silent-engine scenarios of OE12.
  Result: each limit is at most the run's own; a client that ignores TERM is killed with all it started. Tests: a silent start, a silent engine, the cap, and a TERM to the launcher.
- [x] 5.5 What a request holds. Check: the scenario of OE17 against the recording stand-in.
  Result: with the real client the only markers in the requests are the brief's and the reviewed `CLAUDE.md`'s; nothing of the user's home, of the clone's uncommitted instructions, skills, plugins or configuration is sent or run. Test: `test_opencode_client_a_request_holds_the_reviewed_instructions_and_nothing_planted_is_loaded`.

## 6. Runner (OE3, OE10, OE11, OE12, OE13, OE16) — after 4 and 5

- [x] 6.1 `L/runner.py`: the launcher chosen by the engine of the selected provider, again after each pass-on. Check: a
  mixed chain in both orders; the call for a Claude entry is byte for byte today's.
  Result: `runner.launcher_command(provider, name, tier, explicit)` picks the launcher by the engine of the provider chosen for each attempt, again after every pass-on; a Claude entry's command is the one it always was (tier before provider). Tests: `OpencodeRunnerTests` (both orders of a mixed chain, the small tier, the Claude call).
- [x] 6.2 Refusal, rejection and unknown failure through the existing branches. Check: the scenarios of OE11 and the first
  of OE12.
  Result: No new branch was needed: the launcher's result object goes through the existing ones. Tests: out of credit, rejected credential, text about credit, a 500 (`model_failed`, streak plus one) and an exit 3 refusal, all in `OpencodeRunnerTests`.
- [x] 6.3 `usage` in `run.json` and `result.json`, and in `run result`. Check: the scenarios of OE16; a Claude run's files
  have no new key.
  Result: `usage` is written to `run.json` and `result.json` only when the last attempt was served by an opencode entry (the Claude CLI's own `usage` object is never copied), as the launcher's object or null; `run result` prints one line. Tests: `test_opencode_runner_the_usage_of_the_attempt_is_recorded_and_a_claude_run_has_none`. The sums of the two scenarios of OE16 are the adapter's (`OpencodeAdapterTests`).
- [x] 6.4 A whole run with the stand-in binary: edit, message, commit in quarantine, check, sanitised output. Check: the
  first and third scenarios of OE13.
  Result: Test `OpencodeRunTests`: the real runner and launcher with the stand-in client in the real sandboxes; one commit with the owner's identity in `refs/fallback/<id>/1`, no branch moved, check run, escape sequences in the final text absent from `run result`, `run logs` and `run commits`. A message file with a control character is refused by the import, as for any engine. Before the export `I.drop_leftovers` removes an empty, untracked `.opencode`, `opencode.json` or `opencode.jsonc` that a killed launcher left as a stand-in (tests in `OpencodeImportTests`).

## 7. `status` and `doctor` (OE14) — after 1

- [x] 7.1 The binary and its version: found, read by `tick` and `doctor` with a private home and a time limit, kept in the
  state. Check: `status` starts no process; a changed file is read again.
  Result: `provider.read_version(path)` runs `<binary> --version` in a private empty home, a clean environment, no input and a 10 s limit (its own process group is ended on a timeout); `provider.engine_versions` keeps `{path, size, mtime_ns, version, problem}` per opencode provider in the state (`engine_versions`) and starts nothing for a file it already read. `tick` calls it; `status` only reads what was kept and shows none for a file that changed since. Tests: `OpencodeStatusTests`. The real 1.19.6 prints `1.19.6` inside a sandbox with a private home (observed by hand, not by a test).
- [x] 7.2 `L/cli.py`: rows, summary, `--json`, `doctor` lines, and credential checks that do not assume the Claude CLI's
  variable names. Check: the scenarios of OE14.
  Result: `status` rows (and `--json`) of an opencode provider carry `engine`, `model`, `model_small`, `binary`, `version`, `tested_version`; the line adds `[opencode, model M, binary B, version V]` and `(tested with T)` for another one. `doctor` prints the engine line with the version read now, warns for another version, keeps the `no_engine` line with the paths looked at, and for the credential says the client receives it as `FALLBACK_OPENCODE_API_KEY` instead of the Claude CLI's variable check. Tests: `OpencodeStatusTests` (missing binary, another version, no failure unless no provider is usable).

## 8. Documents and catalogue — after 6 and 7

- [x] 8.1 Shipped configuration, example override, contract probes and the module's list with the two new scripts. Check:
  `python3 scripts/validate-toolkit.py` and the module and contract tests.
  Result: the module lists `fallback-opencode` and `fallback-opencode-shell` (validate-toolkit: 0 errors, the two `global-orphan` errors gone); the shipped configuration already carried the engine keys from group 1; the full example override gains a third provider with `engine: opencode`; two new `fallback-mode` probes (a provider without its binary is skipped in `status` and named by `doctor`), 15 probes, 0 failures; `ProviderFallbackContractTest`, `test_override_hygiene`, `test_catalog_copies`, `test_doctor` and `test_drift_lock` OK. `test_installer` and `test_sync` as a whole hit a 280 s limit with no failure before it (not completed).
- [x] 8.2 The rule `proveedor-de-reserva.md` and `reference/modo-reserva.md`: the engine, `no_engine`, what differs and
  the limit of D7. Check: the text tests of the module, and `python3 scripts/privacy-check.py --range origin/main..HEAD`.
  Result: the rule gains the two engines, `no engine (skipped)` and the D7 limit; the reference lists the new state and what `status` and `run result` show; `test_supervisor_reserve_text` 10 tests OK; privacy-check on the range: 0 findings. Also done here: the stall probe binds its resolved binary's install root inside the no-network sandbox and exits 3 when a phase measured no start (design facts F24 and F25 added).

## 9. Verification — after 8

- [x] 9.1 The suite in the cloud. Check: green for the commit to be merged.
  Result: the whole suite for a32e5363 in the cloud, 6,479 tests, 0 failures.
- [x] 9.2 One real queued run with an open model through the installed module, in a scratch project. Check: a reviewed
  commit in quarantine, `status` with the provider that served it, no trace of the credential, no process left.
  Result: installed 26d123ad; one queued run with `kimi-k3.1-pro`: 3 failing tests fixed, the check green, one commit in
  quarantine with the developer's identity, the branch not moved; `status` and `run result` name the provider and its
  usage (15 steps); the credential's value was not found in 6,324 files of state, logs and scratch; no client process
  left.
- [x] 9.3 A pass-on between engines with a made-up key in the opencode entry. Check: `rejected_by` names it and the next
  provider serves the run.
  Result: with a made-up key in an opencode entry placed first, `rejected_by` names it and the next provider, of the
  Claude engine, served the run.
- [x] 9.4 `VERIFY.md` with the evidence for each requirement, and what stayed unverified. Check: every OE1 to OE17 has a
  line.
  Result: `VERIFY.md` has one row per requirement with the tests that cover it and what is not verified for real (a
  credit refusal by an opencode provider; a long run that needs compaction).
