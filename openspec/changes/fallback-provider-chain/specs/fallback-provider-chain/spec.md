## ADDED Requirements

### Requirement: R1 — The `providers` key is an ordered chain, entry by entry
The `fallback-mode` config SHALL accept an optional `providers` list. Each valid entry SHALL have the fields of
`provider` and a unique `name` that is short (at most 32 characters) kebab-case. Invalid entries (not an object, no
valid name, a repeated name) SHALL be dropped one by one and a field of the wrong shape SHALL keep its default. Without
a valid entry the behaviour SHALL be byte-for-byte today's: `provider` is a chain of one named `default`. With a valid
entry `providers` SHALL win and `provider` SHALL be ignored, and `status` SHALL say so when both are set.

#### Scenario: Valid entries win
- **GIVEN** a config with `provider` and `providers` of `alpha` and `beta`
- **WHEN** the config is loaded
- **THEN** the chain is `alpha`, `beta` in that order, and `status` says the `provider` setting is ignored

#### Scenario: Bad entries are dropped
- **GIVEN** `providers` with a string, an entry without a name, `Bad Name`, a 33-character name, `alpha` twice and `beta`
- **WHEN** the config is loaded
- **THEN** the chain is `alpha` (the first one) and `beta`, and nothing crashes

#### Scenario: No valid entry
- **GIVEN** `providers` empty, or holding only invalid entries, or not a list
- **WHEN** the config is loaded
- **THEN** the chain is the `provider` object named `default`

### Requirement: R2 — Each run starts on the first usable provider; the latch is per provider
When a run is about to start, the runner SHALL pick the first provider of the list that is configured (base URL and
model), has its credential available when `auth` names one, and is not waiting out a latch. The latch (`credit_refused`
or `failed_runs`, with the `credit_retry_min` re-probe) and the failure streak SHALL be kept per provider name. A state
file with only the old single latch SHALL be read as the latch of the provider `default`.

#### Scenario: The first provider serves
- **GIVEN** two usable providers `alpha` and `beta`
- **WHEN** a run starts
- **THEN** the launcher is called with `--provider alpha` and the run record names `alpha`

#### Scenario: An earlier provider is tried again when its latch expires
- **GIVEN** `alpha` latched out of credit at T and a run served by `beta`
- **WHEN** a run starts after `alpha`'s retry time and `alpha` answers
- **THEN** it goes to `alpha`, one probe at a time, and the answer clears `alpha`'s latch

#### Scenario: The old latch
- **GIVEN** a state file with `provider_latch` and no per-provider maps
- **WHEN** it is read
- **THEN** the latch belongs to `default`, and `status` still works

### Requirement: R3 — A provider without a credential is skipped, not blocking
A provider whose `auth.token_file` is missing, empty or unreadable (under the rules the launcher already uses) SHALL be
skipped and reported `no credential (skipped)`; the others SHALL still serve. When no provider can be used and the
reasons are configuration and credentials, at least one of them a missing or rejected credential, the run SHALL end `blocked
credential` and its output SHALL name the providers and why. A provider that is merely out of credit or not answering
SHALL keep the work waiting instead.

#### Scenario: One credential missing
- **GIVEN** `alpha` without its token file and `beta` with one
- **WHEN** a run starts
- **THEN** `beta` serves it and `status` says `alpha no credential (skipped)`

#### Scenario: None usable for want of credentials
- **GIVEN** both token files missing
- **WHEN** a run starts
- **THEN** the launcher is not called and the run ends `blocked credential` naming `alpha` and `beta`

### Requirement: R4 — A credit refusal passes the same run on at once
When a provider refuses for credit by its own `credit_refusal_pattern`, it SHALL be latched and the same run SHALL be
tried at once on the next usable provider, without waiting and without counting a failed attempt, and its brief SHALL
say a previous attempt was cut. When no provider is left the run SHALL stay `pending credit_refused` with the attempt
counted, as today.

#### Scenario: The next provider takes the run
- **GIVEN** `alpha` refuses for credit and `beta` answers
- **WHEN** a run is dispatched
- **THEN** the launcher is called with `alpha` then `beta` in the same dispatch, the run is `done` with `attempts` 0,
  `alpha` is latched and the next run goes to `beta` while the latch holds

#### Scenario: All refuse
- **GIVEN** `alpha` and `beta` both refuse for credit
- **WHEN** a run is dispatched and later ticks pass inside the retry interval
- **THEN** the run is `pending credit_refused` with `attempts` 1 and `refused_by` `alpha`, `beta`, and nothing is started

### Requirement: R5 — Never outside the list
The module SHALL NOT contact any endpoint that is not in `providers` or `provider`, SHALL NOT fall back to the plan, and
no setting SHALL enable a paid balance or extra usage. When every provider is out or unusable the run SHALL wait.

