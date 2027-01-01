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
`cost`. A dialog names it in `metadata.source`; the closing card, which has no such field, in its text. This SHALL hold in
every session. Repeating a denied call SHALL NOT admit it. The denial SHALL say how to decide and go on. Every round of the
root SHALL name how many open items have no admitted reason and which ones, and she SHALL give each its reason or close it with
a note in that round: they are never shown to him as they are.

#### Scenario: Old items without a reason
- **GIVEN** two open items stored before there were reasons
- **WHEN** the root closes its round
- **THEN** the round says that there are two and names them, and it stops when each has its reason or is closed

#### Scenario: Nothing behind it
- **WHEN** any session opens a dialog that names no item of the queue
- **THEN** it is denied, and the text sends the decision to the written sources, then to the panel

#### Scenario: The questions session, and a project without a supervisor
- **GIVEN** an item without an admitted reason
- **WHEN** the registered questions session, or the session of a project without a lock, opens a dialog with it
- **THEN** it is denied in both

#### Scenario: One of two
- **WHEN** a dialog has one admitted question and one that is not
- **THEN** it is denied, and the one that is not is named

#### Scenario: The closing card
- **GIVEN** an admitted item `q20270101-ab12cd`
- **WHEN** a turn ends with a card whose `ask` has the text `[q20270101-ab12cd]`, and another with the same words without it
- **THEN** the first passes and the second is denied, and the text says where the identifier goes

#### Scenario: The same call again
- **GIVEN** a dialog without an admitted item, just denied by any control of questions
- **WHEN** the session opens exactly the same one again
- **THEN** it is denied again

### Requirement: I3 Each reason carries its proof
`ask-queue add --reason` SHALL exit 2 when the item does not say what the session and its subagents tried, or lacks its
proof: `authorization`, the sentence that reserves it, found in the file it names, or the denial of a control; `datum`,
where it was looked for; `asked`, his words; `radical`, a unanimous panel and the cost; `undetermined`, the sources and a
panel that could not determine it; `cost`, the batch of `resume-approval`. The refusal SHALL name the field that is missing.
The file of a rule SHALL count only when it was there before: committed, or installed, and not written by that session.
The votes SHALL be compared with what the members of the panel answered. What he types inside a dialog SHALL count as his
words. An answer of his SHALL be applied only to the same question: another amount, recipient or target makes it another
one. A mark of `asked` SHALL count only once the dialog has opened.

#### Scenario: Completed in the same turn
- **GIVEN** a needed question refused because its item does not say where the datum was looked for
- **WHEN** the session adds that field to the same item and opens the same dialog
- **THEN** the dialog opens at once, without waiting for another turn, a reader or a time limit

#### Scenario: Afraid of being wrong
- **WHEN** a session adds an item as `undetermined` and no panel was launched in its transcript, or two of its three
  members voted an option
- **THEN** it is refused: without a panel the text names it, and with one that option is applied and recorded

#### Scenario: Whoever can recommend, decides
- **WHEN** an item of reason `undetermined` has an option marked «(Recomendado)» or «(Recommended)»
- **THEN** it is refused and the text says to apply that option and record it; without the mark, the panel is still asked for

#### Scenario: The mark does not refuse the other reasons
- **WHEN** an item of reason `authorization` marks the preferred option, or a signed one of `datum` or `asked` does
- **THEN** it is allowed: who signs sees the mark before signing

#### Scenario: One admitted item and another question
- **GIVEN** an item admitted for a datum
- **WHEN** the session names it in a dialog that asks something else, or two things
- **THEN** the dialog is denied, and the text quotes the question that has no item

#### Scenario: Wait or go on
- **WHEN** an item of reason `datum` asks whether to wait or go on, to merge, or whether something is all right
- **THEN** it reaches nobody until another one signs it (I19), and it is refused at once when it asks which job of a queue goes first

