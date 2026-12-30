## ADDED Requirements

### Requirement: L1 Without application and without desktop, the open order goes on

When the application has been missing for `relief.after_min` and there is no desktop to open it in, a timer of the user, without root, SHALL start
one headless supervisor for a project with an open order of the owner. It SHALL start only if every condition of design D16 holds, and at most one
SHALL work at a time in the machine.

#### Scenario: After a restart that nobody attends

- **GIVEN** a machine that started 25 minutes ago without a desktop, the application missing, and a project with an open order
- **WHEN** the timer runs
- **THEN** one relief starts for that project, with the register and the identifier of the order

#### Scenario: Each condition that fails

- **GIVEN** the same, except for one condition of design D16 each time: application alive; process table unreadable; missing for less; a desktop open;
  closed on purpose; no open order; an order that waits; no file of orders; another format; pause; reserve mode; standby; lock of another machine;
  supervisor alive; the owner writing in the project; no usage; no memory
- **WHEN** the timer runs
- **THEN** none starts, and the reason is written

#### Scenario: Two projects

- **GIVEN** two projects with an open order
- **WHEN** the timer runs until each has had two shifts
- **THEN** there was never more than one at a time and they took turns

#### Scenario: Shipped

- **GIVEN** the configuration as shipped
- **WHEN** all the conditions hold
- **THEN** what would be started is written, and nothing starts

### Requirement: L2 Never two at the post

The relief SHALL take the post by the lock of the supervision, and only after confirming, with the lock held, that nothing changed. While it holds
it, the supervisor of the application SHALL be refused changes, commits, helpers, messages and acts of the post. The post SHALL go back only when
the end of the relief is proven.

#### Scenario: Two passes at once

- **GIVEN** two runs of the timer at the same moment
- **WHEN** both find the project
- **THEN** one relief starts

#### Scenario: The application comes back between the decision and the start

- **GIVEN** a relief already ordered and an application that appears before it takes the post
- **WHEN** it asks again
- **THEN** it ends without taking the post nor starting a conversation

#### Scenario: The application's supervisor wakes while the relief works

- **GIVEN** a relief that works
- **WHEN** the supervisor of the application changes a file, commits, launches a helper, writes to a session, integrates or takes the lock, also if the
  owner has just written there
- **THEN** each one is refused, reading passes, and the text says how to get the post back

#### Scenario: Its end is not known

- **GIVEN** a relief whose unit cannot be asked about
- **WHEN** the return or another start is due
- **THEN** neither happens, and it is written

### Requirement: L3 The post goes back when its supervisor can work

The return SHALL begin when the supervisor of the application can be woken, when the owner writes to it or when it asks. The relief SHALL save and
end; after `handback_max_min` its own unit SHALL be ended, never during a merge, a push or a deploy. The supervisor SHALL be told what was done.

#### Scenario: The application returns

- **GIVEN** a relief that works, and the application open with its supervisor allowed to wake
- **WHEN** the next pass runs
- **THEN** the relief is refused new acts of the post, ends, the lock goes back to that supervisor, and its wake says from when to when a relief
  worked and to read the register

#### Scenario: It does not end by itself

- **GIVEN** a relief asked to end 10 minutes ago
- **WHEN** the pass runs, once with nothing below it and once with a merge running
- **THEN** in the first case its unit is ended; in the second it waits, and the owner is told if it goes past 30 minutes

#### Scenario: The relief wakes no more

- **GIVEN** a post already returned
- **WHEN** something left of the relief integrates
- **THEN** it is refused as in P1

### Requirement: L4 A shift ends with a result or rests

A shift SHALL last `shift_max_min` at most and SHALL count as useful only with progress of the order or a commit. After `no_result_max` useless ones
in a row the project SHALL rest `rest_h` hours, the owner SHALL be told, and then it SHALL be tried again.

#### Scenario: Useful

- **GIVEN** a shift that ended with a commit
- **WHEN** the timer runs and the application is still missing
- **THEN** the next shift is a new conversation that reads the register

#### Scenario: Two useless ones

- **GIVEN** two shifts that say that they advanced and left nothing
- **WHEN** the timer runs at once, and again six hours later
- **THEN** the first time nothing starts and there is a notice; the second there is a new shift

#### Scenario: The machine restarts during a shift

- **GIVEN** a shift cut by a restart, with changed files in its worktree
- **WHEN** the conditions hold again
- **THEN** the next shift starts from the register and those files are untouched

#### Scenario: The end of its turn

- **GIVEN** a relief that ends its turn without a watcher, first without the note of the next step and then with it
- **WHEN** the hook of the end of a turn is asked
- **THEN** it is held once, for the note, and then let go

### Requirement: L5 The gate of costs decides, whatever it answers

Before a stop, a wake or a shift the gate of costs SHALL be asked, in the name of the supervisor, and its answer SHALL be obeyed. No answer
SHALL be assumed. A refusal of the owner SHALL NOT be avoided through a relief.

#### Scenario: Each answer

- **GIVEN** a gate that lets it, that says wait, that refuses, and that does not answer
- **WHEN** a recovery and a relief are due with each one
- **THEN** they follow the table of design D20

#### Scenario: Waiting for his yes with the application open

- **GIVEN** a relief that works and an application that returned, whose supervisor waits for the owner's yes
- **WHEN** the shift ends
- **THEN** another shift may begin, and the post goes back when he answers

### Requirement: L6 It has the limits of the one it replaces

A relief SHALL run with the permission mode of the supervisor it replaces, never a wider one, and under the same hooks. If the mode is not known it
SHALL be the one that denies what is not allowed. No secret SHALL be in its command nor in a register.

#### Scenario: The mode

- **GIVEN** a supervisor with each mode, and one whose mode is not known
- **WHEN** its relief starts
- **THEN** it has the same one, and `dontAsk` in the last case