#### Scenario: All providers out
- **GIVEN** every provider latched
- **WHEN** ticks pass
- **THEN** no run starts, `status` says every reserve provider is out and the work waits

### Requirement: R6 — A run is served with its provider's settings only
The launcher SHALL start the CLI with the selected provider's base URL, models and credential, delivered as before (file
to process environment, never on a command line, in a log, a record or a text). The credentials of the other providers
SHALL NOT reach the process, and the gate's redaction SHALL read the selected provider's credential.

#### Scenario: The second provider
- **GIVEN** two providers with different URLs, models and token files
- **WHEN** the launcher runs with `--provider beta`
- **THEN** the CLI sees beta's URL, models and token, and no trace of alpha's token

### Requirement: R7 — Records and `status` show who served and what each provider is
A run's record SHALL hold the name of the provider that served it and the names that refused it before; `run list`, `run
result` and `run wait` SHALL show them. `status` SHALL list every provider in order with one state each: `ok`, `out of
credit since <time>, retry <time>`, `no credential (skipped)`, `credential rejected`, `not answering` or `not
configured`, and its summary
SHALL keep saying `provider ok` while at least one is usable. `doctor` SHALL check each provider and fail only when none
is usable; a rejected credential SHALL name its provider.

#### Scenario: Status of a chain
- **GIVEN** four providers: out of credit, healthy, without a credential, without a base URL
- **WHEN** `status` runs
- **THEN** it lists them in order with the four phrases above

#### Scenario: Doctor with one provider short of a credential
- **WHEN** `doctor` runs and one provider has no credential and another is usable
- **THEN** it reports each by name and exits 0; with none usable it exits 1

### Requirement: R8 — `claude-fallback` takes `--provider NAME`
`claude-fallback` SHALL use the first usable provider of the chain and SHALL accept `--provider NAME`. An unknown name
SHALL be an error (exit 2) that lists the names, and the CLI SHALL NOT start.

#### Scenario: Unknown name
- **WHEN** `claude-fallback --provider gamma` runs with providers `alpha` and `beta`
- **THEN** it exits 2 naming `alpha, beta` and the CLI never starts

### Requirement: R9 — Nothing else changes
Entering and leaving the mode, `plan_projects`, the exclusions, the sandbox and the quarantine flow SHALL work exactly as
before, and a config without `providers` SHALL produce the same state files, output and launcher calls as before.

#### Scenario: A single provider
- **GIVEN** no `providers`
- **WHEN** a run is refused for credit
- **THEN** the state holds `provider_latch` and none of the per-provider maps, the launcher is called without
  `--provider`, and `run list` prints no provider line

### Requirement: R10 — The documents say it
`proveedor-de-reserva.md` SHALL say, briefly, that the reserve can be a chain, that a provider without a credential is
skipped and that nothing is ever tried outside the list; the supervision reference SHALL say how to read the per-provider
status; `config.py` SHALL document the key; the override example SHALL show two providers with placeholder values only.

### Requirement: R11 — The contract probes cover the new surface
`global/contracts/fallback-mode.yaml` SHALL have probes for the status of a chain: providers in order, a skipped
provider, one out of credit with its retry time, and `status --json` listing the providers.

#### Scenario: The probes pass
- **WHEN** the contract probes of `fallback-mode` run in a sandbox home
- **THEN** all pass

### Requirement: R12 — A rejected credential passes the same run on at once
When a provider of a `providers` chain rejects the run's credential (401, 403 or "Not logged in") and the attempt left
no commit, the same run SHALL be tried at once on the next usable provider, without counting a failed attempt. The
rejecting provider SHALL get no retry latch and SHALL stay marked until a run of it signs in; `status` SHALL NOT say a
plain `provider ok` and SHALL name it, the run and the time, `doctor` SHALL fail for it, and the owner SHALL get one
notice per episode. The run SHALL end `blocked credential` only when every provider is unusable, naming each one and
why; `run list`, `run result` and `run wait` SHALL show who served it and who rejected it. A run SHALL NOT go back to a
provider that rejected it while that mark stands.

#### Scenario: The next provider serves
- **GIVEN** `alpha` rejects the credential and `beta` answers
- **WHEN** a run is dispatched
- **THEN** the launcher is called with `alpha` then `beta`, the run is `done` with `attempts` 0 and `rejected_by`
  `alpha`, `alpha` has no latch, and `status`, `doctor` and one notice report the rejection

#### Scenario: Every provider rejects
- **GIVEN** `alpha` and `beta` both reject the credential
- **WHEN** a run is dispatched
- **THEN** it ends `blocked credential` naming both, and nothing is started again

#### Scenario: The other provider is out of credit
- **GIVEN** `alpha` refuses for credit and `beta` rejects the credential
- **WHEN** a run is dispatched and later ticks pass
- **THEN** the run is `pending provider_unavailable` and is not started again until `alpha`'s retry time
