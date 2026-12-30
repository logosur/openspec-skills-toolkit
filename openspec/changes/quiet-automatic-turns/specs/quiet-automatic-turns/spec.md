## ADDED Requirements

### Requirement: QT1 Whoever opened the turn decides how the session speaks

At the start of every turn the `quiet-turns` hook SHALL work out who opened it and add the matching order to the prompt. A
turn is automatic when it was opened by a task notification, a watcher signal, a message or a brief from another session, a
scheduled task or a continuation the app sends by itself. It is his when he typed or spoke. When the opener cannot be told,
the hook MUST NOT ask for silence without first asking to answer him if he has written.

#### Scenario: QT1.1 An automatic turn

- **GIVEN** a session whose previous turn ended
- **WHEN** any of the automatic openers above opens a turn, with or without a system reminder in front
- **THEN** the session is told to write nothing visible, neither between tool calls nor to close, and that one word is enough
  if the app insists on a text, a word that claims nothing
- **AND** what it was going to tell goes to the register

#### Scenario: QT1.2 The developer types

- **WHEN** he types a message
- **THEN** the session is told to answer in full and without step-by-step commentary, and is not told to be silent
- **AND** the order says that after the answer the rest of the turn follows the rule of an automatic one, with its five words

#### Scenario: QT1.3 The developer speaks

- **WHEN** his message comes from a voice call, marked by the app's reminder or by its first words
- **THEN** the order also asks for a shorter answer, still complete

#### Scenario: QT1.4 A notification lands while the session is answering him

- **GIVEN** a turn he opened, or in which he wrote or answered a dialog, that has not ended
- **WHEN** a task notification arrives and no message of the session came after his
- **THEN** the session is told to finish answering him, and is not told to be silent
- **AND** when he already has an answer, it is told so: silent until the closing, which is free, with its five words

#### Scenario: QT1.5 He writes in the middle of an automatic turn

- **WHEN** his message arrives while an automatic turn is running
- **THEN** the turn becomes his: the full-answer order is given and no later notice in that turn asks for silence

#### Scenario: QT1.6 A compaction in the middle of a turn

- **WHEN** the conversation is compacted while a turn is running
- **THEN** the order of that turn is given again: automatic, his and not answered, or his and answered

#### Scenario: QT1.7 A Stop hook sends an automatic turn back

- **GIVEN** no prompt event fires when a Stop hook sends the turn back
- **WHEN** a supervision or hand-back block does it in an automatic turn
- **THEN** its reason ends by asking to close without a visible text
- **AND** a reason that asks for an answer to him or for the ordered report does not carry that ending

#### Scenario: QT1.10 A turn that ends without any text

- **WHEN** an automatic turn ends without a visible text
- **THEN** nothing of the toolkit sends it back for that, and the count does not call it a breach
- **AND** when the app sends it back to ask for a text, a closing of up to five words that claims nothing is counted apart and is
  not a breach

#### Scenario: QT1.11 He asks how things are going

- **WHEN** he asks for the state in any words
- **THEN** the order of his turn asks for the state of that moment, in a few sentences and at once, not for a report

#### Scenario: QT1.8 Who receives no order

- **WHEN** the prompt belongs to a subagent, to a headless run or to the session that delivers the ordered status report
- **THEN** the hook adds nothing

#### Scenario: QT1.9 The opener cannot be told

- **GIVEN** a turn is running and its opener is outside what was read
- **WHEN** an automatic notice arrives
- **THEN** the order first says to answer him in full if he has written in this turn

#### Scenario: QT1.12 Where it acts

- **GIVEN** the configuration piece `quiet-turns`, that ships with no project
- **WHEN** a turn opens in a project that it does not name
- **THEN** the hook adds nothing, records nothing and changes no Stop reason, and `quiet-turns count` works all the same
- **AND** `*` names every project, and a list that cannot be read names none and is recorded as an error

### Requirement: QT2 Bad news is never silenced

The silence order SHALL always carry its five exceptions, each written once and in at most two sentences after its word: a
whole piece he ordered is accepted (`Terminado:`), a failure affects him and the session cannot solve it (`Fallo:`), only he
can decide something (`Decisión:`), something he was told was false (`Corrección:`), or something he was promised will not be
met (`Incumplimiento:`). They are allowed at any point of the turn.

#### Scenario: QT2.1 A failure in an automatic turn

- **WHEN** a session declares a failure, a decision, a correction or an unmet promise in two sentences, between tools or at the end
- **THEN** it counts as an exception and not as a breach

#### Scenario: QT2.2 A failure told at length

- **WHEN** the declared text has more than two sentences
- **THEN** it counts as an exception and as too long, and the notice says that telling it was right and only its length was not

#### Scenario: QT2.3 A session is told about its breaches

