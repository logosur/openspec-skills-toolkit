## MODIFIED Requirements

### Requirement: The gate ships disabled
The default of `enabled` SHALL be false. While it is false the hook SHALL allow every call and write no state or log.

#### Scenario: Disabled
- **WHEN** `enabled` is false or absent and an `Agent` call has no `model`
- **THEN** the hook exits 0 with no output and creates no file

### Requirement: Austerity
With `austerity` on, the gate SHALL deny Opus and Fable even with a mark (the panel excepted). The denial SHALL say that the piece goes to Sonnet and that a decision the documents do not settle goes to the decision panel.

#### Scenario: Mark under austerity
- **WHEN** austerity is on and an `Agent` call has `model: opus` with a valid mark
- **THEN** it is denied and the reason names Sonnet and the decision panel; a `Panel` call or a Sonnet call passes

### Requirement: The gate never breaks a session
Any exception, malformed input or broken config SHALL let the call through with no output and a line in the hook's log. Folders listed in `exempt_paths` SHALL be left alone, and no other tool SHALL be touched, including the retired `advisor` tool.

#### Scenario: Malformed input
- **WHEN** stdin is not JSON
- **THEN** the hook exits 0 with no output

#### Scenario: The retired advisor
- **WHEN** a host still submits an `advisor` call
- **THEN** the hook exits 0 with no output and writes no counter

## ADDED Requirements

### Requirement: A retired key in an old override is ignored
The shipped config of `agent-model-gate` SHALL NOT contain `advisor_max_per_day`. An override that still carries it SHALL load without an error, the value SHALL be ignored, and every other key of that override SHALL keep applying.

#### Scenario: Old override
- **WHEN** the config sets `austerity` true and `advisor_max_per_day` 1
- **THEN** an Opus call with a mark is denied, a call without a model is denied, and no error is logged

## REMOVED Requirements

### Requirement: The advisor is capped per session
**Reason**: the advisor tool is retired; the client never called the hook for it, so the cap never acted.
**Migration**: spec writing goes to an `Agent` on the capable model with its `[opus: ...]` mark; a decision the documents do not settle goes to the decision panel.
