## ADDED Requirements

### Requirement: H36 The doubtful cases are decided with what was counted
In the session of a root that denies, an inline program SHALL be denied only when its text shows a sign of writing or of
running another program. Any other doubtful class (H37) SHALL be denied only when its report has 50 or more cases and, read
one by one by somebody who did not write the control, no more than one in twenty of them was harmless. What passes SHALL
still be counted. An error of the control SHALL let the call through and be a finding of the next round.

#### Scenario: An inline program that reads
- **WHEN** the root runs an inline program that only opens files to read and prints
- **THEN** it passes and is counted

#### Scenario: An inline program that writes
- **WHEN** its text opens a file to write, or starts another program
- **THEN** it is denied, and the text says to open a mission or to use a command that only reads

#### Scenario: A class that is mostly harmless
- **GIVEN** a class with 60 counted cases, 20 of them harmless
- **WHEN** the root runs one more
- **THEN** it passes

#### Scenario: A commit of its own register
- **WHEN** the root commits only files of its supervision folder
- **THEN** it passes, whatever was decided for the class

### Requirement: H12 The death of a carrier loses nothing and is not missed
A mission whose carrier has no process, or ended without `done`, SHALL be `orphan`. A new root process SHALL be told its
orphans before anything else, and replacing one SHALL need no order first. `mission resume` SHALL print the stored brief and, read from disk, the last commit, the open
tasks, the uncommitted files and the jobs still running. A second carrier SHALL be refused while the first is alive.

#### Scenario: The root's process dies
- **GIVEN** a mission carried by a subagent with two commits and one uncommitted file
- **WHEN** the root starts again with another process
- **THEN** its first context names the orphan, and `mission resume` names both commits and the file

#### Scenario: Stopped by a limit
- **GIVEN** a session that carries a mission, stopped half way by a limit of the plan that has ended
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> orphan`, although the session never said anything

#### Scenario: The next carrier
- **WHEN** another subagent is recorded for that orphan
- **THEN** it keeps the mission, the worktree, the branch and the deadline, and the first is in `past_carriers`

#### Scenario: The first one is only slow
- **GIVEN** a subagent whose transcript was written a minute ago
- **WHEN** a second carrier is recorded
- **THEN** it is refused

### Requirement: H40 Branches and worktrees without a mission are findings
A linked worktree or a branch with commits of the last `branch_recent_days` that belongs to the project and to no mission
SHALL be a `NOMISSION` finding, settled as in H7. The observed rows of `supervision-inventory` SHALL take owner, mission,
finish and deadline from the mission by its identifier and never write them, and the same thing SHALL be announced once,
by the mission side when it has one.

#### Scenario: A branch nobody owns
- **GIVEN** a branch with commits of yesterday, no session and no mission
- **WHEN** the watcher of the root looks
- **THEN** it gives `NOMISSION branch <name>` once

#### Scenario: Both registers see it
- **GIVEN** a session with a mission that the inventory also lists
- **WHEN** both look
- **THEN** the row shows the mission of the record, and one line at most is printed

### Requirement: H41 A mission that nobody finishes is changed, not handed over again
After `max_carriers` carriers without a finish, `mission step` SHALL refuse another replacement until a recorded decision of
a panel redefines, splits or parks the mission. A mission older than `mission_review_days` SHALL be checked once against its
source: whether it is still what was ordered.

#### Scenario: The third carrier fails
- **GIVEN** `max_carriers` is 3 and the third one passed the hour of its order
- **WHEN** the root tries to give the mission to a fourth
- **THEN** the command refuses and asks for the decision of a panel

#### Scenario: The order changed
- **GIVEN** a mission of a week ago whose source he changed since
- **WHEN** its review comes
- **THEN** the root redefines or closes it, with the new source
