# fallback-safety Specification

## Purpose

TBD - created by archiving change kimi-fallback. Update Purpose after archive.

## Requirements

### Requirement: Kimi processes do not read secrets

In a process with `CLAUDE_FALLBACK_RUN=1`, the `PreToolUse` branch of `fallback-gate` SHALL deny `Read`, `Grep`,
`Glob` and `Bash` calls whose path or command matches a pattern of `deny_tools` or `secret_patterns` (config), and any
`Bash` call of the test-account store. The rule text SHALL say this is best effort by pattern, not a boundary.

#### Scenario: Reading an env file

- **GIVEN** a Kimi process and `Read` of `app/.env.local`
- **WHEN** the hook runs
- **THEN** it denies

#### Scenario: Test account store

- **GIVEN** a Kimi process and `Bash` running the test-account script with `exec`
- **WHEN** the hook runs
- **THEN** it denies

### Requirement: Kimi processes do not integrate, deploy or answer for the developer

In a process with `CLAUDE_FALLBACK_RUN=1`, the gate SHALL deny `git push` whose destination is a branch in
`protected_branches`, `git merge` or `git rebase` while the current branch is protected, any command matching
`deploy_patterns`, every `ask-queue` invocation and every direct read or write of the question queue's storage,
`project-pause pause|resume` and `heavy-job priority`. A push of the run's own
branch SHALL pass.

#### Scenario: Push to main

- **GIVEN** a Kimi process and `git push origin HEAD:main`
- **WHEN** the hook runs
- **THEN** it denies

#### Scenario: Push of its own branch

- **GIVEN** a Kimi process on branch `feature/x` and `git push -u origin feature/x`
- **WHEN** the hook runs
- **THEN** it prints nothing

#### Scenario: Deploy pattern

- **GIVEN** `deploy_patterns` `["make deploy"]` and a Kimi process running `make deploy`
- **WHEN** the hook runs
- **THEN** it denies

### Requirement: Command denials use tokenized shell words

For fallback processes, the gate SHALL tokenize shell commands before matching command names and arguments. Quoting or
repeated whitespace SHALL NOT bypass denials. Inline source of `python3 -c`, `sh -c`, `bash -c`, `perl -e` and `node -e`
SHALL be checked for question-queue storage paths. A command the tokenizer cannot understand SHALL be denied.

#### Scenario: Quoted protected command

- **GIVEN** a fallback process and `"ask-queue" list` or `make   deploy`
- **WHEN** the hook runs
- **THEN** it denies exactly as for the unquoted, normally spaced form

#### Scenario: Interpreter reads queue storage

- **GIVEN** a fallback process and `python3 -c` source that opens the configured queue file
- **WHEN** the hook runs
- **THEN** it denies the call even though the path is embedded in source rather than a standalone shell word

### Requirement: Git cannot redirect or implicitly broaden an operation

The gate SHALL deny fallback-process Git `switch`, `checkout`, `worktree`, `-c`, `--git-dir`, `--work-tree` and `GIT_*`
assignments. Every allowed push SHALL name an explicit refspec; configured push defaults or remote refspecs SHALL NOT be
assumed to affect only the current branch.

#### Scenario: Switch before integration

- **GIVEN** a feature checkout and `git switch main && git merge feature/x`
- **WHEN** the hook runs
- **THEN** it denies before evaluating the merge against the old branch

#### Scenario: Push default configured

- **GIVEN** a feature checkout and `git -c push.default=matching push origin`
- **WHEN** the hook runs
- **THEN** it denies; `git push origin feature/x` remains allowed

### Requirement: The gate fails open and never breaks a session

Any exception, malformed input, missing or corrupt config or state SHALL let the call through with no output and a
line in the gate's error log; the gate SHALL use no network and no subprocess other than reading git's current branch
for the protected-branch test.

#### Scenario: Broken config

- **GIVEN** a config file with invalid JSON and mode `fallback`
- **WHEN** the hook receives an `Agent` call
- **THEN** it uses the defaults and still decides; with an unreadable state it prints nothing

### Requirement: Privacy exclusions and credit

Projects in `excluded_projects` SHALL never get a run. Shipped defaults SHALL contain no machine path, model id,
project name or host other than loopback; machine values SHALL come from the override's config. The provider's credit
SHALL never be topped up by any piece.

#### Scenario: Shipped config

- **WHEN** the repository's privacy check runs on `global/config/fallback-mode.json`
- **THEN** it passes, `enabled` is false and `model` is empty

### Requirement: Projects that stay on the plan

The machine's `plan_projects` (a list of directory names or real paths of main checkouts; `[]` as shipped) SHALL name the
projects that behave as if no episode were active: the `fallback-gate` hook lets their sessions through, the
supervisor's watcher emits no `FALLBACK` signal and holds no wake for them, `session-nudge` and `routines` keep sending
to their sessions and running their routines on the plan, `handoff-guard` keeps its Stop decisions, `cloud-tests` keeps
using the cloud, and held reports are not held. A linked worktree SHALL resolve to its main checkout. The key is read
from the machine's config piece only, so a project cannot grant itself the plan. `excluded_projects` keeps its meaning
and any doubt in resolving a project SHALL leave the ordinary episode behaviour.

#### Scenario: A session of a plan project during an episode

- **GIVEN** an episode, and `plan_projects` naming a project
- **WHEN** a session of that project, or of one of its worktrees, calls `Agent`, and a session of another project does
- **THEN** the first call is allowed and the second is refused
