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
| F7 | Events are one JSON object per line: `type`, `timestamp`, `sessionID` and `part` or `error`. A reply gives `step_start`, `text` (`part.text`), `step_finish` (`part.reason` `stop` or `tool-calls`, `part.tokens`, `part.cost`); a tool call gives `tool_use` (`part.tool`, `part.state` with `status` `completed` or `error`, `input`, `output` or `error`, `metadata`) once it has ended. Exit 0. A tool that fails (a `read` of a missing file) is a `tool_use` with `status` `error` and the run goes on; a command that exits non-zero is `completed` with `metadata.exit` set. `part.tokens` is `{total, input, output, reasoning, cache{read, write}}`; `total` adds `cache.read` and `reasoning` and `input` leaves `cache.read` out | observed (task 0.1, fixtures) |
| F8 | A 401 and a 402 are tried once and give one `error` event: `error.name` `APIError`, `error.data.statusCode`, `message`, `isRetryable` false, `responseHeaders`, `responseBody` (a **string**) and `metadata.url`. Exit 1, nothing on stderr | observed (task 0.1, fixtures) |
| F9 | A 429 is retried without any event and ends in one `error` event with `statusCode` 429 and `isRetryable` true, exit 1. Without `retry-after`: six requests at 0, 2, 7, 15, 35 and 68 s, the end at 74 s. With `retry-after: 5`: six requests 5 s apart, the end at 30 s. With `retry-after: 3600`: one request and nothing for the 61 s watched; the header is honoured with no practical cap. `--print-logs` gives one `level=ERROR message="stream error"` line per refusal with the provider's message and nothing else: no status, no delay | observed (task 0.3) |
| F10 | The process environment, key included, is visible to the commands of the bash tool | observed (task 0.4) |
| F11 | The configuration key `shell` selects the shell of the bash tool and it is called for every command as `<shell> -c <command>`, with the clone as directory, or the call's `workdir` when that lies inside the clone | observed (task 0.4) |
| F12 | With `OPENCODE_DISABLE_PROJECT_CONFIG` the clone's `AGENTS.md` is not sent, and a file named in the configuration key `instructions` is | observed |
| F13 | A tool outside the permission list, or a path outside the clone, is refused to the model and the run goes on (`tool_use` with `status` `error`, the text starting "The user has specified a rule which prevents you from using this specific tool call"). A permission that would be asked is rejected unless `--auto` is given. A command that **names** a path outside the clone (`/etc/...`, `/proc/...`, `cd /usr`) is refused by opencode before the shell is called; `/tmp`, `/dev/null` and relative paths are not | observed (task 0.4); `--auto`, binary |
| F14 | Without `--title` there is one extra model request | observed |
| F15 | The `@ai-sdk/openai-compatible` provider needs no download to answer: with no route out, or only the relay, a run completes. It is **not** true that opencode asks for nothing: see F16 and F17 | observed (tasks 0.3, 0.5) |
| F16 | **The stall of the first draft was opencode's background install of its own plugin package**, started whenever configuration is loaded, also with `--pure`, into `$XDG_CONFIG_HOME/opencode/node_modules` (it needs the npm registry). With a route to the internet the main thread then spins at about 100 % of a core, its memory grows to about 1.1 GB, the install never ends and SIGTERM is ignored. It shows as no event at start (5 of 11 runs of one case) or as a freeze after 10 to 20 s of a long run (all 8 runs with a 429 retry; a long run of fast tool calls). A run that ends in about 10 s often escapes. With no route out, or with only the relay, 0 stalls in about 15 runs, one of 26 steps and 33 s. `OPENCODE_DISABLE_DEFAULT_PLUGINS` and `OPENCODE_DISABLE_FFF` do not stop the attempt | observed (tasks 0.3, 0.5, 0.6 not run) |
| F17 | Through the relay, opencode itself asks at every start for `CONNECT registry.npmjs.org:443` (the install of F16) and, **only when no `rg` is on the `PATH`**, `CONNECT github.com:443` (a download of ripgrep). The relay refuses both (403); nothing is downloaded, nothing stalls. The model's own requests arrive through the same proxy: `http` as an absolute-form request, `https` as one `CONNECT host:port`, and one tunnel carried all seven requests of a real run. The name of the provider's host is never resolved inside the sandbox | observed (task 0.5) |
| F18 | `grep` and `glob` run ripgrep. With no `rg` on the `PATH` of the sandbox both end `error` ("ripgrep execution failed") and opencode tries the download of F17; with a ripgrep 15 binary bound read-only into the sandbox and on the `PATH` both work, with no download attempt | observed (task 0.8) |
| F19 | Started with only `--clearenv`, an inner bubblewrap still shows the credential in `/proc/1/environ` (its own init, in the inner process namespace); started as `env -i PATH=… bwrap …` no process of the inner sandbox holds it. An inner bubblewrap with `--unshare-all` starts inside the outer sandbox: it prints `ok`, writes in the clone, cannot write to a read-only `.git`, cannot connect anywhere and sees no other process | observed (task 0.4) |
| F20 | `fallback-gate`, called by hand as a hook with the JSON of a `Bash` call and a run's environment, always exits 0 in 0.07 to 0.15 s. Allow is **empty output**; deny is one JSON line `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"…"}}`. Empty input, text that is not JSON and a call with no command are denied ("the gate could not judge this call"); another event is allowed. Allowed: `ls -la`, `git status --short`, `git diff`, `git log --oneline -3`, `python3 test_calc.py`, `python3 -m unittest -q`, `grep -rn add .`, `cat calc.py`, `cat calc.py \| head -1`. Denied: `git commit`, `git add -A`, `git push`, `ssh`, `make deploy`, `cat /etc/hostname`, and for a command form not on the allow-list `pytest`, `python3 -m pytest`, `sed`, `echo`, `curl`, `npm test`, any redirection and `2>&1` | observed (task 0.7) |
| F21 | A command the wrapper refuses is shown to the model as a completed call with `metadata.exit` 126 and the wrapper's stderr as output, and the run goes on | observed (task 0.4) |
| F22 | The real provider answers a made-up key with HTTP 401, `content-type: application/json` and `{"error":{"message":"Invalid API key.","type":"auth_error","param":"key","code":"401"}}` (`code` a string); no `www-authenticate`, no `retry-after`. How it answers a lack of credit is **unverified**: it cannot be provoked without spending, and the 402 of the fixtures is the stand-in's | observed (task 0.2) |
| F23 | The provider's `GET <base_url>/models` needs the key and returns 28 entries, each with `id`, `context_window`, `max_output_tokens`, `mode` and capability flags (`supports_function_calling`, `supports_reasoning`, `supports_tool_choice`, `supports_parallel_function_calling`). Its `owned_by` is `openai` for everything, so it says nothing about which models are open. It lists closed models next to the open ones | observed (task 0.9) |
| F24 | A configuration planted in the clone is loaded by a second loader whatever `--pure` and `OPENCODE_DISABLE_PROJECT_CONFIG` say: a `.opencode/plugin/x.js` ran, with the client's whole environment, the credential included. The client's own configuration paths of the clone (`.opencode`, `opencode.json`, `opencode.jsonc`) are therefore covered by **empty, read-only stand-ins** in the sandbox's view (`outer_command(..., masked=...)`), and the clone is left as it was; an empty stand-in a killed launcher leaves behind is removed before the import when git does not track it (`isolation.drop_leftovers`) | observed (task 5.2) |
| F25 | When the user has no inotify instance left (`fs.inotify.max_user_instances` is one count for the whole machine) the client hangs at **every** start, before its first request: its bundled file watcher waits for a thread that has already ended. This is another cause than F16's. `OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER` is therefore set for every run (a run of one brief needs no watcher) | observed (task 5.2) |

