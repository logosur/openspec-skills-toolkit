# Spec Delta — reserve-provider-relay

## Purpose

Defines how the machine learns that the plan is near its limit and reacts: the reserve mode is entered at a threshold
per window, paid extra usage is reported and never obeyed, the reserve provider is any Anthropic-compatible endpoint
whose credential is read from a file, a provider may have no health URL and no service, work waits when the reserve
quota is exhausted, and a gate stops delegation while letting verification through. Detector: `fallback-mode tick`.
Gate: the hook `fallback-gate`. Everything here is opt-in: without the module installed, or with it disabled, no
piece behaves differently (design D1).

## ADDED Requirements

### Requirement: The reserve mode is entered at a threshold per window
The detector SHALL enter the reserve mode when the live utilization of either counted window (`five_hour`,
`seven_day`) reaches the threshold of that window: `threshold_pct_by_window[window]`, else `threshold_pct`. Both
SHALL default to 90. The mode SHALL end as today: when every counted window stays `exit_margin_pct` points below its
own threshold for `min_dwell_s`.

#### Scenario: The weekly window alone
- **GIVEN** thresholds of 90 and a trusted reading of 62 % for `five_hour` and 91 % for `seven_day`
- **WHEN** the detector decides
- **THEN** the mode is `fallback` and the reason names `seven_day`

#### Scenario: Different thresholds
- **GIVEN** `threshold_pct_by_window` of `{"five_hour": 80, "seven_day": 95}` and a reading of 84 % and 70 %
- **WHEN** the detector decides
- **THEN** the mode is `fallback` and the reason names `five_hour`; with 79 % and 94 % it is `anthropic`

#### Scenario: An older override with one number
- **GIVEN** a machine configuration that sets `threshold_pct` to 70 and no map
- **WHEN** the detector decides with a reading of 72 % and 50 %
- **THEN** both windows use 70 and the mode is `fallback`

#### Scenario: The shipped default
- **GIVEN** an empty configuration piece
- **WHEN** the settings are loaded
- **THEN** the threshold is 90 for both windows

#### Scenario: Exit
- **GIVEN** thresholds of 90 and an episode open
- **WHEN** both windows read 79 % or less for `min_dwell_s`
- **THEN** the mode returns to `anthropic`

### Requirement: Paid extra usage never delays the reserve mode and is never hidden
The detector SHALL NOT let an enabled extra usage, capped or not, keep the mode off when a window is at its threshold.
The state SHALL keep what the trusted reading says of extra usage (`enabled`, `limit_reached`, `utilization`,
`monthly_limit`), each `null` when the answer has no such field. `fallback-mode status`, the flip notice, the gate's
notice and the context added to a typed prompt SHALL say, when extra usage is enabled, that every turn of a session on
the plan is billed, with the figures as the answer gives them; when the reading carries no extra-usage block they
SHALL say that it is unknown, never that it is off. The toolkit SHALL compute no price from them.

#### Scenario: A capped extra usage does not keep the mode off
- **GIVEN** a reading with `seven_day` at 93 % and an extra usage that is enabled, under its limit
- **WHEN** the detector decides
- **THEN** the mode is `fallback`

#### Scenario: The figures are shown as read
- **GIVEN** an open episode and a reading whose extra usage is enabled with `utilization` 40
- **WHEN** `fallback-mode status` runs
- **THEN** its line says that paid extra usage is on, that every turn of a session on the plan is billed, and that
  40 % of the extra budget is used

#### Scenario: A reading without the block says unknown
- **GIVEN** an open episode and a reading from a source that keeps no extra-usage block
- **WHEN** `fallback-mode status` runs
- **THEN** its line says that paid extra usage is unknown, and not that it is off

#### Scenario: Extra usage off
- **GIVEN** a reading whose extra usage is not enabled
- **WHEN** the gate prints its one-time notice
- **THEN** the notice says that paid extra usage is off

### Requirement: The state carries the reading for every other piece
The state file SHALL hold the live utilization of each counted window and the extra-usage summary, so that the gate,
`status` and the supervision watcher read them without a network call. A missing, corrupt or stale state SHALL read
as `anthropic`, as today.

#### Scenario: Hooks read the state only
- **GIVEN** an open episode
- **WHEN** the gate handles a call
- **THEN** it opens no network connection and runs no command that reads usage

### Requirement: The reserve provider is any Anthropic-compatible endpoint
The reserve provider SHALL be defined only by the private machine configuration: `provider.base_url`, `provider.model`
and `provider.model_small` (empty: the main model). The shipped defaults SHALL be empty for `base_url`, `health_url`
and `service`, and the module SHALL stay inert as shipped. The documentation of the repository SHALL name a provider
only as an example marked as such.