#### Scenario: A yes to another expense
- **GIVEN** his yes to spend 10 dollars
- **WHEN** a question about spending 500 is added
- **THEN** it is a new question, and his answer is not applied to it

#### Scenario: Marked as asked, and then denied
- **WHEN** a session runs `ask-queue asked` and its dialog is denied afterwards
- **THEN** the item is as it was before, and it is due again

#### Scenario: The same check repeated
- **WHEN** `ask-queue recheck` is given the words of the former check
- **THEN** it is refused: nothing was looked at again

#### Scenario: A confirmation
- **WHEN** an item is added whose default is to go on, to accept or to confirm something already done
- **THEN** it is refused: no kind of default says that (I20), and the text says where decisions are recorded

#### Scenario: A rule that does not say it, or words he did not write
- **WHEN** an item is added as `authorization` with a sentence that is not in the file it names, or as `asked` with words
  that are in no message of his in that session
- **THEN** it is refused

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
`radical` and `cost` SHALL be shown at once. The others SHALL be shown before the final batch when they block a piece he
ordered, or have blocked real work for `ask_due_after_h`, in one batch every `ask_partial_batch_window_h` as today. An
admitted item that is not due SHALL be on the page of I7 with the default that applies meanwhile. Only the piece it blocks
SHALL be parked.

#### Scenario: It blocks an order
- **GIVEN** a datum without which the only next step of an ordered piece cannot be taken
- **WHEN** the due questions are listed
- **THEN** it is among them, and the other pieces go on

#### Scenario: Real work blocked for a day
- **GIVEN** an admitted item that has blocked real work for 25 hours, and the last batch 13 hours ago
- **WHEN** the due questions are listed
- **THEN** it is among them

#### Scenario: Old and harmless
- **GIVEN** an admitted item three days old that blocks nothing
- **WHEN** the due questions are listed, and the page is made
- **THEN** it is not among the due ones, and the page has it with its default

#### Scenario: Old and without a reason
- **GIVEN** an item stored before this change, without a reason, that has blocked real work for two days
- **WHEN** the due questions are listed
- **THEN** it is not among them: the session that stored it is told to decide it again or to complete it

### Requirement: I7 What was decided is told, not asked
The final batch SHALL have only admitted questions. What was done, decided on his behalf and where it can be seen SHALL be
told on one page put in front of him: each decision with its reason and how to undo it, those dear to undo first, those of
workers included. One sentence of his in any session SHALL reopen one. No dialog SHALL ask to confirm it, whether it is
right, or whether he wants something else. Without an admitted question there SHALL be no final batch.

#### Scenario: He changes one
- **GIVEN** the page of ten decisions
- **WHEN** he writes in any session of the project that the third has to be otherwise
- **THEN** it is an order, with a mission of its own, he is asked nothing else, and the register keeps both

#### Scenario: The order of the page
- **GIVEN** a decision that changed the data of a server and nine that change a text
- **WHEN** the page is made
- **THEN** the first one it shows is that of the server, with what undoing it costs

#### Scenario: Put in front of him
- **WHEN** a cycle ends with decisions that he has not seen
- **THEN** the page is in the index of the project and is shown to him once, as any result he has to see, and a later cycle
  shows only the new ones

#### Scenario: A decision of a worker
- **GIVEN** a mission whose report names a choice its carrier made
- **WHEN** the root closes the mission
- **THEN** that choice is on the page, with the same fields

#### Scenario: Ten decisions and one authorization
- **GIVEN** a cycle that ends with ten decisions of the supervisor and one hard limit
- **WHEN** the final batch is built
- **THEN** it has one question, and the ten decisions are on the page

### Requirement: I8 Other ways of waiting for him
A question or buttons at the end of a turn SHALL pass the test of I2, and the same item SHALL be shown that way once. An
offered session SHALL be denied unless he asked for it, and a plan to approve SHALL be denied unless he put that session
in plan mode. He reads the summary of the closing card too: a question in it SHALL count as one. The end of a turn with a
question in prose SHALL be held once in every work session, also when he is present and whatever his last words there are: no list of
phrases opens it. The text SHALL say to repeat it if his last message there asks to be asked, and the next end of the turn
passes. In a session without a supervisor it SHALL end too when the question is that of an admitted open item, with the
notice of I19 when nobody else read it. The supervisor itself is not held for its prose: declared open.

