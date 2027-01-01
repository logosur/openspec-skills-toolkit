# fallback-runs Specification

## Purpose

TBD - created by archiving change kimi-fallback. Update Purpose after archive.

## Requirements

### Requirement: A run is queued with a worktree, a brief and a check

`fallback-mode run add --cwd DIR --brief-file FILE --check CMD [--label TEXT] [--now]` SHALL queue a run and print its
id. It SHALL refuse with exit 2: a `DIR` that is not a git worktree other than the main checkout; a branch named in
`protected_branches`; an empty brief; a project in `excluded_projects`; a second pending or running run on the same
worktree. The brief SHALL be copied into the run's folder under the state directory, never into the repository.

#### Scenario: Main checkout refused

- **GIVEN** `DIR` is a repository's main checkout
- **WHEN** `run add` runs
- **THEN** it exits 2 and nothing is queued

#### Scenario: Excluded project

- **GIVEN** `DIR` is a worktree of a project listed in `excluded_projects`
- **WHEN** `run add` runs
- **THEN** it exits 2 naming the exclusion

#### Scenario: Valid run

- **GIVEN** a worktree on a feature branch and a non-empty brief
- **WHEN** `run add` runs
- **THEN** it prints an id and `run list` shows it `pending`

### Requirement: Runs start detached, in order, within limits

Tick SHALL start pending runs only in `fallback` mode with `provider_ok` true, or at once for runs added with `--now`:
in queue order per project, one at a time per project, at most `runs.max_parallel` (default 2) machine-wide, each as a
transient user unit named `fallback-run-<id>`.

#### Scenario: Two projects, three runs

- **GIVEN** mode `fallback`, runs a1 and a2 of project A and b1 of project B, `max_parallel` 2
- **WHEN** tick runs
- **THEN** a1 and b1 start, and a2 starts only after a1 ends

#### Scenario: Anthropic mode

- **GIVEN** mode `anthropic` and a pending run without `--now`
- **WHEN** tick runs
- **THEN** it does not start and is cancelled (see "Pending runs end with the mode")

### Requirement: A run gets a preamble and a time limit

The unit SHALL run the launcher with `-p`, `--permission-mode bypassPermissions`, a timeout of `runs.timeout_min`
(default 240), and the brief prefixed by the run preamble: what a run may not do, commit and push only its own branch,
stop and report a decision that documents do not settle, end with `RESULT: done` or `RESULT: blocked <why>`.

#### Scenario: Prompt sent to the model

- **GIVEN** a fake launcher that records its standard input and a brief `do X`
- **WHEN** the run starts
- **THEN** the recorded input starts with the preamble and ends with `do X`

#### Scenario: Timeout

- **GIVEN** a timeout of 2 seconds (test override `FALLBACK_MODE_RUN_TIMEOUT_S`) and a fake launcher that sleeps 10
- **WHEN** the run starts
- **THEN** it ends `failed` with reason `timeout`

### Requirement: The check is run by the runner and the result is recorded

After the model exits, the runner SHALL run the check command in the worktree (through `heavy-job run` when `heavy-job
classify` says it is heavy and heavy-job exists) and write `result.json` with the model's exit code, the `RESULT` line,
the branch, the head before and after, the new commits, the check's exit code and the last 2,000 characters of output.
A run is `done` only when the model exited 0, the `RESULT` line says done and the check exited 0; otherwise `failed` or
`blocked`.

#### Scenario: Model says done, check fails

- **GIVEN** a fake launcher that prints `RESULT: done` and exits 0, and a check that exits 1
- **WHEN** the run ends
- **THEN** its outcome is `failed` with the check's exit code

#### Scenario: Provider refuses for credit

- **GIVEN** a fake launcher whose output matches the configured credit refusal pattern
- **WHEN** the run ends
- **THEN** the run goes back to `pending` with reason `credit_refused` (until `runs.max_attempts` is used up), the `credit_refused` provider latch is set, and the next pending run is not dispatched while the latch lasts

#### Scenario: Credit refusal after state went stale

- **GIVEN** a run that outlived its timer and stale fallback episode 9 with an active flag
- **WHEN** the runner records a provider credit refusal
- **THEN** it writes nothing (the state file is not rewritten), leaves the active flag untouched, sets no provider latch and does not revive episode 9

