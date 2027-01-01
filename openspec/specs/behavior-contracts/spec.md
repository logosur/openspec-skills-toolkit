# behavior-contracts Specification

## Purpose

TBD - created by archiving change behavior-contracts. Update Purpose after archive.

## Requirements

### Requirement: Every behaviour is protected by tests that run

Each behaviour in the registry SHALL name at least one test. Every named test SHALL exist (its method may come from a
base class in the same file) and SHALL NOT be skipped or marked as an expected failure.

#### Scenario: A behaviour with a missing or skipped test
- **GIVEN** a behaviour whose test was deleted, or carries `@skip`, `@expectedFailure` or an unconditional `skipTest`
- **WHEN** `behavior_check check` runs
- **THEN** it exits 1 and names the behaviour and the test
- Tests: `test_behavior_check.py::StaticChecks::*`

### Requirement: Nothing that worked is removed silently

Compared with the merge-base of the base branch, the check SHALL be red when any of these happens, unless an approved
waiver names it:
- a behaviour or a whole contract disappears;
- a behaviour loses a test;
- a listed test is deleted or renamed;
- a listed test drops to fewer than half of its assertions, or to none.

A missing base SHALL be an error, never a pass.

#### Scenario: A behaviour is removed
- **GIVEN** a branch that deletes a behaviour from the registry
- **WHEN** `check --base origin/main` runs
- **THEN** it exits 1 with the statement of the removed behaviour
- Tests: `test_behavior_check.py::DiffWithTheBase::*`

### Requirement: Nothing in the test suite is dropped silently

The check SHALL inventory every test method the cloud full suite runs (the roots in `SUITE_ROOTS`), at the working tree
and at the merge-base, and SHALL be red when, unless an approved waiver names that test:
- a test method of the base is not at the head;
- a test that ran at the base is skipped or an expected failure at the head;
- a test's assertions drop to none or below half.

The same `Class::method` found at the head in another suite file with at least half of the base's assertions SHALL be
a warning (a moved test). A test already skipped at the base SHALL NOT be a finding and SHALL be counted in the summary.
A test named by a registered behaviour SHALL be reported once, by its behaviour.

#### Scenario: A test is deleted
- **GIVEN** a branch that deletes a test method no behaviour names
- **WHEN** `check --base origin/main` runs
- **THEN** it exits 1 and names the test as gone
- Tests: `test_behavior_check.py::SuiteRatchet::test_a_deleted_test_is_red`

#### Scenario: A test moves to another file
- **GIVEN** a branch that moves a test class to another suite file, keeping its names and assertions
- **WHEN** `check --base origin/main` runs
- **THEN** it exits 0 and warns `moved to <path>`
- Tests: `test_behavior_check.py::SuiteRatchet::test_a_test_that_moved_to_another_file_is_only_a_warning`

#### Scenario: A test is switched off or hollowed
- **GIVEN** a test that ran at the base and now carries `@skip` or `@expectedFailure`, or lost its assertions
- **WHEN** `check --base origin/main` runs
- **THEN** it exits 1 for each, and a test that was already skipped at the base is only counted as `legacy_skips`
- Tests: `test_behavior_check.py::SuiteRatchet::*`

#### Scenario: A suite test is waived
- **GIVEN** a removal and a waiver naming the test and the kind (`suite-test`, `suite-skip`, `suite-assertions`)
- **WHEN** `check` runs on the machine
- **THEN** it is red until the developer approves that exact entry, and in the cloud it is reported as unverified
- Tests: `test_behavior_check.py::SuiteWaivers::*`

#### Scenario: Installing a tree that lost a suite test
- **GIVEN** a target whose last install recorded a suite test, and a tree where it is gone, skipped or hollowed
- **WHEN** `./install.sh install` runs
- **THEN** it exits 5 and writes nothing; a snapshot from before the ratchet installs and records the inventory
- Tests: `test_installer_behavior_gate.py::SuiteGate::*`

### Requirement: Only the developer waives

A waiver SHALL count on the machine only while the developer's approval records a hash of its exact content. The
approval SHALL be refused unless he wrote in the calling session within 20 minutes. In the cloud, a waiver SHALL be
reported as unverified.

#### Scenario: An agent writes a waiver
- **GIVEN** a removal and a waiver entry nobody approved
- **WHEN** the install gate or `check` runs on the machine
- **THEN** it is red; once he runs `approve <id> --note '<his order>'`, it shows as waived
- Tests: `test_behavior_check.py::Waivers::*`

### Requirement: The gates run the contracts

Every affected cloud run SHALL run `check` and every test of the contracts it touches, counting a skip as a failure.
The installer SHALL refuse with exit code 5 before writing anything when a contract is red or a behaviour recorded by
the last install was removed.

#### Scenario: Installing a tree that lost a behaviour
- **GIVEN** a target whose last install recorded behaviour PB-TWO, and a registry without it
- **WHEN** `./install.sh install` runs
- **THEN** it exits 5, names PB-TWO and writes nothing
- Tests: `test_installer_behavior_gate.py::BehaviorGate::*`, `test_behavior_check.py::ShippedGates::*`

### Requirement: An account switch keeps what it kept before

The `accounts` contract SHALL list each promise of the account switch with its tests:
- session sync and project order;
- detect and arm;
- the stopped-session kinds;
- claim, mine, done and release;
- not_before and the rescue;
- the message gate and the pause brake.

#### Scenario: A switch to another account
- **GIVEN** a recorded account and a session cut by the usage limit in the new account's folder
- **WHEN** `account-switch detect` sees the new account
- **THEN** it writes the event listing that session and starts `on-switch` once
- Tests: `test_account_switch_contract.py::DetectTest::*` and the tests named in `scripts/toolkit/behaviors/accounts.yaml`
