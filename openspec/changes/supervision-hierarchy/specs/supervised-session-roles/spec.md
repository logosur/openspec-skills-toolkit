## MODIFIED Requirements

### Requirement: SR1 A work session has one of two roles
A work session of a supervised project SHALL have the role `support` or `feature`, or none yet. `support` SHALL work as
a work session does today. `feature` SHALL be the mission supervisor of its change: it owes the steps prepara-tarea,
repasa-spec and run-spec, and integrates and deploys that change in the turns the root grants it. It SHALL NOT take the
lock of the project nor deploy without a turn. The role SHALL never be deduced from the text of a message.

#### Scenario: A feature session tries to become the root
- **GIVEN** a session whose role is feature and a developer who has not typed in it within `presence_min`
- **WHEN** it runs `supervisor-lock acquire` or `reclaim` for `main`
- **THEN** the call is denied

#### Scenario: A feature session deploys in its turn
- **GIVEN** a feature session with a turn to deploy and a written authorization of the project
- **WHEN** it runs the deployment command of the project
- **THEN** the call passes

#### Scenario: Support works as today
- **GIVEN** a session opened by the supervisor whose brief declares support
- **WHEN** it edits a product file, runs commands and ends its turn
- **THEN** nothing is denied or announced by this control

#### Scenario: Words decide nothing
- **GIVEN** a session without a role
- **WHEN** a message that describes a whole feature without a marker arrives
- **THEN** no role is recorded

### Requirement: SR13 A subagent works under the role of its session
A change to a product file by a subagent SHALL be judged with the role and steps of the session that launched it. When that
session is the root, it SHALL be judged with the mission the subagent carries, and denied without one. The denial SHALL
tell the subagent to end and report it. A subagent SHALL NOT be asked for a role nor for skills, and launching one SHALL
NOT be held. A new order that waits for the declaration of the session SHALL NOT stop a subagent that was at work when it
came, and SHALL hold one launched, or sent to work again, after it.

#### Scenario: Delegated around the control
- **GIVEN** a feature session without its steps
- **WHEN** its subagent writes a source file
- **THEN** the call is denied and tells the subagent to report to its session

#### Scenario: An order arrives while a subagent works
- **GIVEN** a support session with a subagent at work
- **WHEN** a new order reaches the session and the subagent writes a source file
- **THEN** the call passes, and a change by the session itself is still denied until it declares its role again

#### Scenario: A subagent launched after the order
- **GIVEN** a support session with an order that waits for its declaration
- **WHEN** it launches a subagent and that one writes a source file
- **THEN** the call is denied, and passes once the session declares support again

#### Scenario: Subagent of the root with a mission
- **GIVEN** a subagent of the root recorded as the carrier of a mission whose first two steps are done
- **WHEN** it writes a source file of the worktree of that mission
- **THEN** the call passes

#### Scenario: Subagent of the root without a mission
- **WHEN** a subagent of the root that carries no mission writes a source file
- **THEN** the call is denied

### Requirement: SR24 Who is outside
This control SHALL NOT ask for a role to the owner of a lock, the helper sessions, the usage role, a headless run, a
project in fallback mode, or a session whose files belong to no project with a lock file. The role of the first three is
known without asking, and SHALL be shown (H3). The root SHALL be held by H2. The lock file SHALL count at any age.

#### Scenario: Never supervised
- **GIVEN** a project without a lock file
- **WHEN** a session creates a change and edits source files
- **THEN** nothing is denied or announced

#### Scenario: Helper sessions
- **WHEN** the questions, closing or reports session works
- **THEN** no role is asked of it, and the listing shows the one it has
