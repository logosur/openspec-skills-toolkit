## ADDED Requirements

### Requirement: Supervisors wake first, by the lock they own
After an account switch the stopped sessions SHALL be woken in this order: the owners of a supervisor lock and the idle
watchers, then the questions sessions that owe a dialog, then the rest. The owner of a lock SHALL count as a supervisor however
old its heartbeat is. In each class, the sessions of a paused project SHALL go last.

#### Scenario: The limit kept the supervisors from beating
- **GIVEN** sixteen stopped sessions, a plan with little quota and supervisors whose heartbeats are seventeen hours old
- **WHEN** the first wave opens
- **THEN** it takes two supervisors, although the titles of other sessions sort first

### Requirement: A place in a wave is for a row that can go
A row that waits for the approval, or that the owner refused, SHALL NOT take a place in a wave, and SHALL give back the one it
had. The next candidate SHALL be asked and take the place in the same pass. A wave SHALL NOT grow beyond its size.

#### Scenario: The first candidates wait for approval
- **GIVEN** three supervisors whose resume waits for approval
- **WHEN** the first wave opens
- **THEN** the two next supervisors take its places, and the three keep the reason of the approval

#### Scenario: Everything waits
- **GIVEN** a wave in which every row waits for approval
- **WHEN** the owner approves one
- **THEN** it takes a place of that same wave