- **WHEN** the notice with its count is added
- **THEN** the same text says that a failure that affects him is always told

#### Scenario: QT2.4 A failed task and a silent close

- **WHEN** a turn opened by a failed task ends without a declared failure
- **THEN** it is counted apart, and the next automatic order asks once to check whether that failure affects him

#### Scenario: QT2.5 The hook fails

- **WHEN** the hook raises an error, or its library, its state or the transcript cannot be read
- **THEN** it does not stop the prompt, never asks for silence, and records the error in a file
- **AND** `quiet-turns count` shows it, and the next order of a supervisor names how many there were

#### Scenario: QT2.6 The same exception again

- **GIVEN** a declared text that he already has from a session of the same project in the last 24 hours
- **WHEN** that session or another one of the project writes it again, with another time of day at most
- **THEN** it is a breach of its own kind, `repeated`, and the notice says that telling it once was right

#### Scenario: QT2.7 The same failure, now worse

- **WHEN** the second text says something that the first did not, a different figure included
- **THEN** it is an exception and not a breach

#### Scenario: QT2.8 A failure in plain words

- **WHEN** a breach is a text without one of the five words
- **THEN** the notice says that if it told a failure, telling it was right and only the word was missing

#### Scenario: QT2.9 Finished and never told

- **GIVEN** an accepted result of an order, in the ledger for an hour or more, that no session of the project has told
- **WHEN** an automatic turn opens in the session of that order, and later in its supervisor
- **THEN** each is asked once to tell it, and `quiet-turns count` lists the results not told

### Requirement: QT3 The behaviour is measured

`quiet-turns count` SHALL report, per session and period and without writing anything, the visible assistant texts in turns he
did not open, how many carry a declared exception and how many break the rule. In a turn of his, the first message after each
message or dialog answer of his, and the closing, SHALL be free; any other text between tools SHALL be judged like in an
automatic turn.

#### Scenario: QT3.7 What is a breach

- **WHEN** a text of an automatic turn is between tool calls, closes with more than one word, or is declared with more than two
  sentences or for the second time
- **THEN** it is a breach, of the kind `between`, `closing`, `long` or `repeated`
- **AND** a text of two kinds counts once

#### Scenario: QT3.0 What the count shows

- **WHEN** a session is counted
- **THEN** it also shows the one-word closings, the exceptions by kind, the texts a Stop hook asked for, the automatic turns and
  those without the hook's order, the turns of a failed task that closed in silence, the texts between tools of his own turns,
  the claims not proven, the results not told, the desktop notices by kind, and how often he had to ask for the state
- **AND** a turn whose opener cannot be told is counted apart, never as a breach

#### Scenario: QT3.1 Two real nights

- **GIVEN** transcripts with the shape of two real sessions
- **WHEN** they are counted over the same hours
- **THEN** the visible texts are 62 and 27, and the same nights without intermediate texts and with one-word closings give 0 breaches

#### Scenario: QT3.2 One word between tools

- **WHEN** a session writes a single word between two tool calls of an automatic turn
- **THEN** it is a breach

#### Scenario: QT3.3 The hook does not fire

- **GIVEN** an automatic turn without the order in its transcript
- **THEN** the count shows it as a turn without order

#### Scenario: QT3.5 Hours of work in a turn of his

- **GIVEN** an order of his and a session that answers it and works for hours in the same turn
- **WHEN** it writes progress between tools after that answer
- **THEN** each text is a breach, `after_answer`, and it hears its count at its next automatic turn like any other
- **AND** neither the answer nor the closing is one

#### Scenario: QT3.6 He writes again

- **WHEN** he writes, or answers a dialog, in the middle of that turn
- **THEN** the next message of the session is his answer again

#### Scenario: QT3.8 Bad news after the answer

- **WHEN** the text after the answer is a declared exception
- **THEN** it is an exception and not a breach

#### Scenario: QT3.4 Nothing is written

- **WHEN** the command runs
- **THEN** no file changes, neither in the state nor in the transcripts

### Requirement: QT4 A breach has consequences, and none of them is another message

A session with breaches since its last notice SHALL hear how many at its next automatic turn, once. From the second notice in
24 hours, its supervisor SHALL hear it at its own next automatic turn, once per notice. No Stop is blocked to make a session
rewrite a message in an automatic turn. What was written before the hook first saw the session is not held against it.

#### Scenario: QT4.1 Told once

- **GIVEN** a session told about its breaches that then stays silent
- **WHEN** another automatic turn opens
- **THEN** the order carries no count

#### Scenario: QT4.2 The supervisor hears it

- **GIVEN** a supervised session that broke the rule again after its first notice
- **WHEN** an automatic turn opens in its supervisor
- **THEN** the order names that session and its count, and the next one does not repeat it

#### Scenario: QT4.3 A supervisor breaks it

