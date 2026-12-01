## ADDED Requirements

### Requirement: Mode is decided from trusted usage readings with a threshold

`fallback-mode tick` SHALL set the mode to `fallback` when a trusted reading at most 600 seconds old shows any window
named in config `windows` (default `five_hour`, `seven_day`) with `utilization >= threshold_pct` (default 85) and a
`resets_at` in the future, or when a refused turn of the app's account counts under "A refusal counts only with evidence that it still holds".

#### Scenario: Five-hour window crosses the threshold

- **GIVEN** mode `anthropic`, a trusted reading with `five_hour.utilization` 86 resetting in 2 hours and `seven_day` 40
- **WHEN** `fallback-mode tick` runs
- **THEN** the state file says `fallback`, episode incremented, reason `five_hour` 86 with its `resets_at`

#### Scenario: Below the threshold

- **GIVEN** mode `anthropic` and a trusted reading with both windows at 84
- **WHEN** tick runs
- **THEN** the mode stays `anthropic`

#### Scenario: Model-scoped window is not counted by default

- **GIVEN** a reading with `five_hour` 30, `seven_day` 50 and a model-scoped weekly window at 95
- **WHEN** tick runs with default config
- **THEN** the mode stays `anthropic`

### Requirement: Readings come from the shared cache and are trusted only for the app's account

Usage SHALL be read only through `account-switch`'s `usage()` and its shared cache, loaded as a module from a path that
`FALLBACK_MODE_ACCOUNT_SWITCH` can override. A reading SHALL be trusted only when the app's organisation recorded by
`account-switch` equals the CLI's organisation. Without `account-switch` the mode SHALL stay `anthropic`.

#### Scenario: Accounts module missing

- **GIVEN** no `account-switch` script at the configured path
- **WHEN** tick runs
- **THEN** the mode stays `anthropic` and `status` says the accounts module is missing

#### Scenario: Organisations differ

- **GIVEN** the app's organisation differs from the CLI's and the reading shows `five_hour` 99
- **WHEN** tick runs
- **THEN** the mode stays `anthropic` and `status` says usage is not measurable below 100 %

#### Scenario: Refused turn enters at once

- **GIVEN** organisations differ and a desktop transcript has a `usage_limit_reached` refusal whose reset is ahead
- **WHEN** tick runs
- **THEN** the mode is `fallback` with reason `refusal`

### Requirement: Extra usage counts only when enabled and capped

When `extra_usage.is_enabled` is true, `spend_limit_reached` is false and `monthly_limit` is a positive number, a window
over the threshold SHALL enter `fallback` only if `extra_usage.utilization >= threshold_pct` too. Extra usage that is
enabled without a positive `monthly_limit`, or disabled, SHALL be ignored.

#### Scenario: Capped extra usage with room

- **GIVEN** `five_hour` 100 and extra usage enabled, capped, at 40 %
- **WHEN** tick runs
- **THEN** the mode stays `anthropic`

#### Scenario: Capped extra usage nearly spent

- **GIVEN** `five_hour` 100 and extra usage enabled, capped, at 90 %
- **WHEN** tick runs
- **THEN** the mode is `fallback`

#### Scenario: Disabled extra usage

- **GIVEN** `seven_day` 85 and extra usage disabled at 95 %
- **WHEN** tick runs
- **THEN** the mode is `fallback`

### Requirement: Hysteresis and switching back

From `fallback`, tick SHALL return to `anthropic` only when a trusted reading at most 600 seconds old shows every counted
window below `threshold_pct - exit_margin_pct` (default margin 10), no refusal is still in force, and at least
`min_dwell_s` (default 600) have passed since entering. An unknown or untrusted reading SHALL never change the mode.

#### Scenario: Window resets

- **GIVEN** mode `fallback` for 3 hours with reason `five_hour`, and a new reading with `five_hour` 2 and `seven_day` 60
- **WHEN** tick runs
- **THEN** the mode is `anthropic` and a notice is sent

#### Scenario: Noise just under the threshold

- **GIVEN** mode `fallback` and a reading with `five_hour` 80
- **WHEN** tick runs
- **THEN** the mode stays `fallback`

#### Scenario: Too soon after entering

- **GIVEN** mode `fallback` entered 5 minutes ago and a reading with both windows at 10
- **WHEN** tick runs
- **THEN** the mode stays `fallback`