#### Scenario: Buttons at the end of a turn
- **WHEN** a session without a supervisor ends with buttons to choose what follows
- **THEN** it is denied, and the text says to do the next step or to end with the summary

#### Scenario: A question in prose, without a supervisor
- **WHEN** a turn of a session without a supervisor ends with «shall I go on with the second part?»
- **THEN** it is held once, and the text says to take a reading and go on; the next end of the turn passes

#### Scenario: A question in prose, with a supervisor
- **GIVEN** a supervised session where the last thing that he wrote, five minutes ago, is «ask me before you go on»
- **WHEN** its turn ends with «shall I go on with the second part?»
- **THEN** it is held once, the text says to repeat it if that is what he wants, and the repeated question reaches him; after
  «I do not want to choose, you decide» it is held in the same way

#### Scenario: The same request in the next turn
- **GIVEN** a turn that ended asking him to sign in to a service, with its `authorization` item
- **WHEN** the next turn ends with the same request and he has not answered
- **THEN** it is denied, and the item stays open in the queue

#### Scenario: He chose plan mode
- **GIVEN** a session that he put in plan mode
- **WHEN** it presents its plan
- **THEN** it is allowed

### Requirement: I11 An error never opens a dialog
When this control fails, hangs or cannot read the queue, the dialog SHALL be denied, the question SHALL be written in its
log, and the denial SHALL say to apply the default and go on. The round of the root SHALL tell, once and only when there is
something, how many dialogs of its project were denied for that since the last round, with the newest question and error. Not knowing whether he is present SHALL count
as away: no dialog opens, and the item stays in the queue with its clock. So that he is not missed when he is there, his last message
SHALL be searched from the end of the conversation backwards, and the search SHALL stop where the records leave the presence
window, whatever the size of the rest: after 64 older records in a row or 8 MB of them, not at the first, because a compaction
writes records with an old date in between. A search of an answered dialog that runs out of time SHALL extend
nothing. `ASK_GATE=off`, set by him, SHALL turn the control off. An unanswered or dismissed
dialog SHALL leave the default in force, and the work SHALL go on. A queue that cannot be
read SHALL be told and SHALL make the command exit with a code other than 0; a line that cannot be read SHALL be told and kept,
and the rest listed. A denial SHALL be in one language and give the hours in his local time; it SHALL NOT say whether he is
there unless it has just read it, nor tell «you decide» without saying to whom. It SHALL say first what to do, in three lines at most, with the rest behind a command; one for lack of time SHALL say to repeat the question once.

#### Scenario: The queue cannot be read
- **WHEN** the store of `ask-queue` is unreadable and a session opens a dialog, with him present or not
- **THEN** it is denied, the log keeps the question and the error, and the next round of the root shows both, once
- **AND** the round of another project does not show them

#### Scenario: The control breaks or hangs
- **GIVEN** a control of questions that raises an exception on any input, or that never answers
- **WHEN** the real hook receives a dialog
- **THEN** the hook prints a denial before its own time limit, and prints nothing for a tool that is not a question

#### Scenario: Python does not start
- **WHEN** the hook receives a question and `python3` cannot run
- **THEN** it is denied all the same

#### Scenario: The search of his last message runs out of time
- **GIVEN** an admitted item of something he ordered in this session, and a search of presence that passes its time
- **WHEN** the session opens its dialog
- **THEN** it is denied, the item stays open in the queue, the denial says to repeat the question once, and the log says why