#### Scenario: A remote endpoint
- **GIVEN** the machine configuration sets `base_url` to an `https://` URL and a model
- **WHEN** a run starts
- **THEN** the child CLI receives that base URL and that model, and the sandbox allows network to its host and port

#### Scenario: No base URL
- **GIVEN** an enabled module with a model and an empty `base_url`
- **WHEN** `fallback-mode doctor` runs
- **THEN** it fails and says that no provider base URL is configured, and no run is started

#### Scenario: The small tier
- **GIVEN** `model_small` set and a run queued with `--tier small`
- **WHEN** the launcher starts it
- **THEN** the small-model variables of the child get `model_small` and the other tiers the main model; a run without
  `--tier` uses the main model on every tier

### Requirement: The credential is read from a file and never stored elsewhere
The launcher SHALL read the provider's credential from `provider.auth.token_file` when a run starts, under the
variable name `provider.auth.token_env`, and SHALL put it only in the environment of the child process. An endpoint
that needs no credential SHALL be configured with an empty `token_file`, and the child SHALL then receive no
credential variable. The
configuration SHALL hold no credential value: `provider.auth_token` SHALL NOT be read, and `doctor` SHALL say so when
a machine's piece still has it. The credential SHALL NOT appear in any command line the module starts, in the state,
in a run folder, in a log or in a notice; the module SHALL replace its value in every text it writes. The token file
SHALL be unreadable for the reserve process. The launcher SHALL refuse to start when the file is missing, empty or
longer than one line, without printing its content.

#### Scenario: The token is not in the configuration
- **GIVEN** a machine piece with `provider.auth_token` set to some value
- **WHEN** the settings are loaded and `doctor` runs
- **THEN** the loaded configuration has no credential value, the child does not receive that value, and `doctor`
  warns that the key is ignored and names `auth.token_file`

#### Scenario: The child gets the token from the file
- **GIVEN** a token file with one line and `token_env` set to `RESERVE_TOKEN`
- **WHEN** a fake CLI is started by the launcher and records its arguments and environment
- **THEN** its environment has the file's content under `RESERVE_TOKEN` and nothing under `ANTHROPIC_API_KEY`, and
  no argument contains that content

#### Scenario: A caller's token is not inherited
- **GIVEN** the launching process has a variable `RESERVE_TOKEN` in its environment and no token file is configured
- **WHEN** the launcher starts a run
- **THEN** the child's environment has no such variable and no credential variable, and its arguments carry none

#### Scenario: An error that echoes the credential
- **GIVEN** a provider error text that contains the credential
- **WHEN** the runner writes the run's log and result
- **THEN** neither contains the credential

#### Scenario: The reserve process cannot read the file back
- **GIVEN** a configured token file
- **WHEN** the sandbox settings of a run are built
- **THEN** the token file is in the read denials

#### Scenario: An empty file
- **GIVEN** a token file that exists and is empty
- **WHEN** the launcher starts
- **THEN** it exits with the launcher error code, prints a reason without the file's content and starts no CLI

#### Scenario: A world-readable file
- **GIVEN** a token file readable by other users
- **WHEN** `fallback-mode doctor` runs
- **THEN** it warns and names the permission, without printing the path's content

### Requirement: The health check and the service management are optional
The detector and the launcher SHALL probe `provider.health_url` only when it is set, and SHALL ask systemd to start
`provider.service` only when it is set. With no health URL the provider SHALL count as available and `doctor` SHALL
report the check as not configured instead of failing. A probe SHALL send no credential. The notice of a provider that
does not answer SHALL mention a start attempt only when a service is configured.

#### Scenario: A provider without health URL
- **GIVEN** an enabled module whose `health_url` and `service` are empty
- **WHEN** `fallback-mode doctor` and `fallback-mode tick` run
- **THEN** `doctor` passes with the health check reported as not configured, the tick runs no probe and no
  `systemctl`, and a pending run is dispatched

#### Scenario: A provider with health URL
- **GIVEN** `health_url` set to a URL that answers with a success status
- **WHEN** `fallback-mode tick` runs
- **THEN** the state records the provider as answering, as today

#### Scenario: A local service
- **GIVEN** `service` set and the health URL not answering
- **WHEN** the health check runs
- **THEN** the unit is started once, as today

### Requirement: A provider without a health URL is known by its failed runs
The runner SHALL count the consecutive runs that end with a provider or launcher error and no result line. When they
reach `runs.fail_streak` (default 3) the provider SHALL be latched as unavailable, no further run SHALL be dispatched
until `credit_retry_min` has passed, and one notice SHALL be sent. A run that ends in any other way SHALL reset the
count.

