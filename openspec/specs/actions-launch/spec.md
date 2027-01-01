# actions-launch Specification

## Purpose

TBD - created by archiving change enforce-actions-preflight. Update Purpose after archive.

## Requirements

### Requirement: Only the launcher starts a run

The gate SHALL deny every command it identifies as starting a GitHub Actions run, however it is wrapped, and SHALL let pass
what only reads, what only mentions a launch and what it cannot parse.

#### Scenario: A wrapped launch

- **WHEN** a session runs `gh workflow run`, `gh run rerun` or a dispatch or rerun API call through a wrapper, `bash -c`, a
  loop or a script file
- **THEN** the call is denied and the reason names the skill and the launcher

#### Scenario: A mention

- **WHEN** a command writes a document, prints, searches or commits a text that contains a launch
- **THEN** it passes

#### Scenario: The skill is not loaded

- **WHEN** a session or a subagent calls the launcher and its own transcript shows no successful load of the skill
- **THEN** the call is denied until it loads it

### Requirement: The exact commit is checked first

The launcher SHALL launch only the published tip of the ref, after the preflight passes with everything unchecked accepted with
a reason, and after a check of that commit that it ran itself or that passed in the cloud.

#### Scenario: Another code

- **WHEN** a check would run here and the checkout is another commit, or has unsaved or new files
- **THEN** nothing is launched

#### Scenario: A declared check

- **WHEN** the project declares a command for the workflow
- **THEN** that command is the check and `--check` cannot replace it

#### Scenario: A heavy or cloud check

- **WHEN** the check is heavy, or is a suite the project declares for the cloud
- **THEN** it goes through `heavy-job`, or the launcher asks for a cloud run and accepts one that passed on the same commit or
  content

#### Scenario: Only a runner can check it

- **WHEN** the project declares the workflow `runner_only`
- **THEN** it launches without a command only if the owner approved that entry, and the static checks still run

### Requirement: Retries stop

The launcher SHALL count the failed runs in a row of the workflow on the branch and refuse when the history cannot be read.

#### Scenario: One failure

- **WHEN** the last run failed on the same commit
- **THEN** it is refused, except once with a line of its log that shows a network or runner error

#### Scenario: Two failures

- **WHEN** the last two runs failed
- **THEN** it needs a commit that has not failed and a diagnosis whose evidence is literally in the log

#### Scenario: Three failures or more in a supervised project

- **WHEN** the last three runs or more failed and somebody holds the project's supervisor lock
- **THEN** only that session launches again, with a commit that has not failed and a diagnosis of the last failure, which is
  logged with the attempt; any other session is told to report it to the supervisor

#### Scenario: Three failures or more with no supervisor

- **WHEN** nobody supervises the project
- **THEN** any session may do the same once 12 hours have passed since the last failure, and none before

#### Scenario: Who supervises cannot be known

- **WHEN** the locks or the time of the last failure cannot be read
- **THEN** it is refused

### Requirement: Off until the machine turns it on

The gate, and the check before an iOS build, SHALL do nothing unless the config piece says `enabled: true` and the preflight
tool is installed.

#### Scenario: A fresh install

- **WHEN** the toolkit is installed with no override, or the preflight tool is missing
- **THEN** a direct launch passes without a message

### Requirement: Refusals are visible

The launcher SHALL print and log why it refused, and `doctor` SHALL name what is missing on the machine.

#### Scenario: A refusal

- **WHEN** a launch is refused
- **THEN** the reason is on stderr and in the log that `actions-launch log` shows