#### Scenario: A very big conversation
- **GIVEN** a conversation of more than 100 MB
- **WHEN** his last message in it is of 2 minutes ago
- **THEN** he is there, and the dialog of an admitted item that belongs there opens
- **WHEN** his last message is of 3 hours ago, with all the rest after it
- **THEN** he is away, and the answer comes as fast as in a small one

#### Scenario: The end of a turn
- **WHEN** the same error happens in the control of the end of a turn
- **THEN** the turn ends: holding it would repeat the error for ever

### Requirement: I13 One open question for each expensive resume
There SHALL be one open item for each target of an expensive resume. An item whose target sleeps by his order, or belongs
to a paused project, SHALL be refused. An approval SHALL NOT be spent by a wake that failed.

#### Scenario: Two sessions ask for the same target
- **GIVEN** an open item for waking a session
- **WHEN** another one is added for the same session
- **THEN** the command answers with the item that exists and stores nothing

#### Scenario: A target he put to sleep
- **WHEN** an item offers to wake a session asleep by his order
- **THEN** it is refused

#### Scenario: The wake failed
- **GIVEN** a resume he approved whose sending failed
- **WHEN** it is tried again
- **THEN** he is not asked again

### Requirement: I16 A question whose session is gone is open again
An item `asked` in a session that was archived, no longer exists, or was replaced as questions session SHALL be `open`
again, with its reason, its order and the session it was asked in kept. Every read of the queue SHALL do it, so that no
session has to remember it. That lost showing SHALL NOT count for the window of the partial batch. When the state of the
session cannot be read, the item SHALL stay `asked`. An answer that still comes from the former session SHALL be accepted.
An item that stays without an answer for a whole clock (24 h) in a session that is alive SHALL be `open` again too, once:
after the second time it waits for the final batch, or for him to write in the session that queued it. When a
session adds it again after that, it SHALL be `open` again only if he typed in that session after the last showing, once for each
message of his and whatever the words of the order are; that session SHALL be told of it too. That
message SHALL be recorded as the answer only when it is named. Without such a message `add` SHALL
leave it as it is and say so. No dialog
SHALL open without its item in the queue: that is why an open dialog is not copied to it.

He SHALL NOT be asked again what he answered and nobody recorded. Before an item counts as due, and before a dialog with it is
let through, the conversation where it was asked SHALL be read from that hour for the answer of a dialog to that item: the one
that names it, or the one with its text. When it is there, the item SHALL be `answered` with his words and the hour of the
conversation, and the watcher SHALL tell it once. Only an answer proven as his SHALL count: a dialog that he dismissed, that
ended by itself or that a subagent opened is none. When the conversation cannot be read, or it does not say which question he
answered, or nobody wrote where it was asked, the watcher SHALL tell it, and the item SHALL follow the path of one without an
answer: `asked` until its clock passes, due once more with a line beside the question that says that an earlier answer may
exist and could not be read, and then the final batch. Past its clock every item SHALL be due, in the final batch or closed with
his answer, whatever its session and its conversation are. The reading SHALL be
bounded in time and size, and a conversation that did not change SHALL be read once.

#### Scenario: Five questions in a replaced session
- **GIVEN** a questions session with five items `asked` two hours ago, replaced by another and still open
- **WHEN** the queue is listed
- **THEN** the five are `open`, and the due ones can be shown at once in the new session

#### Scenario: Its session was archived
- **GIVEN** an item `asked` in a work session that is archived afterwards
- **WHEN** the queue is listed
- **THEN** it is `open`, and it says where it was asked

#### Scenario: Its session is alive
- **GIVEN** an item `asked` in the registered questions session, idle for an hour
- **WHEN** the queue is listed
- **THEN** it is still `asked`

#### Scenario: He goes away with the dialog open
- **GIVEN** a free session where he is, and a question of his order that opens there
- **WHEN** he leaves without answering, and the session stays as it is
- **THEN** the item was in the queue before it opened, it is not shown twice while the clock runs, and it is due after it
- **AND** when he leaves it a second time, it is due no more before the final batch