#### Scenario: Credit refusal of an older episode while a newer one is fresh

- **GIVEN** fresh fallback state of episode 10 with its active flag, and a run of episode 9 that the provider refused for credit
- **WHEN** the runner records the refusal
- **THEN** the runner, which carries no episode, records the refusal on whatever fresh state exists: the `credit_refused` provider latch is set on it, and its episode, active flag and other fields are unchanged

### Requirement: Runs can be waited on, read and stopped

`run wait ID [--timeout S]` SHALL return when the run ends (exit 0 done, 1 failed or blocked, 124 timeout) printing the
outcome; `run logs ID`, `run result ID [--json]`, `run list [--project DIR] [--json]` SHALL read only the state
directory; `run stop ID` SHALL stop the run's own unit by its unique name and mark it `stopped`; `run cancel ID` SHALL
drop a pending run.

#### Scenario: Wait with timeout

- **GIVEN** a running run
- **WHEN** `run wait ID --timeout 1` runs
- **THEN** it exits 124 and the run keeps running

### Requirement: Pending runs end with the mode

When the mode is `anthropic` and no forced fallback is in force, every tick of an enabled module SHALL cancel each
`pending` run that is not `immediate` with reason `mode_not_fallback`, through the same cancel path and run lock as
`run cancel`, and record one `run-cancelled` line per run in the flips log. Running runs SHALL finish and `immediate`
runs SHALL be left alone. Nothing SHALL be merged or deployed by the runner. The work of a cancelled run goes back to
the plan's sessions.

#### Scenario: Mode ends with a pending run

- **GIVEN** one running and one pending run of a project, and the mode flips to `anthropic`
- **WHEN** tick runs
- **THEN** the running one continues, the pending one is `cancelled` with reason `mode_not_fallback` and a result file

#### Scenario: Stale runs from an earlier episode

- **GIVEN** mode `anthropic` and several pending runs left from an earlier episode, with an immediate one among them
- **WHEN** the first tick after the module is installed runs
- **THEN** every ordinary one is `cancelled` and the immediate one is not

#### Scenario: Forced fallback keeps them

- **GIVEN** mode `anthropic` with a forced fallback in force and a pending run
- **WHEN** tick runs
- **THEN** the run is not cancelled

### Requirement: A run that did not start says why, and a credential problem is not retried

A run whose model exits with an error and leaves no commits SHALL end `failed` with reason `model_failed`, never
`check_failed` (the check of an empty tree says nothing about the model). When such a start is the CLI's login failure
("Not logged in", HTTP 401 or 403), the run SHALL end `blocked` with reason `credential`: waiting or retrying cannot
help. The first line of what the model printed, redacted and made printable, SHALL be kept as data (`model_error`) in the
run's metadata and result and shown by `run list`; the `FALLBACK_RUN` signal carries only the reason token.

The provider credential MAY be an env file: with `provider.auth.token_env` set, the line `NAME=value` (optional `export`,
optional quotes, comments and blank lines ignored) whose NAME is that variable gives the token; a file with one bare line
keeps working. No reason, log or message SHALL include the value. A refusal for credit MAY carry its reason as the CLI's
error text (an HTTP 429 "usage limit reached"): `credit_refusal_pattern.body_regex` is matched against the CLI's error
type or error text, and only inside an error object the CLI set itself.

#### Scenario: Not logged in

- **GIVEN** a run whose model prints "Not logged in" and exits 1 without commits
- **WHEN** it ends
- **THEN** it is `blocked credential`, no provider latch is set, and `run list` shows the first line as data

#### Scenario: Model failure with a failing check

- **GIVEN** a run whose model exits 1 without commits and whose check also fails
- **WHEN** it ends
- **THEN** its reason is `model_failed`

#### Scenario: Usage limit as a credit refusal

- **GIVEN** `credit_refusal_pattern` of `{"statuses": [402, 429], "body_regex": "usage limit reached"}` and a CLI error object
  with status 429 and that text
- **WHEN** the run ends
- **THEN** it goes back to the queue as `pending credit_refused` and an ordinary 429 does not

#### Scenario: Doctor

- **GIVEN** a base URL and no credential, or a token file with no line for `token_env`
- **WHEN** `fallback-mode doctor` runs
- **THEN** it warns, without revealing any content of the file
