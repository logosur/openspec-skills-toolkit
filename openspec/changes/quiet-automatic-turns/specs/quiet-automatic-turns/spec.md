## ADDED Requirements

### Requirement: QT1 Whoever opened the turn decides how the session speaks

At the start of every turn the `quiet-turns` hook SHALL work out who opened it and add the matching order to the prompt. A
turn is automatic when it was opened by a task notification, a watcher signal, a message or a brief from another session, a
scheduled task or a continuation the app sends by itself. It is his when he typed or spoke. When the opener cannot be told,
the hook MUST NOT ask for silence without first asking to answer him if he has written.

#### Scenario: QT1.1 An automatic turn

- **GIVEN** a session whose previous turn ended
- **WHEN** any of the automatic openers above opens a turn, with or without a system reminder in front
- **THEN** the session is told to write nothing visible between tool calls and to close with one word at most
- **AND** what it was going to tell goes to the register

#### Scenario: QT1.2 The developer types

- **WHEN** he types a message
- **THEN** the session is told to answer in full and without step-by-step commentary, and is not told to be silent

#### Scenario: QT1.3 The developer speaks

- **WHEN** his message comes from a voice call, marked by the app's reminder or by its first words
- **THEN** the order also asks for a shorter answer, still complete

#### Scenario: QT1.4 A notification lands while the session is answering him

- **GIVEN** a turn he opened, or in which he wrote or answered a dialog, that has not ended
- **WHEN** a task notification arrives
- **THEN** the session is told to finish answering him, and is not told to close with one word

#### Scenario: QT1.5 He writes in the middle of an automatic turn

- **WHEN** his message arrives while an automatic turn is running
- **THEN** the turn becomes his: the full-answer order is given and no later notice in that turn asks for silence

#### Scenario: QT1.6 A compaction in the middle of a turn

- **WHEN** the conversation is compacted while a turn is running
- **THEN** the order of that turn, automatic or his, is given again

#### Scenario: QT1.7 A Stop hook sends an automatic turn back

- **GIVEN** no prompt event fires when a Stop hook sends the turn back
- **WHEN** a supervision or hand-back block does it in an automatic turn
- **THEN** its reason ends by asking to close with one word at most
- **AND** a reason that asks for an answer to him or for the ordered report does not carry that ending

#### Scenario: QT1.8 Who receives no order

- **WHEN** the prompt belongs to a subagent, to a headless run or to the session that delivers the ordered status report
- **THEN** the hook adds nothing

#### Scenario: QT1.9 The opener cannot be told

- **GIVEN** a turn is running and its opener is outside what was read
- **WHEN** an automatic notice arrives
- **THEN** the order first says to answer him in full if he has written in this turn

### Requirement: QT2 Bad news is never silenced

The silence order SHALL always carry its three exceptions: a whole piece he ordered is finished and checked, a failure
affects him and the session cannot solve it, or only he can decide something. Each is written in at most two sentences after
its word: `Terminado:`, `Fallo:`, `Decisión:`. They are allowed at any point of the turn.

#### Scenario: QT2.1 A failure in an automatic turn

- **WHEN** a session declares a failure in two sentences, between tools or at the end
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

### Requirement: QT3 The behaviour is measured

`quiet-turns count` SHALL report, per session and period and without writing anything, the visible assistant texts in turns he
did not open, how many of them carry a declared exception and how many break the rule. A breach is a text between tool calls,
a closing of more than one word or a declared text of more than two sentences. A text in a turn he opened, or after he wrote
in it, is not counted.

#### Scenario: QT3.0 What the count shows

- **WHEN** a session is counted
- **THEN** it also shows the one-word closings, the exceptions by kind, the texts a Stop hook asked for, the automatic turns and
  those without the hook's order, the turns of a failed task that closed in silence, and the commentary in his own turns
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

#### Scenario: QT4.5 Every notice leaves a record for others

- **WHEN** a session of any role, supervisor included, is told about its breaches
- **THEN** one line is added to `~/.claude/state/quiet-turns/breaches.jsonl`, with the time, the session, its folder, its role, the
  count by kind and the notices of the last 24 hours, that any process of the user can read without this library
- **AND** `quiet-turns count` lists apart the sessions of the period that have nobody above

#### Scenario: QT4.4 An English closing in an automatic turn

- **WHEN** the closing message of an automatic turn is in English
- **THEN** the turn ends; in a turn of his it is still sent back

### Requirement: QT5 Our own texts ask for no visible progress

In an automatic turn no text of a hook, command, skill or scheduled task of the toolkit SHALL ask for a visible line about
what the session is doing or did. What it asked to say goes to the register. The obligation to answer him, the periodic
status report and the deliverables he has not seen MUST stay. The inventory is in `design.md`, D8.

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
