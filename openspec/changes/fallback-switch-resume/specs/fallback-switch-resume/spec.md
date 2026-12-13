# Spec delta: fallback-switch-resume

## ADDED Requirements

### Requirement: R1. The tasks of an account switch are not held

During an episode the gate SHALL let through the prompt of the app task that resumes sessions after an account switch,
and the prompt of the task that wakes supervisors while a switch waits for its rescue, whatever `held_prompt_prefixes`
says. Any other scheduled task SHALL be held as before.

#### Scenario: The resume task
- **GIVEN** an episode and `held_prompt_prefixes` with `<scheduled-task`
- **WHEN** the app starts the resume task
- **THEN** the gate prints nothing and the held journal has no new line

#### Scenario: The revive task with a switch nobody claimed
- **GIVEN** the same configuration and `rescue_due()` giving an event
- **WHEN** the app starts the revive task
- **THEN** the prompt passes

#### Scenario: The revive task with nothing to rescue
- **GIVEN** `rescue_due()` giving nothing
- **WHEN** the app starts the revive task
- **THEN** the prompt is held and journaled

#### Scenario: No way to ask
- **GIVEN** no `account-switch` script, or one that fails to load
- **WHEN** the app starts either task
- **THEN** the prompt is held, and the failure is in the gate's error log when the script exists

### Requirement: R2. Their turn can finish its work and nothing more

The turn of a task let through by R1 SHALL get no notice in the middle and no call budget. What the episode refuses to
every session SHALL be refused to it. The next prompt let into that session SHALL bring the budget back.

#### Scenario: More calls than the budget
- **GIVEN** `handoff_max_calls` 2 and the resume task let through
- **WHEN** its turn makes five calls to `Bash`
- **THEN** all pass, and a call to `Agent` is refused

#### Scenario: A typed prompt afterwards
- **GIVEN** that same session
- **WHEN** somebody types in it and the turn makes three calls
- **THEN** the third is refused for the budget

### Requirement: R3. The message that resumes a session goes out

During an episode the gate SHALL let through a `send_message` whose text starts with the account-switch marker, from
the first call of a turn and without counting it. A message with any other text SHALL be refused as before.

#### Scenario: The marked message
- **WHEN** a session sends «[cambio de cuenta] …» as the first call of its turn
- **THEN** the call passes and the session has no notice and no call counted

#### Scenario: Another message
- **WHEN** a session sends a text that only mentions the marker further on
- **THEN** the call is refused
