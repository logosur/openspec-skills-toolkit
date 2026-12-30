## ADDED Requirements

### Requirement: P1 Who was replaced does not act for the post

A session that another one replaced as supervisor SHALL be refused, until it holds the post again: integrating in a protected branch, pushing to
one, deploying with a declared command, and writing to a session that is not the present supervisor. Its own work SHALL NOT be refused nor lost.

#### Scenario: It wakes in the middle of a merge

- **GIVEN** a supervisor replaced while it integrated
- **WHEN** it wakes and runs the merge, the push to the main branch, the merge of a pull request, the integration command, a declared deploy command or a message to a
  session
- **THEN** each one is refused, with what it can do instead

#### Scenario: Its work stays

- **GIVEN** the same session with changes without saving
- **WHEN** it commits, pushes its own branch and writes to the present supervisor
- **THEN** the three pass

#### Scenario: The same session holds the post again

- **GIVEN** a session that recycled its conversation, came back from a change of account, or took the post again
- **WHEN** it integrates
- **THEN** it passes

#### Scenario: The owner orders it

- **GIVEN** a replaced supervisor in which the owner has just written, and no relief at the post
- **WHEN** it integrates
- **THEN** it passes

#### Scenario: The lock cannot be read

- **GIVEN** a lock that cannot be read
- **WHEN** any session integrates
- **THEN** it passes, as today, and the failure is written

### Requirement: P2 A helper left behind does not act for the post

A helper that was running when its supervisor was stopped SHALL be refused the same acts until that supervisor keeps it. Its answer to its own
session SHALL pass.

#### Scenario: It wakes late

- **GIVEN** a helper saved in an attempt, and its supervisor already recovered
- **WHEN** the helper pushes to the main branch, and then answers its session
- **THEN** the first is refused and the second passes

#### Scenario: Its supervisor keeps it

- **GIVEN** the same helper
- **WHEN** the supervisor says that it keeps it
- **THEN** the push passes; the same order from another session is refused

### Requirement: P3 No control becomes looser

Every decision to refuse that the hooks of the machine take before this change SHALL be the same after it.

#### Scenario: Before and after

- **GIVEN** the cases of the present tests of each hook that this change touches, and of the ones that read presence
- **WHEN** they are asked before and after the change
- **THEN** every call refused before is refused after