#### Scenario: The state cannot be read
- **WHEN** the record of that session cannot be read
- **THEN** the item stays `asked`, and nothing is shown twice because of it

#### Scenario: He answers in the former one
- **GIVEN** an item that is open again, and its dialog still on the screen of the replaced session
- **WHEN** he answers there
- **THEN** the item is `answered`, and the new session does not show it

#### Scenario: He had answered and nobody recorded it
- **GIVEN** an item `asked` in a session that is gone, and in its conversation the dialog with his answer
- **WHEN** the queue is listed, or another session opens a dialog with that item
- **THEN** the item is `answered` with his words, the dialog is denied with them, and the watcher tells it once

#### Scenario: Its conversation cannot be read
- **GIVEN** an item `asked` in a session that is gone, whose conversation is not there
- **WHEN** the queue is listed
- **THEN** it is still `asked` and not due while its clock runs, and the watcher says that it is not known whether he answered
- **AND** after the clock it is due once, in a live session too, and the line beside it says that he may have answered already

### Requirement: I18 A dialog shows the text of its item
Each question of a dialog SHALL be, without its line of what goes on meanwhile, the text of an item that it names, letter by
letter except for spaces and line breaks. How much two texts look alike SHALL decide nothing. To say it in plainer words
the item is written again first, with `ask-queue reword <id>`, which passes the same controls; its former text is kept and
its signature falls. The batch of resumes is named by its item, which a program writes: a dialog about it SHALL have that
text, or one that `resume-approval` printed for that batch, with its figures of that moment. The denial SHALL give the text to show. An item added for the other half of an expense is another item.

#### Scenario: The same item and another expense
- **GIVEN** an item admitted to spend 12 dollars on one thing
- **WHEN** a dialog names it and asks for 12 dollars and 95 more, for 12 dollars for another thing, or for no amount
- **THEN** it is denied in the three cases, and the denial gives the text of the item

#### Scenario: One word in common
- **WHEN** a dialog names the item of a phone of a page and asks the colour of that page
- **THEN** it is denied

#### Scenario: Said more plainly
- **GIVEN** an item whose text he would not understand
- **WHEN** it is written again with `reword`, signed, and the dialog shows the new text
- **THEN** it opens; with the new text only in the dialog it does not

### Requirement: I19 Every question is signed by another
An item of any reason SHALL be shown, and count as due, only once another agent
has signed it with `ask-queue sign <id> --why`: the root in a supervised project, and a subagent other than who added it in
the rest or when the root added it. The only exception is the batch of an expensive resume that `resume-approval` wrote: a
program asks it, by his order. The signature covers the question, its default, its proof and its options: a dialog SHALL offer
exactly the signed options, besides the default and «Preguntarme más tarde», with no description that was not signed. Who added
and who signs SHALL be taken from the event of the hook that saw that same command with that same text, never from a former
one; without that event there is no signature, and the refusal SHALL say how to write the command. Whoever signs SHALL be shown the whole item and the only
criterion: he is asked only when neither the session nor its subagents can determine whether they can go on safely, and
fear of doing it wrong is no reason. A `datum` SHALL say which sources were read, each with its path or command; `asked`,
his literal words, found in the conversation: whether they ask to be asked is for who signs, and no list of phrases SHALL
decide it. Who signs a `datum` that marks an option as recommended SHALL write why the recommendation is not enough to decide
without him; without that it is refused, and the item is decided.

