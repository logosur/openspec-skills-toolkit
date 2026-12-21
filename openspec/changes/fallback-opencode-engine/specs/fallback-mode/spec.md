## ADDED Requirements

### Requirement: OE1 — A provider of the chain names its engine
An entry of `providers` SHALL accept an optional `engine`: `claude` (default) or `opencode`. Without it, or with `claude`, behaviour SHALL be exactly today's. An unknown engine, an unsupported `wire`, or `opencode` in the single `provider` object SHALL make that provider `no_engine` with a reason, and it SHALL never be served by the Claude CLI.

#### Scenario: No engine field
- **GIVEN** a chain whose entries have no `engine`
- **WHEN** a run starts
- **THEN** the runner calls `claude-fallback` with the same arguments and environment as before this change

#### Scenario: Unknown engine
- **GIVEN** `alpha` with `engine: "other"` and `beta` with the default engine
- **WHEN** a run starts
- **THEN** no launcher is called for `alpha`, `status` shows `alpha` as `no_engine` with the reason, and `beta` serves the run

#### Scenario: The single provider object
- **GIVEN** no `providers` and a `provider` object with `engine: "opencode"`
- **WHEN** `status` runs
- **THEN** it says `no_engine` and that the entry belongs in `providers`

### Requirement: OE2 — A missing engine never blocks the chain
When the opencode binary of an entry is missing or not executable, the provider SHALL be `no_engine` and skipped like one that is not configured. It SHALL NOT count as waiting for credit, SHALL NOT latch and SHALL NOT end a run as `blocked credential` while another provider can serve.

#### Scenario: Binary missing, another provider usable
- **GIVEN** `alpha` with the opencode engine and no binary, and a usable `beta`
- **WHEN** a run starts
- **THEN** `beta` serves it, the attempt count is untouched and `alpha` has no latch in the state

#### Scenario: Binary missing, the other out of credit
- **GIVEN** `alpha` as `no_engine` and `beta` latched out of credit
- **WHEN** the dispatcher ticks
- **THEN** the run stays pending and is not ended as blocked

### Requirement: OE3 — The runner starts the launcher of the selected engine
For a provider with the opencode engine the runner SHALL start `fallback-opencode` with the provider's name and the brief on standard input. The launcher SHALL run `opencode run --pure --format json` with the provider's model for the run's tier, a title and the run's private clone as directory, never `--auto`.

#### Scenario: Launch arguments
- **GIVEN** a run of the small tier served by an opencode entry with `model_small`
- **WHEN** it starts with a stand-in binary that records its arguments
- **THEN** they contain `--pure`, `--format json`, `--title`, `--dir` with the clone and `-m` with `model_small`, and not `--auto`

#### Scenario: Outside a run's clone
- **GIVEN** a directory that is not the run's own clone
- **WHEN** `fallback-opencode` is started there
- **THEN** it exits 3 and the opencode binary is not started

### Requirement: OE4 — The configuration is private and minimal
The launcher SHALL write a configuration in the run's temporary directory with one provider, that provider as the only one enabled for both model roles, sharing, updates and snapshots off, and project configuration disabled. Home and XDG directories SHALL point to that directory. It SHALL NOT read the user's opencode or codex configuration.

#### Scenario: The user's configuration is out of reach
- **GIVEN** a user home whose opencode and codex configurations hold a marker
- **WHEN** a run is served by the opencode engine
- **THEN** the marker appears in no request, event, log or file of the run, and those files are not visible in its sandbox

#### Scenario: A configuration planted in the repository
- **GIVEN** a clone with an `opencode.json` that names another provider and an `.opencode/` plugin that writes a file
- **WHEN** the run starts
- **THEN** every request goes to the configured provider and the plugin's file does not exist

### Requirement: OE5 — The credential is never written down
The configuration SHALL refer to the credential only by the name of an environment variable that the launcher sets. Its value SHALL NOT appear in a file, an argument, a log or a result. A run whose tree or commit message contains the value SHALL NOT be imported.

#### Scenario: Search after a run
- **GIVEN** a finished run with a known made-up credential, its temporary directory kept by the test
- **WHEN** that directory, the arguments, `output.log` and `result.json` are searched for the value
- **THEN** there is no match

#### Scenario: The credential in the work
- **GIVEN** a run that writes the value into a file of the clone
- **WHEN** it ends
- **THEN** nothing is imported to `refs/fallback/`, and the reason names the file without the value

### Requirement: OE6 — The sandbox is the Claude engine's, and `.git` is read-only
The opencode process SHALL run in the launcher's outer sandbox: the clone, the run's temporary directory and the system view, with the same size limits. The clone's `.git` SHALL be read-only. The credential file SHALL NOT be in the sandbox. The command of the Claude engine's sandbox SHALL NOT change.

