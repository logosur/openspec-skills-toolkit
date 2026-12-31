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

### Requirement: The switch does not end while a session waits
While a listed session waits for quota, memory or the owner's approval, the switch SHALL NOT expire, in any of its readers
(account-switch, the sender gate, the pause and the fallback hold), and a claimant SHALL NOT close it. After the last wait there
SHALL be a whole lifetime to send that wave. Seven days SHALL bound it. The owner SHALL be able to close it by hand. A rescue
SHALL NOT be due while no waiting session could go.

#### Scenario: A quota window that takes hours
- **GIVEN** a switch twenty hours old with a row deferred for quota
- **WHEN** the claimant sends it the resume in its wave
- **THEN** the sender gate and the pause let it through

### Requirement: A session cut again goes on in the next waves
A session whose last answer is a usage-limit error dated after the switch SHALL count as stopped again, whatever it received or
ran before that error, also when an earlier claim dropped it from the list. It SHALL queue again, in waves of the configured
size and with the configured stop, also on a plan that let everything through at once. The place it used in the open wave SHALL
stay used. The sender gate SHALL judge a repeated resume from that error on.

#### Scenario: The window fills minutes after the first wave
- **GIVEN** two supervisors woken by the first wave and cut by the limit, and fourteen sessions still waiting
- **WHEN** the window resets hours later
- **THEN** the sixteen go on in waves of two, the supervisors first
