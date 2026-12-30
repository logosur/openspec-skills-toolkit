# skill-every-session

## ADDED Requirements

### Requirement: SE1 Every tool that acts waits for the skill
Where `supervised-session-skills` holds a session until it loads its skills, it SHALL hold every tool except those of a written
list that only read or are needed to load, to ask or to stop: the reading tools, `Skill`, `ToolSearch`, `AskUserQuestion`, plan
mode, the to-do list and stopping its own tasks. `Task` and `Agent` start agents and SHALL be held. A tool that nobody listed SHALL be held.

#### Scenario: A browser before the skill
- **GIVEN** a session of a supervised project that has not loaded the skill
- **WHEN** it clicks in a browser, publishes a page or archives a session
- **THEN** it is denied, with the skill to load; after loading it, the same call passes

#### Scenario: A tool nobody listed
- **GIVEN** a connector tool that is not known
- **WHEN** that session calls it
- **THEN** it is denied

#### Scenario: What is needed to get out
- **GIVEN** the same session
- **WHEN** it calls `Skill`, `ToolSearch`, `AskUserQuestion`, plan mode, or stops a task of its own
- **THEN** it passes

#### Scenario: Only reading
- **GIVEN** the same session
- **WHEN** it reads a file, or lists or reads through a connector
- **THEN** it passes

#### Scenario: The matcher and the code
- **GIVEN** the installed hook entry
- **WHEN** it is compared with the list of the code
- **THEN** every tool that the code would hold reaches the hook, and so does `Skill`, whose call is the proof

### Requirement: SE2 The skill active in one session, without a lock
A project where a session loaded one of the required skills, with no lock that still supervises, SHALL count as under that skill for
24 hours after the last message of that session. Its other sessions SHALL be told to load that skill, for their own order and
without taking a lock or pending work, and be held like in SE1, and once at the end of the turn, until they do. `skill_without_lock: false` SHALL turn this off.

#### Scenario: Active without a lock
- **GIVEN** a project without a lock where one session loaded the multi-agent skill an hour ago
- **WHEN** another session of that project gets a message and goes to edit
- **THEN** it is told to load that one, held until it does, and the text says to take no lock and no pending work

#### Scenario: A lock from two days ago
- **GIVEN** a lock whose last beat is of 48 hours ago and a session that loaded the skill an hour ago
- **WHEN** another session works
- **THEN** it is held as if there were no lock

#### Scenario: Silent for a day
- **GIVEN** that the session with the skill has had no message for more than 24 hours
- **WHEN** another session works
- **THEN** nothing is asked of it

#### Scenario: Turned off
- **GIVEN** `skill_without_lock: false`
- **WHEN** another session of a project without a lock works
- **THEN** nothing is asked of it, and SE1 is the same for the projects with a lock

### Requirement: SE3 It never cuts work nor closes the way out
A session that is in the middle of a turn when its project starts to count SHALL be held only from its next message. A skill
that cannot be loaded there SHALL NOT be asked for. After the session calls `Skill` for what it lacks it SHALL NOT be held again for it until `/clear`.
An error SHALL let the call pass and be logged.

#### Scenario: In the middle of a deploy
- **GIVEN** a session that is merging and deploying in a project without a lock
- **WHEN** another session loads the skill
- **THEN** the first one ends its turn without being held

#### Scenario: Cleared
- **GIVEN** a session that loaded the skill
- **WHEN** it is cleared with `/clear`, and another one is compacted
- **THEN** the first one is held until it loads it again, and the second one is not

#### Scenario: Not installed
- **GIVEN** a required skill that is not installed or that only a person can call
- **WHEN** a session works
- **THEN** it is not held for that skill

#### Scenario: Only words
- **GIVEN** a session that writes that it loaded the skill, with no call in its transcript
- **WHEN** it acts
- **THEN** it is still held

### Requirement: SE4 It hangs from no experiment
This control SHALL NOT read any file, key or state of `message-triage`. It SHALL act the same with that module on, in
`observe`, off, or not installed.

#### Scenario: The experiment is turned off
- **GIVEN** a session without the skill in a supervised project
- **WHEN** `message-triage` is on, in `observe`, off and left out of the install
- **THEN** the session is held in the four cases, with the same text

### Requirement: SE5 The exemptions stay
The owner of the lock, a subagent, a headless run, the usage session and a project that follows the reserve provider SHALL NOT
be held, as today.

#### Scenario: The owner of the lock
- **GIVEN** the session that holds the lock
- **WHEN** it uses a browser
- **THEN** this control does not hold it: its own one already asks for the proof

#### Scenario: A subagent
- **GIVEN** a subagent of a session without the skill
- **WHEN** it uses a connector
- **THEN** it is not held
