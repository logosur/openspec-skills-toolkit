## ADDED Requirements

### Requirement: What decides whether a supervision uses a closing session
A supervision SHALL use a closing session or not by the first of these that applies: the developer's order recorded for
that supervision; `closer_sessions` of the config piece `supervision` when it is `on` or `off`; the machine. With any other
value, closing sessions SHALL be off when the RAM is `closer_weak_ram_gib` GiB or less (16) or the CPU threads are
`closer_weak_threads` or less (8), and on otherwise. Both SHALL be measured on the machine. A measure that cannot be read
SHALL NOT count, and with neither they SHALL stay on.

#### Scenario: One measure is enough
- **WHEN** the machine has 64 GiB of RAM and 8 threads, or 16 GiB and 32 threads
- **THEN** closing sessions are off

#### Scenario: Above both thresholds
- **WHEN** the machine has more than 16 GiB of RAM and more than 8 threads
- **THEN** closing sessions are on and everything behaves as before this change

#### Scenario: The config settles it
- **GIVEN** `closer_sessions` set to `on`
- **WHEN** the machine is under both thresholds
- **THEN** closing sessions are on

### Requirement: A command shows it, and changes it only on the developer's order
`supervisor-lock closer` SHALL print `CLOSER ON` or `CLOSER OFF`, what decided it (`order`, `config` or `machine`), the
registered closing session and the reason. `closer on` and `closer off` SHALL need `--order` with the developer's words
(exit 2 without it), and SHALL be refused with exit 3, changing nothing, unless the developer typed in the calling session
within `presence_min` minutes. The order SHALL hold for that supervision alone, until the opposite one, and SHALL beat the
config and the machine. After an order the command SHALL print the next step.

#### Scenario: He asks for it in the supervisor's session
- **GIVEN** a low-performance machine and a supervisor in whose session he has just typed that he wants the closing session
- **WHEN** it runs `closer on --order` with his words
- **THEN** `closer` says `CLOSER ON … by=order`, and the output names the title to open it with and how to register it

#### Scenario: Nobody else can ask for it
- **WHEN** `closer on --order` runs in a session where the newest messages are notices, or where he typed hours ago
- **THEN** it exits with 3 and closing sessions stay off

#### Scenario: One supervision at a time
- **GIVEN** an order that turns them on for one project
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

### Requirement: A leftover closing session ends and is archived
A closing session still registered in a lock whose closing sessions are off SHALL be treated as a finished session:
`wait-closer` SHALL end with `CLOSER OFF` and exit 0, also when they are turned off while it waits; the end of its turn
SHALL NOT be held for a watcher; `open` and `closable` SHALL list it; and nothing SHALL rename it, recycle it, give it
Remote Control back, resume it after an account switch, a pause, a fallback episode or an API error, or nudge it. `beat`
SHALL tell the supervisor how to finish with it while it stays registered, and `beat --closer none` SHALL unregister it.

#### Scenario: Its watcher
- **GIVEN** a closing session waiting in `wait-closer`
- **WHEN** the developer turns closing sessions off
- **THEN** the watcher ends in its next round and tells it to finish what it is closing and not to arm another

#### Scenario: Account switch
- **GIVEN** a leftover closing session cut by the usage limit
- **WHEN** the account changes
- **THEN** it is not in the list of sessions to resume, and the Remote Control it lost is not a difference in the audit

#### Scenario: On again
- **GIVEN** the same registered session
- **WHEN** closing sessions are on for that supervision
- **THEN** it is a helper of the supervision again, and all of the above applies to it as before this change