- **GIVEN** the session that breaks it is the supervisor itself
- **THEN** it hears its own count, and `quiet-turns count` counts it like any other session

#### Scenario: QT4.5 Every breach leaves a record for others

- **WHEN** a turn of a session of any role, supervisor included, ends or opens after a breach not yet recorded
- **THEN** without waiting for the session to be told, one line is added to `~/.claude/state/quiet-turns/breaches.jsonl`, with the time, the session, its folder, its role, the
  count by kind and the notices of the last 24 hours, that any process of the user can read without this library
- **AND** design D6 fixes its fields, and a field is added but never renamed or removed
- **AND** `quiet-turns count` lists apart the sessions of the period that have nobody above

#### Scenario: QT4.4 An English closing in an automatic turn

- **WHEN** the closing message of an automatic turn is in English
- **THEN** the turn ends; in a turn of his it is still sent back

### Requirement: QT5 Our own texts ask for no visible progress

In an automatic turn no text of a hook, command, skill or scheduled task of the toolkit SHALL ask for a visible line about
what the session is doing or did. What it asked to say goes to the register. The obligation to answer him, the periodic
status report (except as QT9 says) and the deliverables he has not seen MUST stay. The inventory is in `design.md`, D8.

#### Scenario: QT5.1 A message of his without an answer

- **WHEN** he wrote and the turn is about to end
- **THEN** the hook still asks for the answer, and no longer offers a line about what is being done

#### Scenario: QT5.2 A false positive of the hand-back or question guard

- **WHEN** the text of the session did not hand work back
- **THEN** the reason tells it to end without writing the message again, and the guard decides as before

#### Scenario: QT5.3 A supervisor's tick without a due report

- **WHEN** a tick brings nothing new and the report is not due
- **THEN** its reference tells it to note the wait in the history and to write nothing visible

#### Scenario: QT5.4 The periodic report is due

- **WHEN** the turn ends and the period of the report has passed
- **THEN** the Stop hook asks for it as before, and the count does not call it a breach

### Requirement: QT6 The hook is fast

The hook SHALL read only what was written since its last run, and never more than a fixed tail.

#### Scenario: QT6.1 A 60 MB transcript

- **WHEN** the hook runs on it, the first time and the next ones
- **THEN** it ends in under two seconds and reads no more than the tail

### Requirement: QT7 «Terminado:» needs an acceptance by somebody else

A text that begins with `Terminado:` SHALL be proven only when its words are those of a result accepted before it, in the ledger
of orders, for an order of that session, or of its project when it is the supervisor. Otherwise it SHALL be a breach in any
turn. While the ledger cannot answer, and only until 2027-01-31, it SHALL be shown as unproven instead.

#### Scenario: QT7.1 The words of the record

- **GIVEN** a result accepted with its text
- **WHEN** the session begins a message with `Terminado:` and that text, other capitals, spaces and punctuation at most
- **THEN** it is an exception, neither unproven nor a breach

#### Scenario: QT7.2 Two results, one after the other

- **GIVEN** two orders accepted before anything was told
- **WHEN** the session tells one and then the other
- **THEN** both are proven, and telling one of them again is `repeated`

#### Scenario: QT7.3 Other words, or another order

- **GIVEN** one order accepted and another open
- **WHEN** the session claims the open one, or adds to the accepted text something that the record does not have
- **THEN** it is a breach, `unaccepted`, in an automatic turn or in his, also in the answer or the closing
- **AND** the notice asks to correct it with `Corrección:` unless it has been accepted since

#### Scenario: QT7.4 Under observation

- **GIVEN** a piece integrated with its real test pending
- **WHEN** it writes `Terminado:`
- **THEN** it is a breach, `observing`, counted apart, and the notice says the right words: installed and under observation

#### Scenario: QT7.5 The ledger does not answer

- **WHEN** the file is missing, damaged or of another format, has the order but not the text of its result, or has no order
- **THEN** before 2027-01-31 the claim is `unproven`, and from that day it is `unaccepted`
- **AND** the turn gets its order as always, and a failure that is not the absence of the file is recorded

#### Scenario: QT7.7 One word that claims

- **WHEN** a closing is a single word that says that something is done, without the colon
- **THEN** it is counted as `unproven`, also in his turns

#### Scenario: QT7.6 What the orders say about the truth

- **WHEN** any order of the hook is given
- **THEN** it asks to say as unchecked what the session has not checked, also when another session told it
- **AND** the text of a result says what is solved, what is not and what is under observation

### Requirement: QT8 A desktop notice follows the same rule

Every desktop notice of the toolkit SHALL leave through one module and declare its kind. `info` SHALL only be recorded. `result`,
and what declares no kind or an unknown one, SHALL be shown. `problem` and `decision` are alarms: they SHALL be shown until he
acknowledges them or their sender ends them, with no maximum.

