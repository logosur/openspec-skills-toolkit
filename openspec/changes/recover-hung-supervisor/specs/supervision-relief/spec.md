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
  closed on purpose; supervisor on guard when it was lost; no open order; an order that waits for a date or for a verdict; no file of orders; one filled
  20 minutes ago; another format; pause; reserve mode; standby; lock of another machine;
  supervisor alive; the owner writing in the project; no usage; no memory
- **WHEN** the timer runs
- **THEN** none starts, and the reason is written

#### Scenario: The piece that opens the application is off

- **GIVEN** `app-relaunch` turned off and the application missing
- **WHEN** 20 minutes pass
- **THEN** the relief has counted them by itself and one starts

#### Scenario: Lingering is off

- **GIVEN** a user whose services do not start before signing in
- **WHEN** the relief is listed or installed
- **THEN** it says that it will not work after a restart, and changes nothing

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
- **WHEN** the supervisor of the application changes a file, commits, launches a helper, writes to a session, integrates or takes the lock, by a
  ticket too, also if the
  owner has just written there
- **THEN** each one is refused, reading passes, and the text says how to get the post back

#### Scenario: Who the hooks see

- **GIVEN** a relief that makes its first call
- **WHEN** a hook asks who holds the post
- **THEN** it is the relief, by the identifier fixed before it started

#### Scenario: It is not taken for dead

- **GIVEN** a relief that has worked for 40 minutes without a beat
- **WHEN** the timer and `revive` look at its lock
- **THEN** there is no notice of a dead supervisor and nobody is woken

#### Scenario: Its end is not known

- **GIVEN** a relief whose unit cannot be asked about
- **WHEN** the return or another start is due
- **THEN** neither happens, and it is written

### Requirement: L3 The post goes back when the application returns

The return SHALL begin when the application is alive, when the owner writes to its supervisor or when that one asks. No shift SHALL begin from then
on. The relief SHALL save and end; after `handback_max_min` its own unit SHALL be ended. Its unit SHALL NOT be ended, by anybody nor by a clock, while
a merge, a rebase, a push, a deploy, or a test or build within its limit in the inventory runs below it. The supervisor SHALL be told what was done.

#### Scenario: The application returns

- **GIVEN** a relief that works, and the application open
- **WHEN** the next pass runs
- **THEN** the relief is refused new acts of the post, ends, the lock goes back to that supervisor, and its wake says from when to when a relief
  worked and to read the register

#### Scenario: It does not end by itself

- **GIVEN** a relief asked to end 10 minutes ago
- **WHEN** the pass runs with, below it: nothing; a merge; a test of 40 minutes that writes; a test past its limit; something that cannot be read
- **THEN** the unit is ended in the first and in the fourth, and there the hung test is named in the register and to the owner; in the others it waits, and
  for the merge and for what cannot be read the owner is told after 30 minutes

#### Scenario: The relief wakes no more

- **GIVEN** a post already returned
- **WHEN** something left of the relief integrates
- **THEN** it is refused as in P1

### Requirement: L4 A shift ends with a result or rests

At `shift_max_min` a shift SHALL begin nothing new, neither a test nor a build, and it SHALL be ended as L3 says, with the timer alive or not. It
SHALL count as useful only with a commit in the project, an open clause less or a request for a verdict. After `no_result_max` useless ones in a row
the project SHALL rest `rest_h` hours, the owner SHALL be told, and then it SHALL be tried again.

#### Scenario: A deploy at minute 49

- **GIVEN** a shift with a deploy that runs from minute 49 to 58
- **WHEN** minute 50 comes, and then minute 60
- **THEN** at the first nothing new is allowed and the deploy goes on; at the second its unit has been ended

#### Scenario: A test battery over the end

- **GIVEN** a shift with a test battery that runs from minute 45 to 130 and writes its output all the time
- **WHEN** minute 50 comes, then 60, then 120, and then it ends
- **THEN** a new test is refused at the first; nothing cuts the battery at the other two; its result is in the register and then the unit ends

