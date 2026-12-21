# agent-model-gate Specification

## Purpose

A deterministic hook in front of subagent launches and new-session starts: they must name a model, the
most expensive models need a written reason, and austerity can deny them altogether. It exists because a subagent that
names no model inherits the caller's, and a written rule alone does not keep expensive launches from using up a weekly
quota; the gate ships disabled until a private config turns it on.

## Requirements

### Requirement: The gate ships disabled
The default of `enabled` SHALL be false. While it is false the hook SHALL allow every call and write no state or log.

#### Scenario: Disabled
- **WHEN** `enabled` is false or absent and an `Agent` call has no `model`
- **THEN** the hook exits 0 with no output and creates no file

### Requirement: Subagent calls name a model
The gate SHALL deny an `Agent` or `Task` call whose `model` is absent, empty or `inherit`, unless `subagent_type` is `fork`.
The denial SHALL say how to send the call again.

#### Scenario: No model
- **WHEN** an `Agent` call has no `model` and is not a fork
- **THEN** the call is denied and the reason names `model: "sonnet"` and `"haiku"`

#### Scenario: Fork
- **WHEN** an `Agent` call has `subagent_type: fork` and no `model`
- **THEN** the call passes with no output

### Requirement: Opus and Fable need a written reason
The gate SHALL deny a call whose model contains `opus` or `fable` (any case) unless `description` or `prompt` carries
`[opus: <reason>]` with a reason of at least 10 characters, or `description` matches `panel_pattern` (default `^Panel`).

#### Scenario: Expensive model without a reason
- **WHEN** an `Agent` call has `model: opus` and no mark
- **THEN** it is denied and the reason shows the mark to write

#### Scenario: Mark or panel
- **WHEN** the call carries a valid mark, or its description starts with `Panel`
- **THEN** it passes

### Requirement: Started sessions name a model
The gate SHALL deny `mcp__ccd_session__start_session` with a `prompt` and no `proposal_id` when `model` is missing, and
SHALL require the mark in `prompt` or `background` for an Opus or Fable id. A title-only offer SHALL pass.

#### Scenario: Offer
- **WHEN** `start_session` has a title and no prompt
- **THEN** it passes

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

### Requirement: A retired key in an old override is ignored
The shipped config of `agent-model-gate` SHALL NOT contain `advisor_max_per_day`. An override that still carries it SHALL load without an error, the value SHALL be ignored, and every other key of that override SHALL keep applying.

#### Scenario: Old override
- **WHEN** the config sets `austerity` true and `advisor_max_per_day` 1
- **THEN** an Opus call with a mark is denied, a call without a model is denied, and no error is logged