#### Scenario: QT8.12 The option

- **GIVEN** the option `notices` of the piece `quiet-turns`, that ships off
- **WHEN** any notice is due while it is off
- **THEN** it is shown on its own, once, as before this change, and recorded with its kind

#### Scenario: QT8.1 Something that solves itself

- **WHEN** a sender declares `info`
- **THEN** no bubble is shown and one line is recorded; the sender gets `recorded`, which never counts as told

#### Scenario: QT8.2 A new alarm does not hide another

- **GIVEN** an alarm that he has not acknowledged
- **WHEN** another alarm, or anything else, is shown
- **THEN** the first one is still on the screen or in the same bubble, with its text and its first time

#### Scenario: QT8.3 Nobody acknowledges it

- **GIVEN** an alarm not acknowledged for days
- **WHEN** four hours have passed since it was last shown, and at every tick after that
- **THEN** it is shown again, whether he closed the bubble or not

#### Scenario: QT8.4 It ends

- **WHEN** he presses «Visto», or the sender says that it is over
- **THEN** it is not shown again; and if the same sender raises it later, it is a new alarm
- **AND** only that button acknowledges: closing the bubble or the end of its time does not

#### Scenario: QT8.5 Several results in a short time

- **GIVEN** a bubble of results first shown less than 30 minutes ago
- **WHEN** another result is due
- **THEN** one bubble has both, the newest first, five at most and the number of the rest; identical ones appear once

#### Scenario: QT8.6 The same alarm with a newer text

- **GIVEN** a sender that names its alarm
- **WHEN** it raises it again with another text
- **THEN** the alarm keeps its first time and has the new text, and it is one alarm

#### Scenario: QT8.7 The desktop fails

- **WHEN** the notifier is missing, fails or does not know the options, or the record cannot be written
- **THEN** a plain notice is tried, the sender gets `shown` or `failed`, the alarm stays pending, and nothing raises

#### Scenario: QT8.8 An account change

- **WHEN** the account changes and everything resumes by itself
- **THEN** it is `info`, and no other text promises to tell him when the usage is back
- **AND** when it needs him (sign in, a connector, no usage) the bubble says only that

#### Scenario: QT8.9 Routines without usage

- **WHEN** the routines pause for the usage limit and it is known to come back in six hours or less
- **THEN** it is `info`; when it is later or not known, it is a `problem`, that ends when they run again

#### Scenario: QT8.10 A supervisor held for lack of memory

- **GIVEN** a dead supervisor whose revival waits for memory
- **WHEN** the hold is younger than its limit (`revive_memory_hold_max_min`)
- **THEN** it is `info` and the incident is not marked as told
- **AND** past the limit, or when the memory cannot be read, it is a `problem`, shown in that pass
- **AND** when the supervisor is back, the alarm ends

#### Scenario: QT8.11 A sender on its own

- **WHEN** a program of the toolkit calls the notifier without the module
- **THEN** a test names it; only the login alert, that needs its own button, is declared

### Requirement: QT9 The periodic report can stay on disk

The piece `supervision` SHALL have the option `status_report_to_disk`, off by default. While it is on, in a supervision whose
reports session is off and whose reports are being written to disk, no hook SHALL ask for a status report in the chat and no
bubble SHALL say that a report was not seen. The report SHALL go on being written at its hours. In any other case everything
SHALL behave as before.

#### Scenario: QT9.1 Option on, reports session off

- **WHEN** the turn of the supervisor ends with the periodic report and the report of the hour both due
- **THEN** neither is asked for, and the report of the hour is on disk

#### Scenario: QT9.2 Option off, or reports session on

- **WHEN** the same turn ends
- **THEN** both are asked for as before

#### Scenario: QT9.3 Nothing writes the report

- **GIVEN** the option on
- **WHEN** the reports are disabled
- **THEN** the periodic report is asked for as before
- **AND** when a report was due and could not be written, a `problem` says it once for that hour and no report is asked for in the
  chat; a report not yet due, or due before the supervision began, is neither

#### Scenario: QT9.4 He asks for it

- **WHEN** he asks for the state
- **THEN** nothing of this option stops the answer, and the skill says where the last report is

#### Scenario: QT9.5 The late notice

- **WHEN** a report has not been seen past its time
- **THEN** no bubble, signal of the watcher or line of the watchdog says so for that supervision, and another without the option
  still gets its own

#### Scenario: QT9.7 What was only said in the report

- **WHEN** the reference of the supervision asks to say in the report a failure that affects him or money spent
- **THEN** with the option on it asks to tell it once with `Fallo:` or `Decisión:`

#### Scenario: QT9.6 The status of the reports

- **WHEN** `supervisor-lock report --status` looks at a supervision that keeps them on disk
- **THEN** it says so and does not call the report late
