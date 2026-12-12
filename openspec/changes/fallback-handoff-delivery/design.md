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

### D3 — What a run's own commands can see (not closed)

The CLI's Bash tool starts its commands with the CLI's environment, so the credential is in it under whatever name
the CLI receives it, as it was before this change under the line's name. The gate's allow-list refuses `$`, `env`,
`printenv` and every interpreter one-liner, but `python3 <script in the clone>` is allowed and can read its
environment. The CLI's own scrubbing (F6) would also force the permission mode to `default`, which stops an unattended
`-p` run at its first edit, so it is not used. Closing this needs a verified CLI-level mechanism (a shell prefix that
unsets the variable, or the scrub with a permission setup that still lets the run work), proven with the real CLI. It
is left as an open task.

### D4 — The refusal of the credential is its own small record

`state.json` is rewritten by every tick from the decision and only keeps the fields it names; a refusal kept there would
be lost at the next tick, and `record_end` writes nothing when the state is stale. The refusal goes to
`credential.json` beside it, under the same lock: the last run, the time of the first refusal and the episode already
told. A run whose CLI exits 0 reached the provider with the credential and removes the record (a `credential-accepted`
line in `flips.log`). `status` shows the record instead of `provider ok` (`provider answers` when the health URL
answers), also when the state itself is stale; `doctor` reports it as a failure. The notice `credential-rejected` goes
out once per episode through `notify.announce`, the channel every other notice of the module uses.
