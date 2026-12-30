# test-strength

## ADDED Requirements

### Requirement: TS1 The red run comes before the code
For a feature, and for a small fix that changes behaviour, the failing run SHALL be recorded by the tool before the first
change to the product. For a feature it SHALL cover the scenarios of the change, those of failure and those combined
included; for a small fix, the fault. A scenario without a failing test SHALL need a reason that the acceptor accepts. A run
told by somebody SHALL NOT count.

#### Scenario: Code first
- **GIVEN** a piece whose first recorded red run is later than its first change to the product
- **WHEN** it is checked
- **THEN** it is refused, and the reason gives both times

#### Scenario: The red run is asked for with the code already there
- **GIVEN** a working copy with changed product files
- **WHEN** the red run is recorded
- **THEN** it is refused

#### Scenario: Only the good cases fail first
- **GIVEN** a red run without the scenarios of failure, and a reason of the author
- **WHEN** the acceptor does not accept the reason
- **THEN** the piece is rejected

#### Scenario: The code of a second task
- **GIVEN** a change of several tasks, with the first already written and accepted by its tests
- **WHEN** the red run of the second is recorded
- **THEN** it counts for the scenarios of the second only

#### Scenario: A small fix
- **GIVEN** a small fix of a fault
- **WHEN** a test that shows the fault is recorded as failing, and then the code is changed
- **THEN** the red run counts, with no figures; none is needed when its voters said that no behaviour changes (`feature-or-fix-by-vote`, RV9)

### Requirement: TS2 The tests fail without the change
The changed tests SHALL be run on the product as it was before the change, and SHALL fail there; and on the accepted commit,
where they SHALL pass. Tests that fail there because they could
not be loaded SHALL be told apart in the record.

#### Scenario: Tests that pass without the code
- **GIVEN** a change whose new tests pass on the old product
- **WHEN** the strength is measured
- **THEN** there is no red run and the piece is not accepted

#### Scenario: No changed test
- **GIVEN** a change of behaviour without a test
- **WHEN** the strength is measured
- **THEN** the reason says that no test of the change was found

#### Scenario: Same behaviour, other code
- **GIVEN** a change that the acceptor declares, with a reason, to change no behaviour
- **WHEN** the tests pass before and after it and notice the faults of the changed lines
- **THEN** no red run is needed and the record says so

### Requirement: TS3 Three figures on what changed
Strength SHALL be measured only on changed behaviour. Items of the order and scenarios of the change exercised by a test that
the acceptor names for each and that notices a fault in the changed code: 100 %. Changed lines and branches run: 95 % or
more. Injected faults noticed: 95 % or more, and each one that survives listed with a reason and answered by the acceptor.
A project MAY ask for more than 95 %, never for less.

#### Scenario: A survivor nobody explained
- **GIVEN** 97 % of the faults noticed and a survivor without a reason
- **WHEN** the verdict is recorded
- **THEN** it is refused and names the survivor

#### Scenario: Below the threshold
- **GIVEN** 94 % of the changed branches run
- **WHEN** the verdict is recorded
- **THEN** the piece is rejected, whatever the items say

#### Scenario: A project lowers the threshold
- **GIVEN** a project whose declaration asks for 80 %
- **WHEN** the strength is measured
- **THEN** 95 % is asked for, and the record says that the declaration was not followed

#### Scenario: Code that runs as another process
- **GIVEN** a script that its test starts as a command
- **WHEN** the strength is measured in this repository
- **THEN** its lines count as run and its faults as noticed

#### Scenario: An item without a test
- **GIVEN** an item that changes executable lines, met by real use, for which no test is named
- **WHEN** the verdict is recorded
- **THEN** the first figure is below 100 % and the piece is rejected

### Requirement: TS4 The figures cannot be raised without checking
A test that notices no fault SHALL raise no figure. What the reports leave out SHALL count against: a changed file that is
missing, a changed line with a mark that excludes it, an ignored fault. A change without executable lines SHALL say «not
applicable».

#### Scenario: A test that only reads a text
- **GIVEN** a scenario whose only test reads a file and runs no changed code
- **WHEN** the strength is measured
- **THEN** the scenario is not exercised

