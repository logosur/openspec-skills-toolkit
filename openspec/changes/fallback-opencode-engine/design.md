# Design — fallback-opencode-engine

Code citations are to `global/scripts/` at the base of this change. Each fact says how it is known:
**code** (read in this repository), **observed** (seen with opencode 1.19.6 in an isolated sandbox against a local
stand-in server and a made-up key), **binary** (read in the text of that same opencode binary, not exercised) or
**unverified** (a task of group 0 settles it).

## Facts

| # | Fact | How known |
|---|------|-----------|
| F1 | The runner starts one launcher, `claude-fallback`, and reads one JSON object of `type: result` from its output (`runner.py`: `launcher_path`, `cli_result`, `execute`) | code |
| F2 | `credit_refused` needs `is_error` and an `api_error_status` among the provider's statuses; its regex reads `api_error_type` or `result`. `credential_failure` needs a failed exit and 401 or 403 | code |
| F3 | The runner keeps the first 4 MiB of each output stream (`OUTPUT_MAX_BYTES`), so a long event stream would lose its end: the final text, the error and the usage | code |
| F4 | A Claude run records no token usage, in `run.json` or `result.json` | code |
| F5 | `outer_command` binds read-only paths first and writable ones after them, so a `.git` listed as readable under a writable clone ends up writable | code |
| F6 | An unknown key of a provider entry is dropped in silence (`config.py`: `_providers`, `_nested`), so today an entry with `engine` would be served by the Claude CLI | code |
| F7 | Events are one JSON object per line: `type`, `timestamp`, `sessionID` and `part` or `error`. A reply gives `step_start`, `text` (`part.text`), `step_finish` (`part.reason`, `part.tokens`); a tool call gives `tool_use` (`part.tool`, `part.state`) once it has ended. Exit 0 | observed |
| F8 | A 401 and a 402 are tried once and give one `error` event with `error.data.statusCode`, `error.data.message` and `error.data.responseBody`. Exit 1 | observed |
| F9 | A 429 is retried without any event: four requests and no output in 45 s. The binary allows five retries, 2 s doubling to 30 s, but obeys a `retry-after` header with no practical upper limit | observed; the policy, binary |
| F10 | The process environment, key included, is visible to the commands of the bash tool | observed |
| F11 | The configuration key `shell` selects the shell of the bash tool (its log names the configured path); a shell with an unknown name is called as `<shell> -c <command>` | selection observed; call form, binary |
| F12 | With `OPENCODE_DISABLE_PROJECT_CONFIG` the clone's `AGENTS.md` is not sent, and a file named in the configuration key `instructions` is | observed |
| F13 | A tool outside the permission list, or a path outside the clone, is refused to the model and the run goes on. A permission that would be asked is rejected unless `--auto` is given | refusal observed; `--auto`, binary |
| F14 | Without `--title` there is one extra model request | observed |
| F15 | The `@ai-sdk/openai-compatible` provider works with no network but the provider: it needs no download | observed |
| F16 | On a heavily loaded machine five runs in a row stalled at start, before the first request and with no event; four of them also outlived a SIGTERM and needed SIGKILL. Cause unknown; the same case had worked minutes before | observed |

## Decisions

### D1 — `engine` is a field of a chain entry, and an unknown value never means Claude

`providers[].engine` is `claude` (default) or `opencode`. Any other value, a `wire` other than `openai-compatible`, or a
missing binary gives the provider the status `no_engine` with its reason. `chain.py` treats it as `not_configured`: it is
skipped, it never makes the chain "waiting", and the others serve. The old single `provider` object stays a Claude
provider; an `engine` of `opencode` there is `no_engine` with a message to move it to `providers`, so that a chain of one
`default` keeps its exact behaviour.

`base_url` is the prefix of `/chat/completions` (it normally ends in `/v1`). `model` and `model_small` keep their
meaning, so the run's tier works as today. The optional `limit` (`context`, `output`) is the model's window: without it
opencode does not compact, and a long run ends when the provider refuses the size.

### D2 — A separate launcher that prints the result the runner already reads