Task 0.5 is met by this reading: the model's requests go through the relay, the provider's name is never resolved
locally, and the engine's own calls to other hosts (F17) are refused by the relay and download nothing. The decision it
protects, D6, stands with a correction.

## Probe results

**0.3, the nine values** (stand-in answering 429 every time, run in a sandbox with no network):

| `retry-after` | Time to the end | Events | Exit |
|---------------|-----------------|--------|------|
| none | 74 s | one `error` (429, retryable) | 1 |
| 5 | 30 s | one `error` (429, retryable) | 1 |
| 3600 | no end in 61 s; by F9's rule, after the 3600 s wait, not waited for | none | killed by the probe |

A refusal can be seen before `stall_s` only when `retry-after` is small (D8).

**0.9, one real task.** The model was chosen from the provider's own `/models` (F23) as the open model for agentic coding
with the strongest signals: `kimi-k3.1-pro`, with function calling over `/v1/chat/completions`, reasoning, a window of
about a million tokens and an output limit above any need. The closed models in the list were left out, and so were
`glm5.4` (no `tool_choice`), `deepseek-v4-pro` (no response schema) and the flash models (smaller). This is a choice from metadata and one task, not a comparison: no other model was run.

The task, in a scratch repository of invented files (`calc.py` with `add` subtracting, `test_calc.py`): fix the bug,
check with `python3 -m unittest -q`, write the one-line message in `.fallback-commit-message`, no git. Run in the
fallback runner's own outer sandbox and relay, with a prototype of the wrapper of D4. Result: exit 0 in 36 s, seven model
steps (look, read both files, run the tests, edit, run the tests, write the message, read both back), the edit was right
(`a + b`), the tests passed, the message file was written, no git was run, the relay recorded one allowed connection to
the provider (and the refused one of the install, F17), and both test commands went through the gate and the inner sandbox.

