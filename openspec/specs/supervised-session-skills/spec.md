# supervised-session-skills Specification

## Purpose

TBD - created by archiving change supervised-session-skills. Update Purpose after archive.

## Requirements

### Requirement: A supervised work session loads its skills before it works
While a supervision lock is live, a session of its project, or a child of its owner in another folder, SHALL be denied the
work tools until it has loaded every installed skill of `supervised_session_skills`. The denial SHALL name the supervisor,
the missing skills and the reference of the supervised role, and SHALL say not to take the lock.

#### Scenario: A session the supervisor did not open
- **GIVEN** a project with a supervisor and a session opened by hand in its folder
- **WHEN** it calls Bash without having loaded the skills
- **THEN** the call is denied, and it passes once both skills are loaded

#### Scenario: Never held
- **WHEN** the caller is the supervisor, a subagent, a headless run, a session nobody supervises or one of a project in
  fallback mode
- **THEN** nothing is denied

### Requirement: A helper session loads the supervision skill in its own role
The questions, closing and reports sessions SHALL be held until they load `supervisa-sesiones`, and SHALL NOT be asked for
another skill. The text SHALL name the reference of their role. The question dialog SHALL never be held, and a report
already delivered SHALL NOT count as failed because of this control.

#### Scenario: Questions session
- **WHEN** the questions session calls Bash without the skill
- **THEN** the denial names `f5-decisiones.md`, and a call to AskUserQuestion passes

#### Scenario: Reports session
- **GIVEN** a reports session that wrote its report without having loaded the skill
- **WHEN** its turn ends
- **THEN** the report counts as delivered, and the turn is held once to load the skill and repeat the report

### Requirement: The session is told, once per moment
While a skill is missing, the session SHALL be told at its start and with every message, and the end of its turn SHALL be
held once, in the same block as the other reasons to hold it. A cleared session SHALL be told again; a compacted one SHALL
NOT.

#### Scenario: Second attempt to stop
- **WHEN** the turn ends again after having been held
- **THEN** this control does not hold it

### Requirement: The supervisor sees who has not loaded them
`supervisor-lock sessions` SHALL end the row of a session that lacks a skill of its role with `SINSKILL`. The other columns
and the JSON output SHALL NOT change. It SHALL also list an open app session whose folder no longer exists (a removed
worktree) when the checkout it started from (`originCwd`) belongs to the project; the commands that close, release or wake
sessions SHALL NOT see it through this.

#### Scenario: A session whose worktree was removed
- **GIVEN** an open session of the project whose recorded folder no longer exists and that has not loaded the skills
- **WHEN** the census runs
- **THEN** it has a row ending in `SINSKILL`, and `supervisor-lock open` does not list it

#### Scenario: Loaded before the control existed
- **GIVEN** a session whose transcript shows both skills loaded
- **WHEN** the census runs
- **THEN** its row carries no mark

#### Scenario: Loaded before the supervised role existed
- **GIVEN** a transcript whose load of `supervisa-sesiones` is older than the installed `reference/sesion-supervisada.md`
- **WHEN** the census runs or the session calls a work tool
- **THEN** that load does not count, and the session is asked to load the skill again

### Requirement: The control never breaks a session
Any error SHALL let the call through and be logged. An empty `supervised_session_skills` SHALL turn the control off.

#### Scenario: Broken library
- **WHEN** the library cannot be loaded
- **THEN** the hook prints nothing and exits 0
