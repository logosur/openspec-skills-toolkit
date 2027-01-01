# helper-switch Specification

## Purpose

TBD - created by archiving change helpers-off-weak-machines. Update Purpose after archive.

## Requirements

### Requirement: What decides whether a supervision uses a helper session
For each of two roles on its own, the closing session and the reports session, a supervision SHALL use such a session or not
by the first of these that applies: the developer's order recorded for that supervision and role; `closer_sessions` or
`reports_sessions` of the config piece `supervision` when it is `on` or `off`; the machine. With any other value the role
SHALL be off when the RAM is `weak_machine_ram_gib` GiB or less (16) or the CPU threads are `weak_machine_threads` or less
(8), and on otherwise. Both SHALL be measured on the machine. A measure that cannot be read SHALL NOT count, and with neither
the role SHALL stay on.

#### Scenario: One measure is enough
- **WHEN** the machine has 64 GiB of RAM and 8 threads, or 16 GiB and 32 threads
- **THEN** both roles are off

#### Scenario: Above both thresholds
- **WHEN** the machine has more than 16 GiB of RAM and more than 8 threads
- **THEN** both roles are on and everything behaves as before this change

#### Scenario: The config settles one of them
- **GIVEN** `reports_sessions` set to `on` and `closer_sessions` left as `auto`
- **WHEN** the machine is under both thresholds
- **THEN** reports sessions are on and closing sessions are off

### Requirement: A command per role shows it, and changes it only on the developer's order
`supervisor-lock closer` SHALL print `CLOSER ON` or `CLOSER OFF`, and `supervisor-lock reports-session` SHALL print
`REPORTS ON` or `REPORTS OFF`, each with what decided it (`order`, `config` or `machine`), the registered session and the
reason. Their `on` and `off` SHALL need `--order` with the developer's words (exit 2 without it), and SHALL be refused with
exit 3, changing nothing, unless the developer typed in the calling session within `presence_min` minutes. The order SHALL
hold for that supervision and that role alone, until the opposite one, and SHALL beat the config and the machine. After an
order the command SHALL print the next step.

#### Scenario: He asks for it in the supervisor's session
- **GIVEN** a low-performance machine and a supervisor in whose session he has just typed that he wants the closing session
- **WHEN** it runs `closer on --order` with his words
- **THEN** `closer` says `CLOSER ON … by=order`, the output names the title to open it with and how to register it, and
  `reports-session` still says `REPORTS OFF`

#### Scenario: Nobody else can ask for it
- **WHEN** `closer on --order` or `reports-session on --order` runs in a session where the newest messages are notices, or
  where he typed hours ago
- **THEN** it exits with 3 and the role stays off

#### Scenario: One supervision at a time
- **GIVEN** an order that turns a role on for one project
- **WHEN** another project of the same machine asks
- **THEN** the answer there does not come from that order

### Requirement: While off, no closing session is opened, registered or missed
While closing sessions are off for a supervision: `beat --closer <id>` SHALL NOT register it, SHALL say `CLOSER OFF` and
exit with 10, and the rest of that beat SHALL count; `start_session` with the title of a closing session SHALL be denied in
the sessions of that project; the finished sessions SHALL be the supervisor's in every control; and no command, hook or
signal SHALL ask the supervisor for the closing session it does not have.

#### Scenario: Beat without a closing session
- **WHEN** a supervisor without a closing session beats
- **THEN** nothing about closing sessions is printed

#### Scenario: Opening one by habit
- **WHEN** a session of the project calls `start_session` with the title of a closing session
- **THEN** the call is denied, and the reason says that the supervisor does the closing and how the developer turns them on

#### Scenario: Another title
- **WHEN** the title is that of the questions session or of ordinary work
- **THEN** the call passes

### Requirement: While off, no reports session is opened, adopted or missed, and the report still arrives
While reports sessions are off for a supervision, the status report SHALL be written at its hours as before, and it SHALL be
the supervisor's to show: from `reports.deliver_grace_min` minutes after its hour, the end of the supervisor's next turn SHALL
ask it to show the stored report, at most twice per report, whether or not a reports session is still registered. No
command, hook, signal, report or notice SHALL say that a reports session is missing, ask to open one, adopt one or ask to
replace a full one. `beat --reports <id>` SHALL NOT register it, SHALL say `REPORTS OFF` and exit with 10, and the rest of
that beat SHALL count. `start_session` with the title of the reports session SHALL be denied in the sessions of that project.

#### Scenario: The report of the hour
- **GIVEN** a supervisor without a reports session, and a report written more than `reports.deliver_grace_min` minutes ago
- **WHEN** a turn of the supervisor ends
- **THEN** the hook asks it to show that report, and once its final message holds it the report counts as delivered by the
  supervisor

#### Scenario: A session with that title is around
- **WHEN** a session of the project that is not registered has the reports title
- **THEN** nothing adopts it

#### Scenario: A resting supervisor
- **WHEN** the report cannot be shown because the supervisor has no turn
- **THEN** nothing wakes it for that, and after `reports.notify_after_min` minutes the desktop notice says that the report
  comes out in the supervisor's session, without calling the reports session missing

### Requirement: A leftover helper ends and is archived
A closing or reports session still registered in a lock where its role is off SHALL be treated as a finished session: the end
of its turn SHALL NOT be held; `open` and `closable` SHALL list it; and nothing SHALL rename it, recycle it, rotate it, give it
Remote Control back, wake it with a report, resume it after an account switch, a pause, a fallback episode or an API error, or
nudge it. `wait-closer` SHALL end with `CLOSER OFF` and exit 0, also when closing sessions are turned off while it waits.
`beat` SHALL tell the supervisor how to finish with it while it stays registered. `beat --closer none` and `beat --reports
none` SHALL unregister it, and a reports session unregistered so SHALL still be asked to be archived until it is.

#### Scenario: Its watcher
- **GIVEN** a closing session waiting in `wait-closer`
- **WHEN** the developer turns closing sessions off
- **THEN** the watcher ends in its next round and tells it to finish what it is closing and not to arm another

#### Scenario: Account switch
- **GIVEN** a leftover closing or reports session cut by the usage limit
- **WHEN** the account changes
- **THEN** it is not in the list of sessions to resume, and the Remote Control it lost is not a difference in the audit

#### Scenario: A reports session woken a moment before
- **GIVEN** a reports session whose turn answers a report with other words
- **WHEN** reports sessions are already off
- **THEN** its turn ends, and the report is the supervisor's to show

#### Scenario: On again
- **GIVEN** the same registered session
- **WHEN** its role is on for that supervision
- **THEN** it is a helper of the supervision again, and all of the above applies to it as before this change