#### Scenario: Three runs in a row with a provider error
- **GIVEN** no health URL and `runs.fail_streak` 3
- **WHEN** three runs in a row end with a provider error and no result line
- **THEN** the state says the provider is unavailable, the notice is sent once, and the fourth pending run is not
  dispatched before the retry interval

#### Scenario: The provider answers again
- **GIVEN** the latch set and the retry interval passed
- **WHEN** the dispatcher releases one pending run and it ends `done`
- **THEN** the count starts from zero and the next pending run is dispatched at once

### Requirement: An exhausted reserve quota stops the work and nothing falls through
When a run is refused for lack of credit the runner SHALL put that run back in the queue with its attempt count
increased and the reason `credit_refused`, instead of ending it, until `runs.max_attempts` (default 5) is reached.
The provider SHALL then be latched for `credit_retry_min` (default 60): during it no run is dispatched. When it
passes, the dispatcher SHALL release exactly one pending run, the oldest, and nothing else. A refusal SHALL NOT change
the provider, its base URL, its models or the mode, and SHALL NOT start any session or subagent on a plan model for
that work. The module SHALL manage exactly one reserve provider.

#### Scenario: First refusal
- **GIVEN** a running run whose provider answers with the configured credit-refusal status
- **WHEN** the runner records it
- **THEN** the run is `pending` with `attempts` 1 and the reason `credit_refused`, the state says the provider is out
  of credit, one notice says that the work waits, and the other pending runs are not dispatched

#### Scenario: The work waits
- **GIVEN** the latch set and two more pending runs
- **WHEN** `fallback-mode tick` runs three times inside the retry interval
- **THEN** no run starts and the mode does not change

#### Scenario: One probe per interval
- **GIVEN** the latch set 61 minutes ago with `credit_retry_min` 60
- **WHEN** the dispatcher runs
- **THEN** it starts the oldest pending run only; refused again, that run is `pending` with `attempts` 2 and the
  latch starts again

#### Scenario: The quota is back
- **GIVEN** the released run ends `done`
- **WHEN** the dispatcher runs again
- **THEN** the latch is gone, a notice says the provider answers again and the next pending run starts

#### Scenario: Too many attempts
- **GIVEN** a run refused `runs.max_attempts` times
- **WHEN** the last refusal is recorded
- **THEN** the run ends `failed` with the reason `credit_refused` and stays so

#### Scenario: Nothing is moved to another provider
- **GIVEN** the latch set
- **WHEN** any command of the module runs
- **THEN** the base URL and the models in the state and in the child's environment are the configured ones, and no
  process is started with a different base URL

#### Scenario: The gate stays on
- **GIVEN** the latch set and a pending run
- **WHEN** a session calls `Agent`
- **THEN** the gate denies it and its reason says that the work waits for the reserve provider

### Requirement: A project excluded for privacy never queues a reserve run
A project that declares itself excluded, or that the machine's `excluded_projects` lists, SHALL NOT add a run, as
today; its work waits for the plan. The refusal of a delegation tool in such a project SHALL say that the work waits
for the plan and SHALL NOT tell the session to queue a run.

#### Scenario: An excluded project
- **GIVEN** an open episode and a project excluded for privacy
- **WHEN** a session of that project calls `Agent`, and then `fallback-mode run add`
- **THEN** the call is denied with a reason that says the work waits for the plan, and `run add` is refused with the
  exclusion message of today

### Requirement: Past the threshold the gate refuses delegation from the first call
While the reserve mode is on, the gate SHALL deny every call of `Agent`, `Task`, `start_session`, `spawn_task`,
`hand_off_to_session`, `advisor`, `SendMessage` and any tool whose name ends in `send_message`, in every session of
the machine, before any budget is counted. The list SHALL be `relay_denied_tools` in the configuration. The reason
SHALL give the command that queues a reserve run. The gate SHALL keep automated prompts held and shall let typed
prompts through with a notice, as today.

#### Scenario: A subagent
- **GIVEN** an open episode and a session that has made no call in the turn
- **WHEN** it calls `Agent` with a model
- **THEN** the gate denies it and the reason contains `fallback-mode run add`

#### Scenario: A message to another session
- **GIVEN** an open episode
- **WHEN** a session calls `SendMessage`
- **THEN** the gate denies it and the reason says that the other session's turn would run on the plan

#### Scenario: The advisor
- **GIVEN** an open episode
- **WHEN** the host submits an `advisor` call to the hook
- **THEN** the gate denies it; when the host does not submit it, nothing changes and the usage measurement keeps
  counting the excess

#### Scenario: What the developer types
- **GIVEN** an open episode
- **WHEN** the developer sends a prompt from the desktop application
- **THEN** the prompt passes with a context that states the paid-extra-usage status of the reading

