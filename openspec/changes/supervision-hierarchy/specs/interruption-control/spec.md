## ADDED Requirements

### Requirement: I1 The first principle of the skill
`SKILL.md` SHALL state, before the hierarchy and before any procedure, that the purpose is to resolve what was specified
unattended, that the developer is interrupted only when his attention is needed and neither the session nor its subagents
can determine whether they can go on safely, and that fear of doing it badly is not a reason. The rule of unattended work
SHALL state the same test, and the other texts SHALL point to it.

#### Scenario: The order of the text
- **WHEN** the installed `SKILL.md` is read from the top
- **THEN** the principle is its first section, the hierarchy its second, and no instruction to ask comes before them

### Requirement: I2 A question needs an admitted reason
A dialog, and a question or buttons at the end of a turn, SHALL be allowed only when every question in it names an open
item of `ask-queue` admitted for one of these reasons: `authorization`, `datum`, `asked`, `radical`, `undetermined` or
`cost`. This SHALL hold in every session, the questions session and sessions without a supervisor included. Repeating a
denied call SHALL NOT admit it. The denial SHALL say how to decide and go on.

#### Scenario: Nothing behind it
- **WHEN** any session opens a dialog that names no item of the queue
- **THEN** it is denied, and the text sends the decision to the written sources, then to the panel

#### Scenario: The questions session
- **GIVEN** the registered questions session and an item without an admitted reason
- **WHEN** it opens a dialog with that item
- **THEN** it is denied

#### Scenario: One of two
- **WHEN** a dialog has one admitted question and one that is not
- **THEN** it is denied, and the one that is not is named

#### Scenario: The same call again
- **GIVEN** a dialog without an admitted item, just denied by any control of questions
- **WHEN** the session opens exactly the same one again
- **THEN** it is denied again

#### Scenario: No supervisor
- **GIVEN** a project without a lock
- **WHEN** its session opens a dialog without an admitted item
- **THEN** it is denied in the same way

### Requirement: I3 Each reason carries its proof
`ask-queue add --reason` SHALL exit 2 and record nothing when the item does not say what the session and its subagents
tried to settle it, or lacks its proof. `authorization`: the sentence that reserves it, found in the file it names, or the
denial of a control. `datum`: where it was looked for. `asked`: his words. `radical`: a unanimous panel and the cost.
`undetermined`: the sources, and a panel that could not determine it. `cost`: the batch of `resume-approval`.

#### Scenario: Afraid of being wrong
- **WHEN** a session adds an item as `undetermined` and no panel was launched in its transcript
- **THEN** it is refused and the text names the panel

#### Scenario: The panel chose
- **GIVEN** a panel in which two of three members voted an option
- **WHEN** the item is added as `undetermined`
- **THEN** it is refused: that option is applied and recorded

#### Scenario: A confirmation
- **WHEN** an item is added whose default is to confirm something already done
- **THEN** it is refused, and the text says where decisions are recorded

#### Scenario: Nothing was tried
- **WHEN** an item is added without what was tried
- **THEN** it is refused, whatever its reason

#### Scenario: A rule that does not say it
- **WHEN** an item is added as `authorization` with a sentence that is not in the file it names
- **THEN** it is refused

#### Scenario: Words he did not write
- **WHEN** an item is added as `asked` with words that are in no message of his in that session
- **THEN** it is refused

### Requirement: I4 Whoever can recommend, decides
An item of reason `undetermined` that marks an option as recommended SHALL be refused: that option is the decision, to be
applied, recorded with its source and how to undo it, and told afterwards. The mark alone SHALL NOT refuse the other
reasons, and removing it SHALL admit nothing.

#### Scenario: A recommended option
- **WHEN** an item or a dialog of reason `undetermined` has an option marked «(Recomendado)» or «(Recommended)»
- **THEN** it is refused and the text says to apply that option and record it

#### Scenario: The same without the mark
- **WHEN** the session removes the mark and no panel failed to determine it
- **THEN** it is still refused, by I3

#### Scenario: A guess of something only he knows
- **GIVEN** an item of reason `datum`
- **WHEN** one of its options is marked as the most likely
- **THEN** it is allowed

#### Scenario: He asked to choose
- **GIVEN** an item of reason `asked`
- **WHEN** its dialog marks the option the session prefers
- **THEN** it is allowed

### Requirement: I5 Presence is not a reason
A recent message of the developer, or a dialog he answered, SHALL never admit a question. It SHALL only decide where an
admitted one is shown: in the session where he is present when it is `asked`, or the `authorization` of something he
ordered there; otherwise in the questions session. An invitation to discuss SHALL NOT count as `asked`.