`fallback-opencode` is started by the runner instead of `claude-fallback` when the selected provider's engine is
`opencode`, with the brief on stdin, the same run id and `--provider NAME`. It does the same checks before it starts:
a run only in its own clone, the project instructions at the reviewed commit, the credential under `redact.read_token`,
the private temporary directory that the disk watchdog counts.

It reads the events **as a stream, outside the sandbox**, and prints one object of `type: result` at the end (F1, F3).
The runner's latch, pass-on, credential and result-line code is then used unchanged:

| Field | From |
|-------|------|
| `is_error` | an `error` event, a failed exit, a stall, or a stream with no final `step_finish` |
| `api_error_status` | `error.data.statusCode` of the last `error` event, otherwise absent |
| `api_error_type` | the error type inside `error.data.responseBody`, when it is JSON |
| `result` | on success, the text parts of the last message; on error, the error's own message |
| `usage` | the sum of `part.tokens` over every `step_finish` |

Only `error` events and the exit status can mean a refusal. Text of the model, of a file or of a command never can, so a
model that writes "402 insufficient credit" does not latch a provider. A line that is not JSON, or of an unknown `type`,
is counted and ignored. A launcher whose stream reported an error never exits 0.

*Rejected:* teaching the runner to read events. It would need a second reader for each of its decisions and a different
output cap.

### D3 — A private configuration, and nothing of the user's

The configuration is written in the run's temporary directory and named by `OPENCODE_CONFIG`; `HOME` and the four XDG
directories point into the same directory. The user's home is not in the sandbox's view, so neither the user's opencode
nor codex configuration can be read, whatever opencode looks for. The launcher does not read them either. It holds:

- one provider, and `enabled_providers` naming only it; `model` and `small_model` both of that provider;
- the key as `{env:NAME}`, never its value;
- `instructions` with the project instructions of the reviewed commit; project configuration disabled (F12);
- `share` disabled, `autoupdate` and `snapshot` off, no MCP server, no plugin (`--pure` too);
- the permissions of D5 and the shell of D4.

Every download is switched off (models list, update, language servers). `--title` is given (F14).

### D4 — Every command goes through the gate's decision and an inner sandbox

With the Claude engine a command is held by the CLI's own sandbox and by `fallback-gate`. Neither exists inside opencode,
and F10 would hand the key to any command. The configured `shell` (F11) is therefore `fallback-opencode-shell`, which for
each command:

1. gives `fallback-gate` the payload of a `Bash` call with that command and directory, and refuses the command unless
   the gate ends cleanly without a denial. The allow-list and the git rules stay in one place;
2. runs it in an inner bubblewrap modelled on `guard.check_command`: no network, its own process namespace (the
   environment of the opencode process is not reachable through `/proc`), the clone writable with `.git` read-only, a
   private home, and an environment without the key.

If the wrapper cannot be enforced, the launcher does not start the model. It proves it on every launch by running a
fixed command through the wrapper that must fail to see the key, the network and a writable `.git`. If task 0.4 shows
that opencode does not always use the configured shell, the bash tool is denied and the engine offers file tools only.

*Rejected:* opencode's own `bash` permission patterns as the only control. They match command text, a second allow-list
would drift from the gate's, and they do not hide the key.

### D5 — Permissions: closed by default

`"*": "deny"`, then `read`, `edit`, `glob`, `grep`, `list` and `bash` allowed. Web access, questions, subagents, skills
and directories outside the clone are denied. `--auto` is never passed, so what is not listed is refused (F13).

