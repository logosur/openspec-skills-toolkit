## ADDED Requirements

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