#### Scenario: Endpoint fails

- **GIVEN** mode `fallback` and `usage()` returns nothing
- **WHEN** tick runs
- **THEN** the mode stays `fallback` and `status` shows the reading as unknown since the last good one

#### Scenario: Account switch to an account with credit

- **GIVEN** mode `fallback`, then the CLI token changes and the new account's trusted reading shows both windows at 5,
  more than `min_dwell_s` after entering
- **WHEN** `fallback-mode tick --fresh` runs
- **THEN** the mode is `anthropic`

### Requirement: A refusal counts only with evidence that it still holds

The reader SHALL pass the newest refused desktop-app turn of the lookback window to the decision only while its reset
is ahead, no later desktop-app turn answered (a real model, no `apiError`), it postdates the last account switch
account-switch recorded, and it has stayed unanswered for `refusal_grace_s` (default 300). It SHALL read only
transcripts modified since the refusal, and their last 256 KB.

#### Scenario: A refusal followed by an answered turn

- **GIVEN** a desktop-app turn refused with its reset ahead, and a later desktop-app turn with a real model and no error
- **WHEN** tick runs in mode `anthropic`
- **THEN** the mode stays `anthropic` and the reading says the refusal was answered

#### Scenario: A refusal inside the grace

- **GIVEN** a refused turn 100 seconds old, its reset ahead, nothing after it, and `refusal_grace_s` 300
- **WHEN** tick runs
- **THEN** the mode stays `anthropic`
- **AND** a tick 200 seconds later enters `fallback` with reason `refusal`

#### Scenario: A refusal older than the last account switch

- **GIVEN** a refused turn with its reset ahead and an account-switch state whose `since` is later than the turn
- **WHEN** tick runs
- **THEN** the mode stays `anthropic`

#### Scenario: Turns that are not answers

- **GIVEN** a refused turn and, after it, only turns that are synthetic, carry an `apiError` or come from another
  entrypoint
- **WHEN** tick runs after the grace
- **THEN** the refusal counts

### Requirement: An episode a refusal started can end without a trusted reading

In `fallback` with reason `refusal`, tick SHALL return to `anthropic` with reason `refusal_cleared` when no refusal
counts any more and no trusted reading puts a counted window at or over `threshold_pct`, once `min_dwell_s` have passed
since entering. When an answered desktop turn followed the refusal, it SHALL leave at once, as a new account does. A
trusted reading under the ordinary exit rule still ends the episode as before, and episodes started by a window keep
the ordinary rule only.

#### Scenario: An answered turn after the refusal

- **GIVEN** mode `fallback` entered 30 seconds ago with reason `refusal`, an untrusted reading, and an answered turn after the refusal
- **WHEN** tick runs
- **THEN** the mode is `anthropic` with reason `refusal_cleared`

#### Scenario: The reset passes with no answer

- **GIVEN** mode `fallback` with reason `refusal`, an untrusted reading and a refusal whose reset has passed
- **WHEN** tick runs before `min_dwell_s` have passed
- **THEN** the mode stays `fallback`
- **AND** the first tick after `min_dwell_s` leaves with reason `refusal_cleared`

#### Scenario: A trusted reading over the threshold

- **GIVEN** mode `fallback` with reason `refusal`, the refusal cleared, and a trusted reading with `five_hour` at 90
- **WHEN** tick runs
- **THEN** the mode stays `fallback`

#### Scenario: A window episode is unchanged

- **GIVEN** mode `fallback` with reason `five_hour` and an untrusted reading
- **WHEN** tick runs
- **THEN** the mode stays `fallback`

### Requirement: A new account skips the dwell

The state SHALL keep the usage cache key of the account whose reading entered `fallback` (the hash `account-switch`
uses, never the token). A trusted reading under a different key SHALL be allowed to end `fallback` without waiting for
`min_dwell_s`.

#### Scenario: Switch five minutes into an episode

- **GIVEN** mode `fallback` entered 5 minutes ago under key K1, and a trusted reading under key K2 with both windows at 5
- **WHEN** `fallback-mode tick --fresh` runs
- **THEN** the mode is `anthropic`

#### Scenario: Same account, too soon

- **GIVEN** mode `fallback` entered 5 minutes ago under key K1 and a reading under K1 with both windows at 5
- **WHEN** tick runs
- **THEN** the mode stays `fallback`

### Requirement: One state file, read by hooks without network