The signature SHALL NOT be another place where his questions are lost. An unsigned item SHALL be told to the root by its
watcher in the same round, to sign it or to decide it; after `sign_wait_min` (60) minutes it SHALL be the first line of the watcher, with its age, and
at once when it blocks an order of his. What the watcher tells SHALL count as told only once its lines are out: when its output
breaks, or something else of the same round fails, the next wait SHALL tell it again, and a log that cannot be written SHALL
take no line with it. When the root is dead, asleep or paused, any subagent other than who added it SHALL
be able to sign, as in a project without a root. An unsigned item that blocks an order of his SHALL count as due once a
round, or without a live root a notice to the session that added it, has told it, so that it never waits more than one; what
lists it SHALL say that it has no second reader, and order to tell him so: its dialog SHALL carry, beside the question, «Aviso: esta
pregunta no la ha leído nadie más antes de enseñártela», and be denied without it. Without a live root this SHALL hold for
every one that blocks work, with an order or without it, whoever added it and whether that session is still there: any session of
the project in which he writes is told, and the one that is due SHALL stay so until he answers it or puts it off. The clock is the
one of I6 for both: without an order, `ask_due_after_h`; no unsigned item SHALL be due before the same one signed. Two signed questions
SHALL NOT go in one question of a dialog that has options.

#### Scenario: A question that nobody else read
- **GIVEN** an unsigned item that blocks an order of his and was told to who could sign it
- **WHEN** its dialog opens with its text alone, and then with the notice beside it
- **THEN** the first is denied with the sentence to add, and the second opens; a signed one opens without it

#### Scenario: Only read
- **GIVEN** a subagent that printed an item and did not sign it
- **WHEN** the session that added it runs `sign` in a way that the hook does not recognise
- **THEN** it is refused, and the text says how to write it

#### Scenario: The line never came out
- **GIVEN** a round with an unsigned item, a due question and an order given again
- **WHEN** the output of the watcher breaks at its first line
- **THEN** none of the three counts as told, the next wait prints the three, and the one after it none

#### Scenario: Other options
- **GIVEN** an item signed with the options «leave it off» and «spend 20 euros»
- **WHEN** its dialog offers «spend 900 euros»
- **THEN** it is denied with the signed options

#### Scenario: A question whoever works can settle
- **WHEN** an item of reason `datum` asks «shall I go on?», «do I merge it?» or «is it all right like this?»
- **THEN** no dialog shows it, it is not due, and the next round of the root names it

#### Scenario: His words in any wording
- **GIVEN** he typed «do not publish anything until I see it»
- **WHEN** the item quotes those words and another agent signs it
- **THEN** its dialog opens, whatever words he used

#### Scenario: Who asks signs it
- **WHEN** who added an item signs it, or a text says that another one did and no hook saw it
- **THEN** it is refused, and the item stays unsigned

#### Scenario: The root dies
- **GIVEN** two unsigned items and a root whose lock is no longer alive
- **WHEN** a subagent that added neither signs them
- **THEN** both are signed and can be shown; while the root was alive it was refused

#### Scenario: An hour without a signature
- **GIVEN** an item added 61 minutes ago that nobody signed or decided, and the root alive
- **WHEN** its watcher runs
- **THEN** its first line is that item, with its age

#### Scenario: A recommended datum
- **WHEN** a `datum` with an option marked as recommended is signed without saying why the recommendation is not enough
- **THEN** the signature is refused, and the text says to decide it

#### Scenario: A supervised project
- **WHEN** a subagent of a work session signs an item of a project with a root
- **THEN** it is refused, and the text names the root

### Requirement: I20 The default is one of four kinds
The default of an item SHALL be one of `not-done`, `gap`, `as-is-without-publishing` and, only for a preference (`datum` or
`asked`), `provisional`, with a free text that explains it and decides nothing. An item with a reason and without a
kind SHALL NOT be admitted, and the refusal SHALL name the four. The exact names «No hacerlo» and «Dejar el hueco» SHALL count as the first two.

#### Scenario: A default that does nothing
- **WHEN** an item has the kind `as-is-without-publishing` and the text «keep it as it is: nothing is bought»
- **THEN** it is admitted

#### Scenario: A default that goes on
- **WHEN** the default is «go on», «accept», «yes» or «approve what is done»
- **THEN** it is refused: who can do that by himself decides it, records it and goes on

