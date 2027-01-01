# fallback-launcher Specification

## Purpose

TBD - created by archiving change kimi-fallback. Update Purpose after archive.

## Requirements

### Requirement: The launcher takes the provider and model from config

`claude-fallback [claude args…]` SHALL run the Claude Code CLI with `ANTHROPIC_BASE_URL` set to config
`provider.base_url`, `ANTHROPIC_AUTH_TOKEN` to `provider.auth_token`, an empty `ANTHROPIC_API_KEY`, and config
`provider.model` as `--model` and as every tier and subagent model variable that today's launcher sets. With no model
configured it SHALL exit 3 and start nothing.

#### Scenario: Configured model on every tier

- **GIVEN** config model `m:cloud` and a fake CLI (`FALLBACK_CLAUDE_BIN`) that prints its argv and environment
- **WHEN** `claude-fallback -p hi` runs
- **THEN** the argv has `--model m:cloud` and the tier, small-fast and subagent variables all equal `m:cloud`

#### Scenario: No model

- **GIVEN** config with an empty model
- **WHEN** `claude-fallback -p hi` runs
- **THEN** it exits 3 and the fake CLI was not started

### Requirement: The launcher runs unattended and wakes the provider

The launcher SHALL turn off claude.ai MCP servers, non-essential traffic, error reporting and attribution headers as
today's launcher does, and pass `--settings` with `{"tui":"default"}` plus the mandatory sandbox settings below so no
first-run question appears. When the provider does not answer its health URL, it SHALL try to start the configured user
service once before starting the CLI.

#### Scenario: Provider asleep

- **GIVEN** a health URL that refuses connections and a stub `systemctl` that records its calls
- **WHEN** `claude-fallback -p hi` runs with the fake CLI
- **THEN** the stub was asked once to start the configured service, and the fake CLI received the `--settings` value

### Requirement: Bash filesystem and network are contained

The launcher SHALL require `sandbox.enabled`, `failIfUnavailable` and `allowUnsandboxedCommands: false`. Bash writes
SHALL be limited to the working directory and a private `TMPDIR`; reads SHALL deny `sandbox.deny_read` and
`other_checkouts`; network SHALL be limited to provider hosts and `sandbox.network_allowed_domains`.

#### Scenario: Restricted Bash

- **GIVEN** a working directory, a private temporary directory, denied stores and a loopback provider
- **WHEN** the launcher builds its CLI settings
- **THEN** only those two directories are write grants, every denied store is in `filesystem.denyRead`, and only the
  provider host and port are in `network.allowedDomains`

### Requirement: The launcher never runs unsandboxed

The launcher SHALL probe bubblewrap and socat before provider work. A missing dependency or failed probe SHALL exit 3
without starting the CLI and record a reason shown by status. Caller `--settings` arguments SHALL be removed so they
cannot weaken the sandbox. A real-CLI test SHALL skip with a reason when a required executable is absent.

#### Scenario: Sandbox unavailable

- **GIVEN** bubblewrap is absent or its startup probe fails
- **WHEN** the launcher is invoked
- **THEN** it exits 3, the fake CLI is not started, and status names the sandbox failure

#### Scenario: Caller tries to disable the sandbox

- **GIVEN** a caller `--settings` value with `sandbox.enabled: false`
- **WHEN** the launcher runs the CLI
- **THEN** the CLI receives exactly one settings argument, with the sandbox still enabled and required

### Requirement: The launcher starts from an allow-listed environment

The launcher SHALL pass to the CLI only the variables named in config `env_keep` (patterns allowed) plus those it sets.
In particular `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_MESSAGING_TOKEN`, `CLAUDE_CODE_ACCOUNT_UUID`,
`CLAUDE_CODE_ORGANIZATION_UUID`, `CLAUDE_CODE_ENTRYPOINT` and any `*_TOKEN`, `*_KEY`, `*_SECRET` or `*_PASSWORD`
variable not set by the launcher itself SHALL NOT reach it, even when an `env_keep` wildcard matches. It SHALL export
the marker `CLAUDE_FALLBACK_RUN=1`.

#### Scenario: Sensitive name matches an allowed wildcard

- **GIVEN** `XDG_SESSION_TOKEN` and `FALLBACK_MODE_API_KEY` in the caller environment
- **WHEN** the launcher starts the fake CLI
- **THEN** neither reaches it, while non-sensitive variables matching the same wildcards do

#### Scenario: Started from a desktop session's shell

- **GIVEN** an environment with an OAuth token, a messaging token, account and organisation ids and the desktop
  entrypoint
- **WHEN** the launcher starts the fake CLI
- **THEN** none of them is in the fake CLI's environment and `CLAUDE_FALLBACK_RUN=1` is

### Requirement: The claude.ai login never reaches the provider

With a credentials file holding an OAuth token in the HOME the CLI uses, every request the CLI sends to the provider URL
SHALL carry only the configured placeholder as authorisation. This SHALL be tested against a local header-logging stub
with the real CLI; the test SHALL be skipped, saying so, when the real CLI is absent.

#### Scenario: Header-logging stub

- **GIVEN** a temporary HOME with a fake credentials file whose token is a known synthetic string, and config
  `provider.base_url` pointing at a stub on `127.0.0.1` with an OS-chosen port that records request headers
- **WHEN** `claude-fallback -p hi` runs against the stub
- **THEN** no recorded header contains the synthetic token, and the authorisation header holds only the placeholder

### Requirement: Secret paths are denied to the CLI

The launcher SHALL pass config `deny_tools` as `--disallowedTools`, adding to any list the caller passes.

#### Scenario: Caller adds its own deny list

- **GIVEN** `deny_tools` `["Read(**/.env*)"]` and a caller passing `--disallowedTools Bash(rm:*)`
- **WHEN** the launcher runs the fake CLI
- **THEN** the CLI receives both patterns

### Requirement: Opt-in for other callers

`claude-fallback --if-fallback [args…]` SHALL run the fallback launcher when the machine's mode is `fallback` (as a hook
reads it) and the plain CLI found in `PATH` otherwise, with the same arguments.

#### Scenario: Anthropic mode

- **GIVEN** mode `anthropic`
- **WHEN** `claude-fallback --if-fallback -p hi` runs
- **THEN** the plain CLI is executed with `-p hi` and the environment is unchanged

### Requirement: The desktop provider script is configurable and never automatic

`claude-desktop-provider ollama|anthropic|status` SHALL keep today's behaviour (writes the app's mode only while the app
is closed; otherwise a detached helper waits up to 15 minutes for the developer to quit it, applies and reopens it; it
never closes or kills the app) with the app binary, config files and profile folder taken from config `desktop`. No
other piece of the module SHALL execute it.

#### Scenario: No piece runs it

- **WHEN** the module's tests scan the code of `fallback-mode`, `fallback-gate` and the run runner
- **THEN** none of them executes `claude-desktop-provider`

#### Scenario: Status with the app closed

- **GIVEN** config pointing at a temporary app config in third-party mode and no app process
- **WHEN** `claude-desktop-provider status` runs
- **THEN** it reports the third-party mode and that the app is not open, and changes nothing