Tick SHALL write `state.json` atomically under the state directory (`FALLBACK_MODE_HOME` overrides it) with `mode`,
`episode`, `since`, `reason`, `entered_key`, `reading_at`, `trusted`, `provider_ok`, `forced` and `written_at`, and
SHALL keep a flag file `active` present exactly while the mode is `fallback` or forced. A reader SHALL treat a state
whose `written_at` is older than `state_max_age_s` (default 600), or that is missing or corrupt, as `anthropic`.

#### Scenario: Timer stopped

- **GIVEN** a state `fallback` written 20 minutes ago
- **WHEN** a hook reads the mode
- **THEN** it gets `anthropic`, and `fallback-mode doctor` exits 1 naming the stale state

#### Scenario: Corrupt state

- **GIVEN** a state file with invalid JSON
- **WHEN** `fallback-mode status` runs
- **THEN** it prints mode `anthropic` with the reason and exits 0

### Requirement: State writers discard stale state

Every writer that builds on stored state SHALL first treat stale, missing or corrupt state as absent. A write SHALL NOT
give an old episode a fresh timestamp or preserve its active flag. New run metadata SHALL use episode 0 when no fresh
state exists.

#### Scenario: Unknown reading after a stale episode

- **GIVEN** stale fallback state for episode 9 and no current usage reading
- **WHEN** tick writes the state
- **THEN** the new state is anthropic episode 0 and the active flag is absent

### Requirement: Provider health is checked without spending tokens

Each tick in `fallback` mode, or with runs queued, SHALL probe the provider's health URL from config; when it does not
answer, tick SHALL try to start the configured user service once and probe again. The result SHALL be stored as
`provider_ok`; a change to false SHALL send one notice per episode.

#### Scenario: Provider down

- **GIVEN** mode `fallback` and a provider URL that refuses connections
- **WHEN** tick runs twice
- **THEN** `provider_ok` is false, one notice was sent, and runs stay queued

### Requirement: Notices at each flip

Each change of mode SHALL send a desktop notice through `routines notify` when that piece exists, else `notify-send`,
and append a line to `flips.log`. The entering notice SHALL say that automatic work moved to the fallback model, what
stays on the plan, and that the desktop app can be moved with `claude-desktop-provider` if the developer wants; it
SHALL ask nothing.

#### Scenario: Notifier missing

- **GIVEN** neither `routines` nor `notify-send` is available
- **WHEN** the mode flips
- **THEN** the flip still happens and `flips.log` gets its line

### Requirement: Disabled module does nothing

With config `enabled` false (the shipped default) or no `model` configured, tick SHALL write a state `anthropic` with
reason `disabled` and touch nothing else.

#### Scenario: Shipped defaults

- **GIVEN** the shipped config
- **WHEN** tick runs
- **THEN** the state says `anthropic`, reason `disabled`, and no notice is sent

### Requirement: Forcing for the live check expires

`fallback-mode force on --for DURATION [--session ID]` SHALL set a forced `fallback` that ends by itself after
`DURATION` (at most 30 minutes); with `--session` the gates SHALL act only for that session and routines,
`session-nudge` and `cloud-tests` SHALL ignore the forced mode. `force off` SHALL end it at once.

#### Scenario: Forced mode expires

- **GIVEN** `force on --for 5m --session S`
- **WHEN** 6 minutes pass and tick runs
- **THEN** the mode follows the readings again

#### Scenario: Longer than allowed

- **WHEN** `force on --for 2h` runs
- **THEN** it exits 2 and changes nothing

### Requirement: Timer and links are installed only on request

`fallback-mode install` SHALL write a user service and timer (`OnUnitActiveSec` = `tick_interval_s`), enable the timer,
and link `bin_dir/<name>` to the installed launcher for each entry of `bin_links`, renaming an existing regular file to
`<name>.bak-<date>` first and recording what it did. `--print` SHALL show the units and links and write nothing.
`uninstall` SHALL remove only what was recorded. Neither SHALL touch `bin_dir/claude`.

#### Scenario: Print only

- **WHEN** `fallback-mode install --print` runs in a temporary HOME
- **THEN** it prints both units and the links, exits 0, and no file was written

#### Scenario: A link named claude is refused

- **GIVEN** `bin_links` with the name `claude`
- **WHEN** `install` runs
- **THEN** it exits 2 and writes nothing