File tools run inside the opencode process and not in the wrapper. What holds them is the outer sandbox: it contains
only the clone, the run's temporary directory and the system view. The clone's `.git` is bound read-only **after** the
clone (F5 needs a new argument of `outer_command`; its default leaves the Claude launcher's command as it is). The
credential file and the gate's log are not bound at all.

### D6 — The network is the provider's host only

The launcher uses the same `netrelay.Relay` with the one `host:port` of `base_url`, in a sandbox with no network of its
own. That opencode sends its model requests through the relay's proxy variables is unverified (task 0.5). If it does not,
the engine is not shippable as designed, and the change returns to design rather than opening the network.

### D7 — The key

The launcher reads it outside the sandbox and hands it to opencode in one variable, whose name is in the private
configuration. It is not written to disk, an argument or a log. The result object, the logs and every message are
redacted as today. In addition, a run whose tree or commit message contains the key's value is not imported.

*Limit, the same in kind as with the Claude engine:* the opencode process holds the key, and its file tools could read
it, for example through a link to `/proc/self/environ`. It could only reach the provider that already owns it or the
run's own files; the import check finds the plain value, not an encoded one.

### D8 — Refusals, rejections and silence

A refusal for credit is `credit_refusal_pattern` of the provider, applied to the fields of D2, and a rejected credential
is 401 or 403. From there everything is `fallback-provider-chain` D5 and D9. Any other failure is `model_failed`.

F9 and F16 need one more rule. With no event for `stall_s` (900 s by default, always below the run's own limit) the
launcher stops the whole process group, with SIGKILL after the grace, and reports an error with no status. That is a
`model_failed`, and the existing failure streak latches a provider that keeps doing it. A 429 that means "out of credit"
is seen as such only if opencode ends with an `error` event before `stall_s`, or if task 0.3 finds a structured sign of
it. Until then a long `retry-after` costs up to `stall_s` and counts as a failed attempt; the design does not guess.

*Rejected:* a small proxy that reads the provider's answers. It would be a gateway holding the key (see Alternatives).

### D9 — Same contract for the result

Unchanged: no git in the run, the message in `.fallback-commit-message`, one commit made by the runner and imported to
`refs/fallback/<id>/<n>`, the review paths, the check's sandbox and the sanitised `run logs|result|commits`. New: a run of
this engine that touches `.opencode/`, `opencode.json` or `opencode.jsonc` is not imported, like `.claude/` today
(`isolation.loads_as_config`). `AGENTS.md` is already a review path.

### D10 — `status`, `doctor`, `claude-fallback`

`status` and `doctor` show per opencode provider its engine, model, binary and version. The binary is `binary` of the
entry, else the one in `PATH`, else the client's default install directory. Its version is read by `tick` and `doctor`
with a private home and a time limit, and kept in the state with the file's size and time; `status` runs nothing. A
version other than the one the probes were made with is a `doctor` warning, not a failure: event shapes can change.

`claude-fallback` opens the Claude CLI. Without `--provider` it passes over opencode entries; with the name of one it
exits 3 and says that the provider serves queued runs only.

### D11 — Usage

`result.json` and `run.json` of an opencode run carry `usage`: `input`, `output`, `reasoning`, `cache_read`,
`cache_write` and `steps`, summed over the run, or null when no figure arrived. No cost is computed. Claude runs record
none today (F4), and this change leaves that gap as it is: their `usage` is absent, never shown as zero.

### D12 — Privacy

The provider receives what a Claude run sends: the brief, the project instructions at the reviewed commit, the files the
model reads and the output of permitted commands. opencode adds its own system prompt, the tool descriptions, the
clone's path, the platform and the date. No session is shared, and no other host is reachable.

## Alternatives rejected

- **A translating gateway** in front of the Claude CLI. It is one more service that holds every credential and sees all
  the content. One was already rejected for that reason: versions 1.82.7 and 1.82.8 of LiteLLM stole credentials.
- **The codex client as the engine.** It would work through `/v1/responses` and stays a later option: `engine` is an
  open list and D2's result object is the seam. opencode goes first because it is one binary, has JSON events and is
  already proven with this kind of provider.
- **The user's own opencode configuration.** It holds a literal key and loads the user's agents and plugins.
- **`opencode serve`** with a client. A listening service for each run, with no gain over the events of `run`.

## Risks

- **Event shapes and the shell setting are not a stable interface** of opencode. The adapter fails closed (an unknown
  stream is an error), and `doctor` warns about an untested version.
- **Stalls at start (F16)** may make the engine useless on a loaded machine. Task 0.6 measures it before any code.
- **Quality of the open models** for unattended work is unknown. The quarantine review is what protects the project.
- **The nested sandbox** may not start inside the outer one for a reason not foreseen here; task 0.4 comes first.
