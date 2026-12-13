# Design — fallback-handoff-delivery

## Facts this change starts from

| ID | Fact | Source |
|----|------|--------|
| F1 | A background command's end reaches the session as `<task-notification>` with `<task-id>`, `<tool-use-id>`, `<output-file>`, `<status>` and `<summary>`; the output itself is not in the text. | the notices of the episode, read on the machine |
| F2 | The output file of a background shell command is a regular file at `<temporary root>/claude-<uid>/<project folder>/<session id>/tasks/<task id>.output` and ends with the command's last line, a blank line and `[exited with code N]`. Agent tasks have links there instead. | the machine's temporary root |
| F3 | The gate admitted a watcher signal only from the prompt's text (`WATCH_MARKER.search(prompt)`). | `global/hooks/fallback-gate`, `prompt_decision` before this change |
| F4 | The launcher set `child_env[token_env] = token`; `token_env` is also the line name `read_token` looks for. | `global/scripts/claude-fallback`, `redact.read_token` |
| F5 | The CLI takes a custom endpoint's credential from `ANTHROPIC_AUTH_TOKEN` (bearer) or `ANTHROPIC_API_KEY` (API key). | the owner's own working launcher for the same provider uses `ANTHROPIC_AUTH_TOKEN` with `ANTHROPIC_API_KEY=''` |
| F6 | The CLI offers `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`, which strips Anthropic credentials from subprocesses but also forces the permission mode to `default` and needs its own bubblewrap setup. | the CLI's own help text |
| F7 | The installed CLI (2.1.346) starts the commands of a run without `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN`. Inside a reserve run started by this launcher, a script in the clone found none of the three in its environment, nor had the shell that ran it, while the launcher's other variables were there; the first process of its sandbox refused its environment to the script. The same absence was found for hooks on 2026-11-29. Measured again outside a reserve run, on 2026-12-13, with the real CLI 2.1.346 and a stub provider (the credential in the token file under each of the two names the CLI reads): the same script found no variable holding the value (`HOLDERS []`) and no process of the sandbox that started with it, while the control, a launcher that also sets the value under a name the CLI does not withhold, found both. | first measured on 2026-12-13 from inside a reserve run, names and presence only (`kimi-fallback`, probe 0.1); then by the two real-CLI tests of task 2.3 |

## Decisions

### D1 — The signal is read from the named output file, bounded and confined

The gate keeps the text signal as it was and adds the file: for each `<output-file>` of a notice (at most four), it
reads the last 8 KiB and takes the last line that starts with a watcher signal. A line that only mentions one (an
`echo` of it) does not count. The file is read only when all of these hold:

- the path is absolute and already normal (no `..`);
- its directory, resolved, is `…/claude-<this uid>/<any>/<this session id>/tasks`, owned by this user;
- the file is opened through that directory without following a link, is regular and is owned by this user.

Anything else is no signal, and the notice is held as before. The record of markers already seen per session and
episode is the same one the text signal uses, so a signal still opens one turn, whichever way it arrives.