| Sum over the seven `step_finish` | Tokens |
|----------------------------------|--------|
| `input` (not cached) | 7938 |
| `cache.read` | 35072 |
| `output` | 785 |
| `reasoning` | 516 |

These could not be compared with the provider's own usage page: this session cannot read it. They are **not comparable**
here. Whether the provider's `completion_tokens` counts `reasoning` inside `output`, and whether its "prompt" counts the
cached part, is therefore unverified (D11).

**Models.** For real work, `kimi-k3.1-pro`: it is the only one that was run, and it did the task. For small tasks (the
run's `model_small`), a flash model, `deepseek-v4-flash` or `glm5.3-flash`: both advertise function calling, parallel
calls and `tool_choice`, and neither was run, so this is a hypothesis for the first real queued run (task 9.2).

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
| `api_error_type` | `error.type` inside `error.data.responseBody`, which is a string that is parsed when it is JSON (F8, F22) |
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

The client's own configuration paths in the clone are hidden from it as well (F24), and its file watcher is off (F25).
Every download that has a switch is switched off (models list, update, language servers). Two have none: the install of
the plugin package and the download of ripgrep (F16, F17). They are not prevented but **refused** by the relay (D6), and the
run needs a ripgrep binary in its view (D5). `--title` is given (F14).

### D4 — Every command goes through the gate's decision and an inner sandbox

With the Claude engine a command is held by the CLI's own sandbox and by `fallback-gate`. Neither exists inside opencode,
and F10 would hand the key to any command. The configured `shell` (F11) is therefore `fallback-opencode-shell`, which for
each command:

1. gives `fallback-gate` the payload of a `Bash` call with that command and directory (F20), and refuses the command
   unless the gate exits 0 with **empty output** within a few seconds. A denial (the JSON line), a failed or timed-out
   gate, an unparsable answer and a gate that is missing are all a refusal: exit 126 with the gate's reason on stderr,
   which the model sees as the command's output (F21). The allow-list and the git rules stay in one place;
2. runs it in an inner bubblewrap modelled on `guard.check_command`: no network, its own process namespace, the clone
   writable with `.git` read-only, a private home and an empty environment. **The wrapper clears its own environment
   before it starts bubblewrap** (`env -i PATH=… bwrap …`), because `--clearenv` alone leaves the credential in
   `/proc/1/environ` of the inner namespace (F19). This corrects the first draft, which relied on the process
   namespace and `--clearenv`.

If the wrapper cannot be enforced, the launcher does not start the model. It proves it on every launch by running a
fixed command through the wrapper that must fail to see the key (in the environment **and** in every `/proc/*/environ`),
the network and a writable `.git`. Task 0.4 found that opencode calls the configured shell for every command (F11) and
that the inner sandbox starts (F19), so the fallback of the first draft (deny the bash tool) is not needed.

Two limits the probes found, neither a hole: opencode refuses by itself, before the wrapper, a command that names a path
outside the clone (F13), which is stricter than the gate; and the gate's allow-list is narrow (no `pytest`, no `echo`,
no redirection, no pipe with `2>&1`, F20), so an unattended run must be told in its brief which test command it may use.

