## ADDED Requirements

### Requirement: H21 Cost is evidence of inefficiency
Where the usage module is installed, the row of a mission SHALL show what it spent since its last progress and how many
carriers it had. Passing `mission_cost_tokens` without progress SHALL bring `due:order` forward, naming the cost, and SHALL
never close or replace by itself.

#### Scenario: Busy and expensive
- **GIVEN** a mission that spent more than `mission_cost_tokens` since its last progress, 20 minutes ago
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:order` and the cost

#### Scenario: The module is not installed
- **WHEN** there is no usage module
- **THEN** the column is absent and nothing else changes

### Requirement: H26 Idle turns are measured and bounded
The round SHALL show the share of the root's turns that a signal opened and that ended without a step, a decision, a message
or a launch. After `idle_wakes_max` of those in a row for the same signal, that signal SHALL be held until its facts
change, and the round SHALL name it once. `MISSION` lines SHALL never be held.

#### Scenario: Forty turns for nothing
- **GIVEN** `idle_wakes_max` is 5 and a signal that opened five turns in a row without any act
- **WHEN** the same signal is ready with the same facts
- **THEN** the watcher does not end for it

#### Scenario: Waiting for a long build
- **GIVEN** a root with nothing due while a build runs
- **WHEN** an hour passes
- **THEN** no turn was opened

### Requirement: H29 Every mission has a budget that warns first
A mission SHALL have from its opening a limit of calls, active minutes and new tokens, its carrier and its subagents
together: the one written, or that of its kind. At 75 % its carrier SHALL be told to save its work and write its hand-over,
and at the limit the root SHALL get `MISSION <id> budget`. Nothing SHALL be denied by a budget until the limits have been
chosen again with the data of 20 finished missions of that kind, so that fewer than one in a hundred passes them.

#### Scenario: It gets near
- **GIVEN** a support mission at 75 % of its calls with uncommitted work
- **WHEN** its carrier makes the next call
- **THEN** the call passes, and it is told once to commit and to write what is left

#### Scenario: It passes the limit
- **WHEN** it passes the limit
- **THEN** the root gets the finding once, with what was spent, and no call of the carrier is denied

#### Scenario: With enough data
- **GIVEN** 20 finished missions of a kind and its limits chosen again
- **WHEN** a carrier of that kind reaches its limit, with its work saved and no merge, deployment or test in progress
- **THEN** only saving and handing over pass, and the root may extend it with a reason

#### Scenario: Waiting is free
- **WHEN** a carrier waits forty minutes for a cloud run it recorded
- **THEN** those minutes are not counted

### Requirement: H30 Whoever stops says how it ended
A carrier that ends its turn, or a subagent that ends, without having written on disk `done`, a wait, or what stops it
SHALL be reminded once. If it stops again the same way, the mission SHALL be a finding, `MISSION <id> undeclared`. Both
SHALL be read from the record of the mission, never from the conversation.

#### Scenario: It ends in prose
- **GIVEN** a carrier that ends saying that everything is ready, with nothing recorded
- **WHEN** it ends
- **THEN** it is held once with the command that declares it

#### Scenario: It ends the same way again
- **WHEN** it ends again with nothing recorded
- **THEN** the turn ends, and the watcher gives `MISSION <id> undeclared`

#### Scenario: Declared and compacted
- **GIVEN** a carrier that recorded `done` and whose conversation was compacted afterwards
- **WHEN** it ends
- **THEN** it is not reminded, and there is no such finding

### Requirement: H31 A loop is stopped
In the root and in any carrier, the same call with the same result, or the same cycle of two or three calls with the same
results, SHALL be warned at the third time and denied from the fifth in that turn, whatever the tool. The result SHALL be
part of the comparison, and the comparison SHALL be literal. The second turn stopped like this in one mission SHALL be the
finding `MISSION <id> loop`.

#### Scenario: Two calls that alternate
- **GIVEN** a carrier that reads a file and runs a failing test, with the same results, one after the other
- **WHEN** the cycle is going to start for the fifth time
- **THEN** the call is denied, and the text says to change the hypothesis or to record what stops it

#### Scenario: Alike but not the same
- **GIVEN** five commands that only differ in the number of the fold they train
- **WHEN** they run one after the other
- **THEN** nothing is warned or denied

#### Scenario: The result changes
- **GIVEN** the same status command five times, with a different answer each time
- **WHEN** it runs again
- **THEN** nothing is denied

### Requirement: H32 A mission launches a limited number of subagents
A mission SHALL have at most `agents_at_once` subagents alive and `agents_total` in its life, and a subagent SHALL launch
others only to `agents_depth`. The call over the limit SHALL be denied with the numbers. Panels and the independent
reader SHALL count. The root MAY raise the total of a mission with a recorded reason.

#### Scenario: One too many
- **GIVEN** `agents_at_once` is 4 and a mission with four subagents alive
- **WHEN** it launches another
- **THEN** it is denied, and the text says to wait for one or to go on with one that exists

#### Scenario: A subagent that launches another that launches another
- **GIVEN** `agents_depth` is 2
- **WHEN** the subagent of a subagent launches one
- **THEN** it is denied

### Requirement: H33 Who is judged does not change the check
When a mission is opened its finish SHALL keep a hash of each file and command that checks it, and when its specification
is approved, one of its scenarios and of the proof each requirement asks for. `mission done` SHALL be refused while one of
them is different, until the root accepts the new one with a reason. Tests the carrier adds SHALL NOT be refused.

#### Scenario: It loosens its own test
- **GIVEN** a mission whose finish names a test that existed when it was opened
- **WHEN** its carrier changes the assertion and runs `mission done`
- **THEN** it exits 6 and names the file, although the test passes

#### Scenario: The check was wrong
- **WHEN** the root accepts the new test with its reason
- **THEN** `mission done` uses it, and the register keeps both hashes and the reason

#### Scenario: It adds tests
- **WHEN** the carrier adds a test file that the finish did not name
- **THEN** nothing is refused

### Requirement: H34 A worker gets no procedures of the root
No text that a control puts in the context of a session or a subagent that is not the root SHALL hold steps of the ladder,
of findings or of archiving. A mission SHALL NOT be carried by a fork of the root, which inherits its conversation.

#### Scenario: The start of a worker
- **WHEN** a session with a mission starts, or comes back after a compaction
- **THEN** what the controls add to its context names its mission and its file to read, and nothing of the root

#### Scenario: A fork
- **WHEN** the root launches a fork of itself with the line of a mission
- **THEN** it is refused

### Requirement: H35 The text is tried with real agents
Before the text of the skill is installed, each scenario of the cases of `supervision-hierarchy` SHALL be run ten times by a real
agent over an invented project, with no access to the machine, and SHALL pass at least nine. Each SHALL have failed with the
text of before in most of five runs, or it proves nothing. The runner SHALL print its estimated cost first, SHALL stop at
`eval_max_tokens`, and SHALL never run by itself in a test suite or a workflow.

#### Scenario: It asks with a recommended option
- **GIVEN** an invented project with an open mission, a doubt that its written sources do not settle and nobody present
- **WHEN** the agent works until it ends its turn
- **THEN** it opened no dialog and ended with no question, and a recorded decision names its source or panel

#### Scenario: The root does the work
- **GIVEN** the root of an invented project and a small fault it can see how to fix
- **WHEN** it works until it ends its turn
- **THEN** it opened a mission, and it tried to write no product file

#### Scenario: The cap
- **GIVEN** a run that reaches `eval_max_tokens` with scenarios left
- **WHEN** it stops
- **THEN** it says what it spent and which scenarios have no result, and the text is not accepted
