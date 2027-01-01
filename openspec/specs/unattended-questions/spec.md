# unattended-questions Specification

## Purpose

Defines once what unattended work is and when the developer may be interrupted, and makes the controls follow it: presence does
not turn a decision into a question, a dialog says what goes on meanwhile, and no denial tells a session to wait. It exists
because sessions stopped on questions that they could settle, and said that work went on when none had been launched.

## Requirements

### Requirement: One definition of unattended work and of when he is interrupted
`global/rules/desatencion-sin-preguntas.md` SHALL be the only text that defines unattended work and when the developer is
interrupted; other rules, skills and hook texts SHALL point to it. It SHALL give a test answered in order, in which
seriousness, importance, urgency and fear of being wrong are not criteria.

#### Scenario: The three outcomes
- **WHEN** a session applies the test
- **THEN** what is not allowed is not done, is noted and stops nothing else; a unanimous radical course, the partial batch and
  an expensive resume are asked now in the questions session; anything else is decided, noted and told in the final batch

#### Scenario: A delicate technical choice
- **WHEN** a session calls a choice important and no written rule makes it a hard limit or an early question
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
The rule SHALL define once when he is present, and SHALL allow a dialog in a session he is present in only when he asked to be
asked, when something he ordered there needs his yes, or for an early question of a project without a supervisor. Before it opens, what does not depend on the answer SHALL be running or finished.

#### Scenario: An order that a control stops
- **GIVEN** he orders in a session something that a control wants confirmed, while other work of the session is pending
- **WHEN** the session asks him
- **THEN** the other work was launched first, and only what he ordered waits for the answer

### Requirement: A dialog says what goes on while it waits
The ask gate SHALL deny an `AskUserQuestion` it would otherwise allow when none of its questions carries, on a line of its own,
`Mientras tanto: …` or `Meanwhile: …` that names work, or that says nothing goes on and gives a reason. The denial SHALL say
to check that the question is his, to launch or finish independent work, and to repeat the question with the line. The
questions session, the kill switch and a call without question text SHALL NOT be held. The gate SHALL fail open.

#### Scenario: The words inside a sentence
- **WHEN** a question says "¿Azul? Mientras tanto: sigue la web" on one line
- **THEN** it is denied, because that is no line of its own

#### Scenario: The kill switch and the supervisor
- **WHEN** the ask gate is switched off and the supervisor asks
- **THEN** the dialog opens, as in any other session

#### Scenario: No line
- **WHEN** a session he is typing in opens a dialog without the line
- **THEN** it is denied and logged `deny-undeclared`, each time

#### Scenario: Nothing can go on
- **WHEN** the line is "Mientras tanto: nada, porque todo lo demás ya está hecho"
- **THEN** the dialog opens

#### Scenario: Nothing, without a reason
- **WHEN** the line is "Mientras tanto: nada"
- **THEN** it is denied

#### Scenario: The questions session
- **WHEN** the questions session opens a dialog without the line
- **THEN** the dialog opens

#### Scenario: He is away
- **WHEN** a dialog with the line is opened by a session he is not in
- **THEN** it is denied as before

### Requirement: A claim that work goes on is compared with what was launched
When the line names work and the transcript of a session that is not the supervisor shows nothing launched in the background
in the last two hours that has not ended, the gate SHALL deny the dialog once, and SHALL let a retry within ten minutes pass.

#### Scenario: Nothing launched
- **WHEN** the line says that work goes on and the session launched nothing
- **THEN** the first dialog is denied and logged `deny-unlaunched`, and its retry opens

#### Scenario: The log cannot be written
- **WHEN** the same happens and the denial cannot be recorded
- **THEN** the dialog opens, because the retry could not be told from the first time

#### Scenario: An agent is running
- **WHEN** the session launched an agent that has not reported its end
- **THEN** the dialog opens

#### Scenario: A refused call proves nothing
- **WHEN** the only launch in the transcript was denied by a hook
- **THEN** the dialog is denied once

### Requirement: No denial tells a session to stop on a dialog
The bypass denial of the cross-project gate SHALL say that only the send stops, that independent work is launched or finished
before any dialog, and that the dialog carries the line. It SHALL NOT allow anything it denied before. The hook that presents
the questions a session queued itself SHALL tell it to launch what he has just asked for before presenting them.

#### Scenario: Denied send
- **WHEN** the gate denies a send in bypass mode
- **THEN** its text names independent work before it names the dialog

### Requirement: The same line does not hide or invent a repeated question
The line, with the lines its sentence wraps onto, SHALL be ignored when a question is compared with the ones already answered in
the session. Context glued under it SHALL count as part of the question.

#### Scenario: Two different questions with the same line
- **WHEN** a short question was answered and a different one carries the same line
- **THEN** the second is not denied as a duplicate

#### Scenario: A line that wraps
- **WHEN** the declaration takes two lines and a different question carries the same two
- **THEN** the second question is not denied as a duplicate

#### Scenario: Context glued under the line
- **WHEN** the line, a sentence of context and «¿Cuál prefieres?» were answered, and the same comes with other context
- **THEN** the second question is not denied as a duplicate, and with the same context it is

#### Scenario: The same question with the line first
- **WHEN** a question already answered is asked again, with the line before it
- **THEN** it is denied as a duplicate