*Rejected:* opencode's own `bash` permission patterns as the only control. They match command text, a second allow-list
would drift from the gate's, and they do not hide the key.

### D5 — Permissions: closed by default

`"*": "deny"`, then `read`, `edit`, `glob`, `grep`, `list` and `bash` allowed. Web access, questions, subagents, skills
and directories outside the clone are denied. `--auto` is never passed, so what is not listed is refused (F13).

`glob` and `grep` need a ripgrep binary (F18): the launcher binds the `rg` it finds (the entry's `ripgrep`, else the one in
`PATH`) read-only into the sandbox's view and puts its directory on the `PATH` of opencode. With none, it denies `glob` and
`grep` in the permissions, says so in the run's log, and the model still has `read` and the gate's `grep -rn`.

File tools run inside the opencode process and not in the wrapper. What holds them is the outer sandbox: it contains
only the clone, the run's temporary directory and the system view. The clone's `.git` is bound read-only **after** the
clone (F5 needs a new argument of `outer_command`; its default leaves the Claude launcher's command as it is). The
credential file and the gate's log are not bound at all.

### D6 — The network is the provider's host only

The launcher uses the same `netrelay.Relay` with the one `host:port` of `base_url`, in a sandbox with no network of its
own. **Task 0.5 confirms it works:** opencode sends its model requests through `HTTP_PROXY` and `HTTPS_PROXY` alone, `http`
and `https`, and never resolves the provider's name (F17).

Two corrections to the first draft. First, opencode does ask for other hosts of its own accord at every start (the npm
registry, and GitHub when there is no ripgrep, F17); "no download" holds because the relay **refuses** them, not because
opencode does not try, so the relay is mandatory and a launcher that cannot start it does not start the model. Second,
and more important, the stall of F16 comes from that install when it finds a way out. The engine must therefore never be
given a route to the internet, not for a moment, not for "just the first call": the sandbox has no network and the relay
is the only way out. That also means the relay's record of a run holds refused attempts, so a test counts **accepted**
connections (the spec's OE7 scenario is worded that way).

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

F9 and F16 need more rules.

- **A refusal for credit is seen at once, a 429 is not.** A 401 or 402 is one request and one `error` event (F8). A 429
  is retried silently and ends in an `error` event only after about 74 s with no `retry-after`, about 30 s with 5 s, and
  not within `stall_s` with a large one (F9; the table of task 0.3). So a refusal can be seen **before `stall_s` only when
  `retry-after` is small**; a large one is a silence that costs up to `stall_s` and counts as a failed attempt. Nothing in
  `--print-logs` helps: it has the provider's message but no status or delay (F9). The design does not guess.
- **Two limits, not one.** Since the stall of F16 is an opencode that prints nothing at start, and a normal start prints
  its first line within about 4 to 7 s (observed), the launcher has `start_s` (default 60): no line at all within it
  stops the group and reports an error with no status, counted as `model_failed`. `stall_s` (900 by default, always
  below the run's own limit) stays for silence after the start. Both stop the whole process group, SIGKILL after the grace
  (a stalled opencode ignores SIGTERM, F16).
- **No route out** is what prevents the stall (F16), so the limits are a safety net and not the cure.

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
`cache_write` and `steps`, summed over the run, or null when no figure arrived. The sum is of the parts, never of
`part.tokens.total`, which already adds the cache and the reasoning (F7). `input` is the **uncached** input. Whether these
equal the provider's own page is unverified (task 0.9). No cost is computed. Claude runs record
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
- **Stalls (F16)** come from the install that needs a route to the internet. With only the relay none was seen in about 15
  runs, including a long one; that is a small sample and task 0.6 (in the cloud, never here) is still the measure. It must
  be run with the relay-only sandbox as well as with the open network, and the change stops if a quiet machine stalls
  more than once in twenty.
- **Quality of the open models** for unattended work is known from one task of seven steps with one model (task 0.9). The
  quarantine review is what protects the project.
- **The nested sandbox** starts inside the outer one (F19); the remaining risk is a different kernel or bubblewrap in
  the cloud runner, which the launcher's proof on every launch (D4) catches.
