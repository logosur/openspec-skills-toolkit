## MODIFIED Requirements

### Requirement: One definition of unattended work and of when he is interrupted
`global/rules/desatencion-sin-preguntas.md` SHALL be the only text that defines unattended work and when the developer is
interrupted; other rules, skills and hook texts SHALL point to it. He SHALL be interrupted only when his attention is
needed and neither the session nor its subagents can determine whether they can go on safely. Seriousness, importance,
urgency, presence and fear of being wrong are not criteria. The admitted reasons are those of `interruption-control`.

#### Scenario: The three outcomes
- **WHEN** a session applies the test
- **THEN** what is not allowed is not done, is noted and stops nothing else; a question with an admitted reason is shown when
  `interruption-control` says; anything else is decided, noted and told

#### Scenario: A delicate technical choice
- **WHEN** a session calls a choice important and no written rule reserves it to him
- **THEN** the rule sends it to the documented sources or the panel, and the work goes on

#### Scenario: Doubt about seriousness
- **WHEN** no concrete sign puts an action in a category of the list and the session only doubts how serious it is
- **THEN** the rule treats it as a decision, not as a hard limit

#### Scenario: A legal, fiscal, identity or contact datum is missing
- **WHEN** a piece needs one and no document has it
- **THEN** a visible gap is left, noted with the default of leaving it, and no provisional value is written

#### Scenario: A hard limit in unattended work
- **WHEN** the next step of a piece is a hard limit without an authorization that names it
- **THEN** the step is not done or worked around, it is noted with the default of not doing it, and only that piece is parked

### Requirement: Presence does not turn a decision into a question
The rule SHALL define once when he is present. Being present SHALL admit no question: it only lets an admitted one be shown
in that session, when he asked to choose or when something he ordered there needs his yes. Before it opens, what does not
depend on the answer SHALL be running or finished.

#### Scenario: An order that a control stops
- **GIVEN** he orders in a session something that a control wants confirmed, while other work of the session is pending
- **WHEN** the session asks him
- **THEN** the other work was launched first, and only what he ordered waits for the answer

#### Scenario: An order with two readings
- **GIVEN** he is present and his order can be read in two ways
- **WHEN** the session has to choose
- **THEN** it takes the most likely one, says which in one line and goes on
