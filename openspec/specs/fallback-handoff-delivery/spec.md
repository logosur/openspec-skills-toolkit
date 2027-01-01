# fallback-handoff-delivery Specification

## Purpose

TBD - created by archiving change fallback-handoff-delivery. Update Purpose after archive.

## Requirements

### Requirement: R1 — A watcher signal in a task notice's output file opens the hand-off turn
During an episode, the fallback gate SHALL treat a `<task-notification>` whose `<output-file>` is this session's own
output file and whose last 8 KiB hold a line starting with a watcher signal of the current episode exactly as a prompt
carrying that signal in its text: admitted once per signal, with the turn's budget set to zero. Any other file SHALL
give no signal, and the notice SHALL be held. The text signal SHALL keep working. Which files count is in design D1.

#### Scenario: The episode's first signal wakes the supervisor
- **GIVEN** episode 7, a supervisor session that has spent its turn's budget, and its watcher's output file ending in
  `FALLBACK 7 five_hour=0% seven_day=80% paid=off extra=0%`, a blank line and `[exited with code 0]`
- **WHEN** the app sends the session a `<task-notification>` that names that file and carries no output
- **THEN** the gate prints nothing (the prompt passes), the session's budget is 0, and nothing is added to the held
  journal
- **AND** the same notice a second time is held

#### Scenario: Run and end signals arrive the same way
- **GIVEN** a finished run of episode 7
- **WHEN** notices name output files ending in `FALLBACK_RUN <id> pending credit_refused`, then `FALLBACK_RUN <id>
  done`, then `FALLBACK_END 7 …`
- **THEN** each passes once and is held when repeated; `FALLBACK_RUN <id> still-running` is held

#### Scenario: A file that is not the session's own is no signal
- **WHEN** the named file belongs to another session's folder, is outside a tasks folder, is a link, a FIFO, a missing
  file, a relative or dotted path, carries the signal of another episode, only mentions the signal inside another
  line, or has it above its last 8 KiB
- **THEN** the notice is held

### Requirement: R2 — The CLI receives the credential under a variable it reads, and nothing else sees it
The launcher SHALL read the credential from `provider.auth.token_file` by the line `provider.auth.token_env` names, and
SHALL place it in the CLI's environment only, under `token_env` when that is `ANTHROPIC_AUTH_TOKEN` or
`ANTHROPIC_API_KEY`, and under `ANTHROPIC_AUTH_TOKEN` otherwise. The line's own name SHALL NOT be set. Every hook
command SHALL unset every name the credential can have. No log or run file SHALL keep its value.

#### Scenario: Another tool's env file
- **GIVEN** a token file with `OTHER_TOOL_URL=…` and `export OTHER_TOOL_API_KEY="<value>"`, and `token_env`
  `OTHER_TOOL_API_KEY`
- **WHEN** the launcher starts the CLI
- **THEN** the CLI's environment has `ANTHROPIC_AUTH_TOKEN=<value>` and `ANTHROPIC_API_KEY` empty, no
  `OTHER_TOOL_API_KEY`, and no other variable holding the value
- **AND** the gate's and the authorship hook's commands, run with that environment, start without the value
- **AND** without the unset of `ANTHROPIC_AUTH_TOKEN` the same hook would receive it (the detector)

#### Scenario: A name the CLI reads is kept
- **WHEN** `token_env` is `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_API_KEY`
- **THEN** the CLI gets the value under that name and the other one stays empty

### Requirement: R3 — A refused credential is reported until a run signs in
When a run ends `blocked credential`, the module SHALL record the run and the time of the first refusal. While the
record exists, `status` SHALL NOT say `provider ok` and SHALL name the run and the time, and `doctor` SHALL fail on it.
`doctor` SHALL also name the variable the CLI receives, failing if the CLI does not read it. The first run whose CLI
exits 0 SHALL remove the record.

#### Scenario: Status after a refused run
- **GIVEN** an episode whose provider answers its health URL
- **WHEN** a run ends `blocked credential`
- **THEN** `status` names the run and the time and does not say `provider ok`, and `doctor` prints a `FAIL` line for it
- **WHEN** a later run ends `done`
- **THEN** `status` says `provider ok` again and `doctor` has no such line

### Requirement: R4 — The owner is told once per episode
The first run that ends `blocked credential` in an episode SHALL send the notice "Reserve provider rejected the
credential" through the module's notifier; later ones in the same episode SHALL NOT.

#### Scenario: Two refused runs, one notice
- **WHEN** two runs of one episode end `blocked credential`
- **THEN** one notice is sent, and the record names the second run with the time of the first