#### Scenario: He has just written
- **GIVEN** a message of his 90 seconds ago that gives an order
- **WHEN** the session opens a dialog about how to do it, without an admitted item
- **THEN** it is denied

#### Scenario: He answered a dialog long ago
- **GIVEN** `dialog_presence_min: no-limit` and a dialog answered two days ago
- **WHEN** the session opens another without an admitted item
- **THEN** it is denied

#### Scenario: «Debate it with me»
- **GIVEN** a message that invites to discuss what is not clear
- **WHEN** the session has a doubt
- **THEN** it answers in the conversation with the reading it takes and goes on, and a dialog is denied

#### Scenario: His order needs his yes
- **GIVEN** he ordered here a send that another control confirms only with his answer
- **WHEN** the session opens the dialog with its `authorization` item
- **THEN** it is allowed, and the line that says what goes on meanwhile is still required

### Requirement: I6 When an admitted question is shown
`radical` and `cost` SHALL be shown at once. `authorization`, `datum` and `undetermined` SHALL be shown before the final
batch only when they block a piece he ordered and its next step has neither a visible gap nor a provisional value. The age
of a question SHALL NOT bring it forward. Meanwhile only that piece SHALL be parked.

#### Scenario: Old and harmless
- **GIVEN** an admitted item three days old that blocks nothing
- **WHEN** the due questions are listed
- **THEN** it is not among them

#### Scenario: It blocks an order
- **GIVEN** a datum without which the only next step of an ordered piece cannot be taken
- **WHEN** the due questions are listed
- **THEN** it is among them, and the other pieces go on

### Requirement: I7 What was decided is told, not asked
The final batch SHALL have only admitted questions. What was done, decided on his behalf and where it can be seen SHALL be
told on one page: each decision with its reason and how to undo it, those dear to undo first, those that workers took
included. One sentence of his in any session SHALL reopen one. No dialog SHALL ask to confirm it, whether it is right, or
whether he wants something else. Without an admitted question there SHALL be no final batch.

#### Scenario: He changes one
- **GIVEN** the page of ten decisions
- **WHEN** he writes in any session of the project that the third has to be otherwise
- **THEN** it is an order, with a mission of its own, he is asked nothing else, and the register keeps both

#### Scenario: The order of the page
- **GIVEN** a decision that changed the data of a server and nine that change a text
- **WHEN** the page is made
- **THEN** the first one it shows is that of the server, with what undoing it costs

#### Scenario: A decision of a worker
- **GIVEN** a mission whose report names a choice its carrier made
- **WHEN** the root closes the mission
- **THEN** that choice is on the page, with the same fields

#### Scenario: Ten decisions and one authorization
- **GIVEN** a cycle that ends with ten decisions of the supervisor and one hard limit
- **WHEN** the final batch is built
- **THEN** it has one question, and the ten decisions are on the page

#### Scenario: Nothing to ask
- **WHEN** a cycle ends with no admitted item open
- **THEN** no dialog is opened and no questions session is brought back

### Requirement: I8 Other ways of waiting for him
A question or buttons at the end of a turn SHALL pass the test of I2, and the same item SHALL be shown that way once. An
offered session SHALL be denied unless he asked for it, and a plan to approve SHALL be denied unless he put that session
in plan mode. The end of a turn of a supervised session with a question in prose SHALL be held once, also when he is
present.

#### Scenario: Buttons at the end of a turn
- **WHEN** a session without a supervisor ends with buttons to choose what follows
- **THEN** it is denied, and the text says to do the next step or to end with the summary

#### Scenario: The same request in the next turn
- **GIVEN** a turn that ended asking him to sign in to a service, with its `authorization` item
- **WHEN** the next turn ends with the same request and he has not answered
- **THEN** it is denied, and the item stays open in the queue

#### Scenario: He chose plan mode
- **GIVEN** a session that he put in plan mode
- **WHEN** it presents its plan
- **THEN** it is allowed

### Requirement: I9 No text pushes towards asking
A lint SHALL fail when an installed skill, command, rule or hook text tells a session to ask the developer without
pointing to the test of I2. The passages listed in `design.md`, «Texts that push towards asking», SHALL be changed.

#### Scenario: A command that asks which one
- **GIVEN** a command that, without an argument, tells the session to ask which change to summarize
- **WHEN** the lint runs
- **THEN** it fails with the file and line, until the command chooses by a rule and says which one it took