#### Scenario: Tests without assertions
- **GIVEN** tests that call every changed line and assert nothing
- **WHEN** the strength is measured
- **THEN** none of the three figures goes up

#### Scenario: Lines hidden from the measure
- **GIVEN** a changed line marked to be left out of the coverage, or a changed file that no report names
- **WHEN** the strength is measured
- **THEN** those lines count as not run

#### Scenario: A sample too small
- **GIVEN** a report with fewer faults than the lower of 100 and a third of the changed executable lines
- **WHEN** the strength is measured
- **THEN** it is refused, unless the report says that no more are possible

### Requirement: TS5 A project without a tool has a requirement missing
A project that declares no tool SHALL be told «strength not measured» and that a requirement is missing, in the record and in
the pending work of its supervisor, with a deadline. It SHALL deliver, with every listed situation proven all the same. A
declared tool that is missing, fails, does not finish or writes a report that cannot be read SHALL stop the acceptance. The
declaration and the runner SHALL be those from before the piece.

#### Scenario: No tool declared
- **GIVEN** a project without a declaration
- **WHEN** an otherwise complete piece is integrated
- **THEN** it goes ahead and the line says that the strength was not measured

#### Scenario: The deadline to declare one passes
- **GIVEN** a project whose missing tool is past its deadline
- **WHEN** the pending work is listed
- **THEN** it comes out as overdue, each time, until one is declared

#### Scenario: The declared tool is missing or crashes
- **GIVEN** a declared command that does not exist, or that ends with an error
- **WHEN** the strength is measured
- **THEN** the piece is not accepted, and the reason gives the command and the end of its output

#### Scenario: The piece changes its own measure
- **GIVEN** a piece that deletes the declaration, or edits the runner
- **WHEN** the strength is measured
- **THEN** the ones from before the piece are used

#### Scenario: No tool and a situation without proof
- **GIVEN** a project without a tool and one scenario of the change that nobody exercised
- **WHEN** the piece is checked
- **THEN** it is refused: the 100 % of listed situations does not depend on the tool

### Requirement: TS6 A heavy measure runs where the project runs its heavy work
The measure SHALL be possible on another machine and its result SHALL come back bound to the commit. A result of another
commit, or of a run that failed, SHALL not count. The gate itself SHALL never start a measure.

#### Scenario: Measured in the cloud
- **GIVEN** a finished cloud run of the strength suite on the accepted commit
- **WHEN** the acceptor takes its result
- **THEN** the three figures and the survivors are those of the run

#### Scenario: Measured on another commit
- **GIVEN** a green run of the commit before
- **WHEN** the acceptor takes its result
- **THEN** it is refused and names both commits

### Requirement: TS7 The combinations are listed
A requirement with two or more conditions that can meet SHALL have in the specification a table of their combinations, of
success and of failure. Each row SHALL have a test, or a reason why it cannot happen or repeats another one, that the
acceptor accepts. With more than three conditions, every pair of values SHALL be in some row.

#### Scenario: A combination in silence
- **GIVEN** a requirement with two conditions and a table without the row where both fail
- **WHEN** the specification is reviewed, or the piece is checked
- **THEN** the missing row is named, and the piece is not accepted until it has a test or a reason

#### Scenario: A reason that is not accepted
- **GIVEN** a row left out because it is unlikely
- **WHEN** the acceptor reads it
- **THEN** it can refuse it, and then the row needs its test

### Requirement: TS8 The tests and the specification say the same
Each scenario of the change SHALL name its tests, and each new test SHALL answer to a scenario. One without the other SHALL
be named before the code is written and again when the piece is checked.

#### Scenario: A test that no scenario asks for
- **GIVEN** a new test of a behaviour that the specification does not say
- **WHEN** the piece is checked
- **THEN** it is named: either the behaviour enters the specification or the test goes

#### Scenario: A scenario without a test
- **GIVEN** a scenario that names no test, or one that does not exist
- **WHEN** the red run is recorded
- **THEN** it is named, and the red run does not cover it