Rejected: trusting `<summary>` or the task id (they carry no output), and following the agent-task links (their target
is a transcript, not a watcher's output).

### D2 — The file's line name and the CLI's variable are two things

`token_env` keeps its meaning for the file (no configuration is edited). `redact.cli_token_env` maps it: a name in
`CLI_CREDENTIAL_VARS` (`ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY`) is kept, any other becomes
`ANTHROPIC_AUTH_TOKEN`, as the owner's working launcher does. No new configuration key: the only choice it would offer
is bearer or API key, and a configuration that wants the API key already names `ANTHROPIC_API_KEY`.

The hooks' `env -u` list holds every name the credential can have (the CLI's, the line's, both CLI names), so a hook
never inherits it whatever the configuration says. Redaction is by value, read from the file by the line name, so it
needed no change; a test proves it with another tool's env file.

### D3 — What a run's own commands can see

D3 first said that the Bash tool of the CLI starts a command with the CLI's environment, so the credential was in it,
under whatever name the CLI receives it. That was not measured, and the installed CLI does otherwise (F7): it starts
the commands of a run without its credential variables, and gives none of them to its hooks. So the mechanism is the
CLI's own, and the launcher already does its part:

- the credential reaches the CLI under a name it reads and withholds (`CLI_CREDENTIAL_VARS`, D2), never under the
  line's name, which is one the CLI does not know;
- every command of a run goes through the CLI's sandbox, which the launcher's settings make mandatory (enabled, no
  unsandboxed command, no excluded command) and a run cannot switch off, since only the settings the launcher passes
  apply.

The scrub of F6 is not used: it would still force the permission mode to `default`, which stops an unattended `-p`
run at its first edit. The launcher is not changed for this task.

The proof is with the real CLI, and it is done (task 2.3, measured on 2026-12-13 with CLI 2.1.346). A script of the
clone prints whether a variable of its environment, or of a process of its sandbox it can inspect, holds the
credential's value, under either name the CLI reads it from. `test_launcher_real_cli_a_runs_own_commands_do_not_inherit_the_credential`
passes for both names; its control, `test_launcher_real_cli_the_credential_detector_fails_with_a_name_the_cli_does_not_withhold`,
shows the same script finding the value when the launcher also sets it under a name the CLI does not withhold, so
the first test can fail. The credential does leave in the auth header of the CLI's requests (that is the sign-in);
what the test asserts is that nothing a command prints, and no request body, carries it. The gate's allow-list is as
it was: it refuses `$`, `env`, `printenv` and every interpreter one-liner, and `python3 <script in the clone>` is
allowed, which is what the tests use. The measurement holds for the CLI version it was made on: **measure again
when the CLI changes major or minor version** (the two tests are the way, outside a reserve run).

### D4 — The refusal of the credential is its own small record

`state.json` is rewritten by every tick from the decision and only keeps the fields it names; a refusal kept there would
be lost at the next tick, and `record_end` writes nothing when the state is stale. The refusal goes to
`credential.json` beside it, under the same lock: the last run, the time of the first refusal and the episode already
told. A run whose CLI exits 0 reached the provider with the credential and removes the record (a `credential-accepted`
line in `flips.log`). `status` shows the record instead of `provider ok` (`provider answers` when the health URL
answers), also when the state itself is stale; `doctor` reports it as a failure. The notice `credential-rejected` goes
out once per episode through `notify.announce`, the channel every other notice of the module uses.

## Limits (D3)

- The withholding is the CLI's, measured on 2.1.346 for the commands of a run and on 2026-11-29 for its hooks. The
  launcher pins no CLI version: a CLI that hands the variables out again is caught by the two real-CLI tests alone,
  and only where they run.
- The machine's `doctor` says its CLI receives the credential as `ANTHROPIC_AUTH_TOKEN` (`VERIFY.md`), so the run
  measured had it under that name, with `ANTHROPIC_API_KEY` the empty one the launcher sets. Under a non-empty
  `ANTHROPIC_API_KEY` the real-CLI test alone answers.
- The tests of `LauncherContextRealCliTests` cannot run from inside a reserve run. `prepare` checks the clone out
  under a file-size limit of `runs.checkout_max_mib`, which with the shipped defaults is above the hard limit the
  runner gives a run (`runs.disk_max_mib`); and the CLI's binary lies under the home, which the CLI's own sandbox
  empties for the commands of a run. They run outside one.
- Only the commands of the Bash tool were measured. They all go through the CLI's sandbox (`allowUnsandboxedCommands`
  false, `excludedCommands` empty, `failIfUnavailable` true); a command outside it is outside the measurement, and a
  reserve run has none. Other processes the CLI itself may start for a run were not measured.
- What a command does get was listed by name only: among others the model variables, the base URL, the proxy settings
  of the sandbox and the CLI's own `CLAUDE_CODE_*` variables. That none holds the credential's value is what the
  real-CLI test asserts.