### Requirement: I21 His answer is never lost
An answer SHALL be recorded by where he gave it, and never by its words. There are two sources, both read by the machine: the result
of the dialog that carried the item, and one message he typed, named by its id and stored whole with its hour. The text that an agent
passes is a note: it is never compared nor stored as his. Without a name, only the dialog counts. Outside it a message SHALL
always be named, whatever the state of the question and however many he typed: without a name the record SHALL be refused and
change nothing, and the refusal SHALL list his messages and the exact command. Nothing is presented to him again for it.

What he typed in that conversation after the source SHALL be printed whole, and nothing is recorded until the session names the last of
those messages with `--read-up-to`; they stay with the answer. An answer that the machine recovers by itself keeps them as not read, with those
of the conversation that queued the item: he is not asked again, and until a session confirms it `ask-queue list`, `pending` and the
line of the watcher SHALL say that it is not ready to apply. Of two sources, the later by his hour SHALL stand, in any order of recording, and the other is kept.

A damaged line of a conversation SHALL be skipped and counted. When the conversation cannot be read, the item stays as it is and the
reason is told. When it is not on this machine, or does not say which records he typed, what the session reports SHALL be kept as a
note, not proven, with who and when. A note is no answer and changes nothing of when the question is shown: the item is open again,
with the clock of any other, the note goes beside the question, and after a second note it stays as asked. The batch
of a resume is the only item that closes without a source, and only when `resume-approval` has it as answered.

An answer of his that arrives when the item was answered or closed SHALL replace the former one, and both SHALL be kept with
their hours; the watcher SHALL say it once, and that the default has to be undone when it had been applied. What lists
the questions that are due SHALL tell to offer the fixed option «Preguntarme más tarde» in the dialog: choosing it, or dismissing the dialog, is no answer: the item is open again 60 minutes later,
for the next partial batch, though its session is alive, and no dialog SHALL show it before. A dialog that ended because its
session did was not put off by him: its item SHALL be open at once. What he writes in a dialog in his own
words SHALL count as his answer until another agent, who signs the item after reading them (I19), says that they are none.

#### Scenario: He answers twice
- **GIVEN** an item closed with its default
- **WHEN** his answer is recorded
- **THEN** the item is `answered` with it, the former end is kept with its hour, and the next round of the root says so

#### Scenario: An order typed where the question was
- **GIVEN** a question whose dialog never ended, and after it only «print the leaflet today», typed there
- **WHEN** the session records an answer without naming a message, before or after that order brings the question back
- **THEN** it is refused with the message and the command, and nothing is recorded; with its name, or from a dialog, it is

#### Scenario: Recorded late
- **GIVEN** his yes in a dialog an hour ago, and his no typed twenty minutes ago and recorded
- **WHEN** the session of the dialog records its yes now
- **THEN** the answer is still no, and the yes is kept

#### Scenario: He never said it
- **GIVEN** his «Publish it» in a dialog, recorded
- **WHEN** another session records «He said no»
- **THEN** nothing changes, and he is not asked again

#### Scenario: He changed his mind after the dialog
- **GIVEN** «Publish» in a dialog whose session is gone, and «better not yet» typed after it
- **WHEN** the machine recovers the answer
- **THEN** it is given as not ready to apply, with that message, until a session confirms that it read it

#### Scenario: The conversation is on another machine
- **WHEN** a session reports «he chose blue» for a question shown where nobody can read
- **THEN** it is refused as an answer and kept as a note, and the question is shown once more when it is due, with the note beside it

#### Scenario: He put it off
- **GIVEN** an item that blocks his order, answered «Preguntarme más tarde» in a session that is alive
- **WHEN** the same question is opened two minutes later, and when the due ones are listed two hours later
- **THEN** it is denied, and then it is due

#### Scenario: «I do not know yet, ask me later»
- **GIVEN** those words as his answer to a dialog
- **WHEN** another agent signs the item quoting them as no answer
- **THEN** the same question can be shown again; without that, it is denied with his words