#### Scenario: Writes
- **GIVEN** a run of the opencode engine
- **WHEN** a process in its sandbox writes to the clone, to the clone's `.git` and to the user's home
- **THEN** only the first write succeeds

#### Scenario: Claude engine unchanged
- **GIVEN** the same inputs before and after this change
- **WHEN** the outer sandbox command of a Claude-engine run is built
- **THEN** both commands are identical

### Requirement: OE7 — Only the provider's host is reachable
The only way out of the opencode process SHALL be the relay, and the relay SHALL accept only the host and port of the provider's `base_url`. No package, model list, update or language server SHALL be downloaded.

#### Scenario: Another host
- **GIVEN** a run whose provider is a local stand-in
- **WHEN** a process in the sandbox asks the relay for any other host
- **THEN** the connection is refused, and the relay's record of the run holds no accepted connection but the provider's address (the engine's own attempts at its package registry and at a ripgrep download are refused and may appear as refused)

### Requirement: OE8 — Commands of the model pass the gate and an inner sandbox
Each command of the model SHALL run through the wrapper: first the decision of `fallback-gate` for that command, then an inner sandbox without the credential, without network and with `.git` read-only. A gate that denies, fails or does not answer SHALL stop the command. When the launcher cannot prove the wrapper works, it SHALL NOT start the model.

#### Scenario: A denied command
- **GIVEN** a command that `fallback-gate` denies in a Claude-engine run
- **WHEN** the model calls it in an opencode run
- **THEN** it is not executed and the model receives the gate's reason

#### Scenario: The credential is not visible to a command
- **GIVEN** an allowed command that prints its environment and every readable `/proc/*/environ`
- **WHEN** the model runs it
- **THEN** the output does not contain the credential

#### Scenario: The wrapper does not work
- **GIVEN** a machine where the inner sandbox cannot start
- **WHEN** the launcher starts
- **THEN** it exits 3 with the reason and no request reaches the provider

### Requirement: OE9 — Tools are denied unless listed
The private configuration SHALL deny every permission by default and allow only reading, editing, searching and listing files, and the shell. Web access, questions, subagents and paths outside the clone SHALL be refused without stopping the run.

#### Scenario: A path outside the clone
- **GIVEN** a stand-in provider that answers with a read of a file outside the clone
- **WHEN** the run handles that call
- **THEN** the tool result is a refusal without the file's content and the run goes on to its next step

#### Scenario: Searching needs a ripgrep binary
- **GIVEN** a machine with `rg` on the launcher's `PATH`, and another without it
- **WHEN** the model calls `grep` in a run on each
- **THEN** the first answers with matches and no request but the provider's reaches the relay, and on the second the `glob` and `grep` tools are denied by the configuration and the log says why

### Requirement: OE10 — The launcher turns events into the runner's result
The launcher SHALL read the event stream as it arrives and print one result object in the shape the runner reads from the Claude CLI. The final text SHALL be the text of the last message. A stream without a final step, or with an error event, SHALL be an error with a failed exit. The length of the stream SHALL NOT lose the end of it.

#### Scenario: A long run
- **GIVEN** a stream of more than 4 MiB of tool events that ends with a text `RESULT: done`
- **WHEN** the run ends
- **THEN** the runner reads `RESULT: done` and the run's usage

#### Scenario: A cut stream
- **GIVEN** an engine that exits 0 after a tool event, with no final step
- **WHEN** the run ends
- **THEN** its outcome is `model_failed`

### Requirement: OE11 — Refusals pass the run on like the Claude engine
A refusal for credit SHALL be the provider's `credit_refusal_pattern` applied to the status and error of an error event, and a rejected credential SHALL be status 401 or 403. Each SHALL then follow the chain's existing rules. Text of the model or of a tool SHALL never count as a refusal.

#### Scenario: Out of credit
- **GIVEN** `alpha` on the opencode engine answering 402 and a usable `beta`
- **WHEN** a run starts
- **THEN** `alpha` is latched, the same run is served by `beta` with no attempt counted, and `refused_by` names `alpha`

#### Scenario: Credential rejected
- **GIVEN** `alpha` on the opencode engine answering 401 and a usable `beta`
- **WHEN** a run starts
- **THEN** `beta` serves it, `rejected_by` names `alpha`, and `alpha` has no latch

#### Scenario: The model writes about credit
- **GIVEN** a successful run whose final text says `402 insufficient credit`
- **WHEN** it ends
- **THEN** no provider is latched

### Requirement: OE12 — Unknown failures and silence end the attempt
A failure that is neither a refusal nor a rejection SHALL be `model_failed`. When no event at all arrives within `start_s` seconds of the start (60 by default), or none for `stall_s` seconds after the first (900 by default), neither above the run's own limit, the launcher SHALL stop every process of the engine and report an error that says it stalled.

#### Scenario: A provider error
- **GIVEN** an error event with status 500
- **WHEN** the run ends
- **THEN** its outcome is `model_failed` and the provider's failure streak grows by one

#### Scenario: A silent engine
- **GIVEN** `stall_s` of 2 and a stand-in binary that prints nothing and ignores SIGTERM
- **WHEN** a run starts
- **THEN** it ends as `model_failed` naming the stall, and no process of it is alive

#### Scenario: A silent start
- **GIVEN** `start_s` of 2 and a stand-in binary that prints nothing and ignores SIGTERM
- **WHEN** a run starts
- **THEN** it ends as `model_failed` naming the start, and no process of it is alive

### Requirement: OE13 — The run's contract does not depend on the engine
A run of the opencode engine SHALL write no git, leave its message in `.fallback-commit-message`, and end as one commit made by the runner and imported to `refs/fallback/<id>/<n>`, with the same review, check and sanitised output. A run of this engine that touches `.opencode/`, `opencode.json` or `opencode.jsonc` SHALL NOT be imported.

#### Scenario: A finished run
- **GIVEN** a stand-in model that edits a file and writes the message file
- **WHEN** the run ends
- **THEN** one commit with the owner's identity is in `refs/fallback/<id>/<n>` and no branch has moved

#### Scenario: Engine configuration in the work
- **GIVEN** a run of the opencode engine that adds `.opencode/plugin/x.js`
- **WHEN** it ends
- **THEN** nothing is imported and the reason names the path

#### Scenario: Terminal sequences
- **GIVEN** a final text with terminal escape sequences
- **WHEN** `run result`, `run logs` and `run commits` print it
- **THEN** the output has none

### Requirement: OE14 — `status` and `doctor` show the engine
For each opencode provider `status` and `doctor` SHALL show the engine, the model, the binary and its version. `status` SHALL NOT run the binary. `doctor` SHALL warn about a version other than the tested one, SHALL report a missing binary, and SHALL fail for the engine only when no provider of the chain is usable.

#### Scenario: Missing binary
- **GIVEN** `alpha` without its binary and a usable `beta`
- **WHEN** `doctor` runs
- **THEN** it reports `alpha` as `no_engine` with the path it looked for and does not fail because of it

#### Scenario: Another version
- **GIVEN** a binary that reports a version other than the tested one
- **WHEN** `doctor` runs
- **THEN** it warns with both versions and `status` shows the version read

### Requirement: OE15 — `claude-fallback` does not serve opencode providers
`claude-fallback` SHALL keep its behaviour for Claude-engine providers. Without `--provider` it SHALL pass over opencode entries. With the name of one it SHALL exit 3 saying that the provider serves queued runs only.

#### Scenario: Named
- **GIVEN** `alpha` with the opencode engine
- **WHEN** `claude-fallback --provider alpha` is called
- **THEN** it exits 3 with that message and starts nothing

#### Scenario: Not named
- **GIVEN** `alpha` with the opencode engine first in the list and a usable Claude-engine `beta`
- **WHEN** `claude-fallback` is called without a provider
- **THEN** it opens with `beta`

### Requirement: OE16 — Token usage is recorded
`run.json` and `result.json` of an opencode run SHALL carry `usage` with input, output, reasoning, cache read and cache write tokens and the number of steps, summed over the whole attempt, or null when the engine gave no figure. No cost SHALL be computed. A Claude run, which records none today, SHALL have no `usage` rather than zeros.

#### Scenario: Two steps
- **GIVEN** a stream with two final-step events of 80 input and 7 output tokens each
- **WHEN** the run ends
- **THEN** `usage` says 160 input, 14 output and 2 steps

#### Scenario: No figures
- **GIVEN** a stream that ends in an error before any step ends
- **WHEN** the run ends
- **THEN** `usage` is null

### Requirement: OE17 — The same content leaves the machine as today
Of the machine's content, the provider SHALL receive only the brief, the project instructions at the reviewed commit, the files the model reads and the output of permitted commands. The machine's rules, memory, skills and other checkouts SHALL NOT be sent, and no session SHALL be shared.

#### Scenario: What a request holds
- **GIVEN** markers in the reviewed project instructions, in the clone's uncommitted `AGENTS.md`, and in the user's global rules and skills
- **WHEN** a stand-in provider records the requests of a run that reads none of them
- **THEN** only the marker of the reviewed instructions is in them
