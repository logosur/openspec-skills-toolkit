## MODIFIED Requirements

### Requirement: Defaults leave the controls unchanged

With the shipped config (`dialog_presence_min` 0, `prior_approval_min` 0, `free_message_projects` empty), a missing or
corrupt config piece, or a value of the wrong type, the ask gate and the cross-project message gate SHALL decide and
word their output as if the three options did not exist: their code SHALL NOT run, and no new key SHALL be written to the
session state.

#### Scenario: A prior dialog does not allow a send by default

- **GIVEN** the default config and a transcript with a dialog naming the recipient's project, answered 2 minutes ago
- **WHEN** a session sends to a session of that other project
- **THEN** the gate denies it
- **AND** the decision log has no `allow-prior-dialog` and the session state has no `consumed` key

#### Scenario: Deny, dialog after the denial, allow is unchanged

- **GIVEN** the default config
- **WHEN** a send is denied, a dialog that names the recipient's project is then opened and answered yes, and the send is retried
- **THEN** the retry is allowed with action `allow-after-dialog`
- **AND** the first denial text does not mention any prior approval or answered-dialog window

#### Scenario: Nobody is a free project by default

- **GIVEN** `free_message_projects` empty, or of the wrong type (a string, a number, a map, a list with a non-string)
- **WHEN** a session sends to a session of another project
- **THEN** the gate denies it

#### Scenario: An answered dialog counts only for the fresh window by default

- **GIVEN** the default config and no typed message newer than 20 minutes
- **WHEN** a session asks the developer 1 minute after he answered a dialog, and again 8 minutes after
- **THEN** the first question is allowed (an answered dialog is input, as before) and the second is denied

## ADDED Requirements

### Requirement: The retry of a denied send needs his yes to that send

After a denied send, the retry SHALL pass only when the developer said yes, in a dialog opened after the denial, to a question
that names the recipient or its project. The newest answered dialog that names it decides. An error, a dismissed dialog and an
answer that cannot be read are not a yes. The denial SHALL say which name the question must carry.

#### Scenario: Deny, then a no

- **WHEN** the newest dialog after the denial that names the recipient's project is answered "No", and the send is retried
- **THEN** it is denied with action `deny-after-no`, and the text does not send the session to ask the same again

#### Scenario: Deny, then a dialog about something else

- **WHEN** the only dialog answered after the denial does not name the recipient or its project, or its answer cannot be read
- **THEN** the retry is denied

#### Scenario: The name written another way

- **WHEN** the question writes the project's name with other capitals or separators, or names the project of a removed
  worktree, and offers a «No»
- **THEN** a yes opens the send and a no denies it
- **AND** a short name, a translated name or a description does not count, and the denial gives the name to write