### Requirement: I10 Interruptions are measured
Every dialog SHALL be logged with its session, its reason and its items, allowed or not. The round of the root SHALL show
those of its project since the last one, with the answers equal to the option or default the session had proposed.
An item of a project that was asked with no right to it SHALL be a finding of that round.

#### Scenario: He only confirmed
- **GIVEN** three dialogs of the project, in two of which he chose what had been proposed
- **WHEN** the root does its round
- **THEN** it sees three interruptions, their reasons, and that two were answered as proposed

### Requirement: I11 An error never opens a dialog
When this control fails, or cannot read what it needs, the dialog SHALL be denied, the question SHALL be written in the log
of the control with its text, and the denial SHALL say to apply the default and go on. This SHALL hold also when he is
present: what needs his yes is then said in the message, and not done. `ASK_GATE=off`, set by him, SHALL turn the control
off. An unanswered or dismissed dialog SHALL leave the default in force, and the work SHALL go on.

#### Scenario: The queue cannot be read and he is away
- **WHEN** the store of `ask-queue` is unreadable and a session opens a dialog
- **THEN** it is denied, the log keeps the question and the error, and the round of the root shows both

#### Scenario: The control breaks
- **GIVEN** a control of questions that raises an exception on any input
- **WHEN** the real hook receives a dialog
- **THEN** the hook prints a denial

#### Scenario: The end of a turn
- **WHEN** the same error happens in the control of the end of a turn
- **THEN** the turn ends: holding it would repeat the error for ever

### Requirement: I12 Somebody who did not write it checks it
Before the questions session shows an item, an agent that did not write it SHALL check that it was not answered before, that
no written rule or order settles or forbids it, that its target is neither paused nor asleep by order, and that its proof
says what it claims. The item SHALL keep the verdict, one agent SHALL serve a whole batch, and an item without a
favourable verdict SHALL NOT be shown: it goes back once to its session with what it lacks, and its default holds.

#### Scenario: A good question badly proved
- **GIVEN** an item of reason `datum` that the reader rejects because one place was not looked in
- **WHEN** its session adds that place and that the datum is not there
- **THEN** it is checked again, and it can be shown

#### Scenario: Already answered
- **GIVEN** an item that asks for something he answered a week ago
- **WHEN** the batch is checked
- **THEN** it is closed with that answer and its date, and it is not shown

#### Scenario: A target he put to sleep
- **WHEN** an item offers to wake a session asleep by his order
- **THEN** it is closed without being shown

#### Scenario: The limit of something he ordered here
- **GIVEN** he is present and a control needs his yes for what he has just ordered
- **WHEN** the session opens the dialog of its `authorization` item
- **THEN** no check by another agent is required

### Requirement: I13 One matter is asked once
There SHALL be one open item for each matter, and one for each target of an expensive resume. An item shown and dismissed
SHALL keep its default and come back only if its cost, its target or what it blocks changed. An approval SHALL NOT be spent
by a wake that failed.

#### Scenario: The same test, five times
- **GIVEN** an item about a paid test, dismissed yesterday
- **WHEN** another session adds the same matter with the same cost
- **THEN** it is not shown again, and the command answers with the item that exists

#### Scenario: The wake failed
- **GIVEN** a resume he approved whose sending failed
- **WHEN** it is tried again
- **THEN** he is not asked again

#### Scenario: Five turns that end the same
- **GIVEN** a session that ended five turns with the same request
- **WHEN** the log is read
- **THEN** he saw it once

### Requirement: I14 It is tried against the questions that were really asked
`cases/interruptions.json` SHALL hold the patterns of the questions collected in the audit, rewritten and anonymous, each
with the verdict it must get and the requirement that gives it. Every case SHALL get its verdict. Over the collected set,
read as in `design.md` (D15), the control SHALL NOT stop more than 8 % of the needed questions nor let through more than
25 % of the needless ones, and no needed question with its proof complete SHALL be denied by the code.

#### Scenario: The cases
- **WHEN** the real hook and command receive each case of the file
- **THEN** those marked `allow` are allowed and those marked `deny` are denied by the requirement they name

#### Scenario: A change that makes it stricter
- **GIVEN** a later change of the control that denies any question with a recommended option
- **WHEN** the cases run
- **THEN** the run fails and names the needed questions it stopped

#### Scenario: Nothing private
- **WHEN** a case is added with a name of a project, a person, an account or words of the developer
- **THEN** the privacy check of the repository fails