#### Scenario: The timer has died

- **GIVEN** a shift past its time and no timer
- **WHEN** what runs below it ends
- **THEN** the first process of the unit ends it, by the same table; the unit has no limit of time of its own

#### Scenario: It ends its turn with work below

- **GIVEN** a relief with a test in the background that calls `--end`, and one whose conversation ends without calling it
- **WHEN** each happens
- **THEN** the first is told what runs and keeps the post; in the second the unit goes on until the test ends

#### Scenario: Useful

- **GIVEN** a shift that ended with a commit
- **WHEN** the timer runs and the application is still missing
- **THEN** the next shift is a new conversation that reads the register

#### Scenario: Two useless ones

- **GIVEN** two shifts that say that they advanced and changed only the register and the files of the supervision
- **WHEN** the timer runs at once, and again six hours later
- **THEN** the first time nothing starts and there is a notice; the second there is a new shift

#### Scenario: The machine restarts during a shift

- **GIVEN** a shift cut by a restart, with changed files in its worktree
- **WHEN** the conditions hold again
- **THEN** the next shift starts from the register and those files are untouched

#### Scenario: The end of its turn

- **GIVEN** a relief that ends its turn, once without the note of the next step and once with it
- **WHEN** the hook of the end of a turn, unchanged, is asked
- **THEN** the first time it is held as any supervisor without a watcher; the second it is no longer the owner of the lock and is let go, and the post
  is not free until its unit has ended

### Requirement: L5 The gate of costs decides, whatever it answers

Before a shift the gate of costs SHALL be asked in the name of the supervisor, and its answer SHALL be obeyed. No answer of the owner SHALL be assumed. A
`wait` SHALL allow a shift only if he gave his yes in advance for new conversations (`relief.on_wait: fresh`). A refusal SHALL NOT be avoided through a
relief. In every case the price of the new conversation SHALL be known and below his threshold.

#### Scenario: Each answer

- **GIVEN** a gate that lets it, that says wait, that refuses, and that does not answer, with `on_wait` in `hold` and in `fresh`
- **WHEN** a relief is due
- **THEN** it starts with the first answer in both, and with the second only in `fresh`; in the other cases none starts and it is written why

#### Scenario: A yes in advance has a limit

- **GIVEN** `on_wait: fresh`, or a gate that lets it, and a new conversation whose price is over his threshold, or not known
- **WHEN** a relief is due
- **THEN** none starts

#### Scenario: Who can give it

- **GIVEN** `on_wait: fresh` written in a project without the owner's approval of that file
- **WHEN** a relief is due
- **THEN** it counts as `hold`

#### Scenario: The application returns and its supervisor waits for his yes

- **GIVEN** a relief that works, an application that opens, and a gate that says wait for its supervisor
- **WHEN** the shift ends
- **THEN** the post goes back, no other shift begins, and the question is in his batch

### Requirement: L6 It has the limits of the one it replaces

A relief SHALL run with the permission mode of the supervisor it replaces, never a wider one, and under the same hooks. If the mode is not known it
SHALL be the one that denies what is not allowed. No secret SHALL be in its command nor in a register.

#### Scenario: The mode

- **GIVEN** a supervisor with each mode, and one whose mode is not known
- **WHEN** its relief starts
- **THEN** it has the same one, and `dontAsk` in the last case

### Requirement: L7 One approval, one use

An approval given to resume a conversation SHALL NOT start a shift, and a shift SHALL NOT spend it.

#### Scenario: A yes given for another thing

- **GIVEN** an unspent approval to resume the conversation of that supervisor, with `on_wait` in `hold` and in `fresh`; and the grace after the application closed
- **WHEN** a relief is due
- **THEN** in `hold` none starts, in `fresh` it starts by that key; in both the approval is unspent, and it serves once, for that conversation