#### Scenario: A merge in progress
- **GIVEN** an open episode and a checkout with a merge in progress
- **WHEN** the session calls `start_session`, then `Bash` with `git commit`
- **THEN** the first is denied and the second goes through

### Requirement: The gate lets the supervisor verify, integrate and keep its records within a budget per turn
Before the budget is spent the gate SHALL let through every tool that is not in the denied list: reading, git, the
project's checks and integration, `fallback-mode` and `supervisor-lock`. The budget SHALL be `handoff_max_calls`
(default 40) tool calls per session and turn, and every prompt the gate admits SHALL set it back to zero. Past it,
the gate SHALL let through only plain `fallback-mode` and `supervisor-lock` commands, the turn tools and
`stop_session`, as today.

#### Scenario: Integration during an episode
- **GIVEN** an open episode and a supervisor woken by the watcher's run signal
- **WHEN** it reads the result of a finished run, inspects its diff, runs its check and merges its branch
- **THEN** every one of those calls goes through

#### Scenario: The budget is per turn
- **GIVEN** a supervisor that used 30 calls of its budget in a turn
- **WHEN** the watcher's next signal starts a new turn in the same episode
- **THEN** the counter starts from zero again

#### Scenario: The budget is spent
- **GIVEN** a session that used its whole budget in the turn
- **WHEN** it calls `Read`, then `Bash` with `fallback-mode run list`, then `Bash` with `git status`
- **THEN** `Read` and `git status` are denied with a reason that says to end the turn, and the `fallback-mode` call
  goes through

#### Scenario: The developer's prompt renews it
- **GIVEN** a session whose budget is spent
- **WHEN** the developer types in it
- **THEN** the next turn starts with the full budget

### Requirement: The gate lets through one independent review per finished run
The gate SHALL allow a read-only subagent for the review of a finished run when its description carries
`[relay-review <run id>]` and its model is given, at most `relay_reviews_per_run` (default 1) times per run id and
episode. Any other `Agent` call SHALL be denied.

#### Scenario: The first review
- **GIVEN** an open episode and a finished run with id R
- **WHEN** the supervisor calls `Agent` with the description `[relay-review R] independent review of the diff`
- **THEN** the gate prints nothing

#### Scenario: A second review of the same run
- **GIVEN** the call above was allowed
- **WHEN** the supervisor calls `Agent` again with `[relay-review R]`
- **THEN** the gate denies it

#### Scenario: A review that is not marked
- **GIVEN** the same supervisor
- **WHEN** it calls `Agent` with the description `independent review of the diff of R` and no mark
- **THEN** the gate denies it

#### Scenario: The limit set to zero
- **GIVEN** `relay_reviews_per_run` 0
- **WHEN** the supervisor calls the marked review
- **THEN** the gate denies it and the reason says that reviews go to a reserve run on the small tier

### Requirement: The gate never breaks a session
The gate SHALL let a call through and log the error when its input, its configuration or its own code fails, and
SHALL do nothing when the state is missing, corrupt or stale, as today.

#### Scenario: Malformed input
- **WHEN** the hook receives `{not json`
- **THEN** it exits 0 and prints nothing

#### Scenario: No episode
- **GIVEN** no state file
- **WHEN** a session calls `Agent`
- **THEN** the hook prints nothing

### Requirement: A session stays on its own model and provider
No piece of the module or of the supervision SHALL change the model or the provider of a running session, and none
SHALL execute the script that switches the desktop application. A supervisor in an episode SHALL keep the model it
had.

#### Scenario: An episode starts
- **GIVEN** a supervisor session open
- **WHEN** the reserve mode is entered
- **THEN** the session's model is unchanged, and the script that switches the desktop application was not executed

### Requirement: The relay settings are configuration with generic defaults
The keys of this capability SHALL be read from the `fallback-mode` config piece with these defaults:
`threshold_pct_by_window` `{"five_hour": 90, "seven_day": 90}`, `threshold_pct` 90, `handoff_max_calls` 40,
`relay_denied_tools` the list of the requirement above, `relay_reviews_per_run` 1, `credit_retry_min` 60,
`runs.fail_streak` 3, `runs.max_attempts` 5, and empty `base_url`, `model_small`, `health_url`, `service`,
`auth.token_file` and `auth.token_env`. A value of the wrong shape SHALL keep its default. The shipped defaults
SHALL name no provider, no host, no person, no project and no price.

#### Scenario: A wrong shape
- **GIVEN** `threshold_pct_by_window` set to the text `ninety`
- **WHEN** the detector decides
- **THEN** both thresholds are 90

#### Scenario: The repository names no provider
- **WHEN** the privacy check and the catalog validation of the repository run
- **THEN** they pass, and a provider name appears only where the text marks it as an example
