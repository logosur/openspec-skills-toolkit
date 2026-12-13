## ADDED Requirements

### Requirement: R1 — One credit outage counts once for a run
A refusal for credit recorded while the `credit_refused` provider latch is already set SHALL leave the run's
`attempts` as it was; the run SHALL go back to `pending credit_refused` and the latch SHALL start again. Only a
refusal recorded with no `credit_refused` latch set SHALL increase `attempts`, and a run SHALL end
`failed credit_refused` only when that count reaches `runs.max_attempts`. With several providers, the latch looked at
SHALL be the one of the last provider that refused the run.

#### Scenario: A refused probe keeps its attempts
- **GIVEN** a run whose first refusal set the latch, with `attempts` 1, and the retry interval passed
- **WHEN** the dispatcher releases that run as the probe and the provider refuses it again
- **THEN** the run is `pending` with the reason `credit_refused` and `attempts` 1, and the latch starts again

#### Scenario: An outage longer than the cap
- **GIVEN** `runs.max_attempts` 2 and a single outage
- **WHEN** the same run is released as the probe and refused five times in a row
- **THEN** it is still `pending` with `attempts` 1 and no run has ended `failed`

#### Scenario: Separate outages add up
- **GIVEN** `runs.max_attempts` 2, a run refused once, and the latch cleared since by a run that answered
- **WHEN** the provider refuses that run again
- **THEN** it ends `failed` with the reason `credit_refused`

#### Scenario: Another kind of latch is not a credit outage
- **GIVEN** a `failed_runs` latch set and a run with `attempts` 0
- **WHEN** the provider refuses that run for credit
- **THEN** the run is `pending` with `attempts` 1

#### Scenario: The whole chain is out for longer than the cap
- **GIVEN** `runs.max_attempts` 2 and the providers `alpha` and `beta`, both refusing for credit
- **WHEN** the same run is released as the probe and refused by both three more times
- **THEN** it is still `pending` with `attempts` 1 and `refused_by` `alpha`, `beta`

#### Scenario: No readable state
- **GIVEN** no fresh stored state and a run with `attempts` 0
- **WHEN** the provider refuses that run for credit
- **THEN** the run is `pending` with `attempts` 1
