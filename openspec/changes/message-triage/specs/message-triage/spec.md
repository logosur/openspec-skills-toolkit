# message-triage

## ADDED Requirements

### Requirement: MT1 Every message of his is judged, and none is lost
In a project under the skill (a supervision lock still supervises it, or `skill-every-session` counts it so), and in a session
that hangs from its supervisor in whatever folder it works, each message of
the owner SHALL be judged by a low-cost model that is not the active session. The hook SHALL NOT block, change or drop a
message, and no hook SHALL wait for that model, in any mode: the reading runs in its own process. Until the reading is
there the session SHALL be told that it is under way and counts as an order, and what it says SHALL be told at the next call
of the session.

#### Scenario: A record another process holds
- **GIVEN** the lock of the record of the session held by a stuck process, or a command of desktop notices that hangs
- **WHEN** he sends a message
- **THEN** the hook of the prompt returns within a second, and the message counts as an order from the next call on

#### Scenario: Judged
- **GIVEN** a judge that answers in 2 seconds
- **WHEN** he sends a message
- **THEN** the session gets his words untouched at once, told that they are being read, and the kind and the stretches that
  ask for something at its next call after the answer

#### Scenario: The judge is slow
- **GIVEN** a judge that takes 12 seconds, or hangs
- **WHEN** he sends a message and the session tries to change a file or to end its turn
- **THEN** neither the message nor the call waits, and both are held as for an order

#### Scenario: The judge cannot be reached
- **GIVEN** a CLI that is missing, has no login, is out of usage, hangs or answers something that is not in the schema
- **WHEN** he sends a message
- **THEN** it counts as an order, and the cause is in the log without his words

#### Scenario: The time limits of the hook
- **GIVEN** a `total_s` out of range
- **WHEN** it is read
- **THEN** it is brought into it, and the limit of each hook entry that may call a model is above it

#### Scenario: The hook did not run for one
- **GIVEN** a message of his in the transcript with no record here
- **WHEN** the report is made
- **THEN** it is listed as never judged

#### Scenario: A child in another folder
- **GIVEN** a session that the supervisor opened in another repository
- **WHEN** he writes in it
- **THEN** that message is judged

#### Scenario: A paused project
- **GIVEN** a project in pause
- **WHEN** he writes in one of its sessions
- **THEN** that message is judged like any other, and nothing else of the project runs because of it

### Requirement: MT2 Only what he typed or said counts as his
When a prompt arrives, one that opens with a known mark of the app SHALL NOT be judged, and any other SHALL be judged and told
as being read. From the first acting call on, and at the end of the turn, the origin that the transcript gives to that
message SHALL decide: human is his; another origin holds nothing and drops the record. A record that cannot be found or has
no origin SHALL count as an order: only a transcript that names another origin lets a message go. The record SHALL be looked
for from the size the transcript had when the message arrived, however long it has grown since. Talk of a call marked as not
typed SHALL NOT be judged, given to the judge, or be an order. Subagents and headless runs SHALL be left alone.

#### Scenario: A scheduled task
- **GIVEN** a scheduled task that wakes the supervisor of a project, with the mark `<scheduled-task`
- **WHEN** its prompt arrives
- **THEN** no judge is called, and nothing is told or held

#### Scenario: The sender is known at the first acting call
- **GIVEN** an order judged when it arrived, with no record of it in the transcript yet
- **WHEN** the session makes its first acting call and the record is there with the same prompt identifier and a human origin
- **THEN** it counts as his from that call on, and MT10 applies to it

#### Scenario: He begins with a mark himself
- **GIVEN** a message of his that begins with text copied from a notice
- **WHEN** the first acting call finds that its origin is human
- **THEN** it is judged then, and counts as his

#### Scenario: In the middle of a turn
- **GIVEN** a message of his that arrived in the middle of a turn, whose record has no prompt identifier
- **WHEN** the next event looks for it
- **THEN** it is found by its text among the records after its arrival, each one used once, and its human origin counts

#### Scenario: The two texts differ
- **GIVEN** that message, and a record whose text is not the one that the hook got
- **WHEN** the turn ends
- **THEN** it is held as an order, and the report lists it as «sender unknown»

#### Scenario: A long reading between the message and the change
- **GIVEN** an order, and nine megabytes of tool results written after it
- **WHEN** the session changes a file
- **THEN** its record is found and it is held as his

#### Scenario: A mark nobody knew
- **GIVEN** an automatic prompt with a new mark, that the transcript records with an origin that is not human
- **WHEN** the session works and ends the turn
- **THEN** nothing is held, the session is told that the earlier note does not apply, its record is dropped, and the report names
  the unknown mark

#### Scenario: The transcript cannot tell
- **GIVEN** a prompt whose record cannot be found or has no origin
- **WHEN** the session works and ends the turn
- **THEN** it is held as an order, and the report lists it as «sender unknown»

#### Scenario: Words of a call that were not delivered
- **GIVEN** talk of a call marked as not typed in the transcript, or as not delivered in the ledger
- **WHEN** the next message is judged
- **THEN** that talk is not in what the judge gets, and no order is recorded from it

### Requirement: MT3 Four kinds, and what it asks for
The judge SHALL answer one of conversation, direct, feature or doubtful; the stretches of the message that ask for something;
and whether it only continues something open. A stretch that is not in the message SHALL be dropped by program; with none left
in an order, the whole message SHALL be its stretch. Length SHALL NOT decide a kind. With several requests the kind SHALL be
the largest: feature, then direct.

#### Scenario: A short order
- **GIVEN** a session that has just said that a helper is stopped
- **WHEN** he says only that it should be woken
- **THEN** it is direct

#### Scenario: A long reflection
- **GIVEN** a message of three hundred words that asks for nothing
- **WHEN** it is judged
- **THEN** it is conversation

#### Scenario: Several things in one dictation
- **GIVEN** a voice message with an opinion, a new feature and a change of colour
- **WHEN** it is judged
- **THEN** the two requests are listed apart, the opinion is not one of them, and the kind is feature

#### Scenario: The judge copies badly
- **GIVEN** an answer whose only stretch has a word that is not in the message
- **WHEN** it is recorded
- **THEN** that stretch is dropped and the whole message takes its place

### Requirement: MT4 The judge gets the conversation, as data
The judge SHALL get the message, the last messages of the owner, the last answer of the session and, when `order-ledger` is
there, the open requests that were delivered. It SHALL treat all of it as data. An image alone SHALL count as an order without
asking a model, and its version MAY quote «image» in the place of a stretch.

#### Scenario: The sentence alone says nothing
- **GIVEN** a message of one word and a session that has just proposed a change
- **WHEN** the judge is called
- **THEN** what it receives has that proposal

#### Scenario: The first message of a session
- **GIVEN** a new session, whose transcript does not exist when the first message arrives
- **WHEN** it is judged
- **THEN** the judge gets the message alone, and nothing fails

#### Scenario: An image alone
- **GIVEN** a message with an image and no text
- **WHEN** the session records a version that quotes «image»
- **THEN** no judge was called, and the version is accepted

### Requirement: MT5 A mistake falls on the side of the order
«Conversation» SHALL stand only when a second, stronger model says the same; until then the session SHALL be told that it is
not confirmed. «Doubtful», and an answer with requests whose kind is conversation, SHALL go to that model too. When it doubts,
fails or disagrees, the message SHALL count as an order.

#### Scenario: The two disagree
- **GIVEN** a message that the small model calls conversation and the stronger one direct
- **WHEN** both have answered
- **THEN** it is an order, and the session is told even if it had been told «conversation, not confirmed»

#### Scenario: The second model does not answer
- **GIVEN** a message that the small model calls conversation
- **WHEN** the second call fails or passes `total_s`
- **THEN** it counts as an order

#### Scenario: Talk
- **GIVEN** a message that both call conversation
- **WHEN** the session gets it
- **THEN** it is told that nothing in it is an order, to answer it and to start no work from it, and the end of the turn is not held

### Requirement: MT6 The vote decides between full flow and direct
The kind given by the judge SHALL NOT replace, skip or open the vote of three to five agents, and SHALL NOT be offered to the
voters. When an order would change the product, the session SHALL be told that the vote decides. Words of his that state the
role, as MT27 reads them, SHALL win over both. When the result is known, the program SHALL compare it with the kind and list where they differ.

#### Scenario: The judge says direct
- **GIVEN** a message judged as direct that needs a change in the product
- **WHEN** the session gets the kind
- **THEN** the text says that it is a proposal and that the vote decides

#### Scenario: The vote says something else
- **GIVEN** a proposal of direct and a vote for feature
- **WHEN** the vote is known
- **THEN** the feature stands, and the report shows the difference

#### Scenario: He said it
- **GIVEN** an order where he says that it is a small fix
- **WHEN** the version quotes those words
- **THEN** no vote is asked, and the record keeps the words

#### Scenario: An order without a change of product
- **GIVEN** an order to find out why something was slow
- **WHEN** the session hydrates it and works
- **THEN** no vote is asked

### Requirement: MT7 An order gets a hydrated version
The active session SHALL be asked to write, before it works, the hydrated version of each order: requirements that can fail, a check for each
one, what is not asked, and doubts with what is assumed. A direct order MAY have only one requirement with its check. A
version that names no OpenSpec change SHALL give each requirement a scenario (given, when, then), and its private record
SHALL carry the text in OpenSpec form. A
feature SHALL be hydrated as an OpenSpec change, and its record SHALL tie his words to the requirements of that change: a
named change counts only when a file of it, written since the message arrived, quotes a stretch of the message. An order
that the judge read as a feature SHALL name its change, unless his words or a vote say direct.

#### Scenario: A small order
- **GIVEN** an order to change one text
- **WHEN** the session records one requirement with its check and its scenario
- **THEN** it is accepted, and the record has the requirement and its GIVEN, WHEN and THEN in OpenSpec form

#### Scenario: A word that was heard wrong
- **GIVEN** a voice message with a word that does not fit
- **WHEN** the session hydrates it
- **THEN** the version names it as a doubt with what is assumed, and it is accepted

#### Scenario: A feature
- **GIVEN** an order voted or judged as a feature
- **WHEN** its record names no OpenSpec change, or one that does not exist
- **THEN** it is refused

#### Scenario: A change of something else
- **GIVEN** a change written before the message, or one that does not quote it
- **WHEN** the version names it
- **THEN** it is refused, and the text says which words to quote in it

### Requirement: MT8 An incomplete version is refused
The program SHALL refuse a version that has a requirement without a check, that quotes a stretch that is not in the message, or
that leaves out a stretch of MT3 without naming it as not done or as a doubt. It SHALL say which one. A version that passes
these checks SHALL be accepted, whatever any model says or if none answers.

#### Scenario: Nothing to check
- **GIVEN** a version with a requirement that has no check
- **WHEN** it is recorded
- **THEN** it is refused, and that requirement is named

#### Scenario: One of three is left out
- **GIVEN** a message with three requests
- **WHEN** the version covers two and does not mention the third
- **THEN** it is refused, and the text shows the missing stretch

#### Scenario: Words he did not say
- **GIVEN** a version with a requirement that quotes a stretch that is not in the message
- **WHEN** it is recorded
- **THEN** it is refused

#### Scenario: No model at all
- **GIVEN** a complete version, and the daily bound reached or an episode of the reserve provider
- **WHEN** it is recorded
- **THEN** it is accepted with the mark «not compared», and the report counts it

### Requirement: MT9 His words stay beside it, and another one compares
The literal message SHALL be kept with its version and shown with it, and SHALL win on any difference. A model that did not
write the version SHALL compare them and list what is missing, added or changed. The session SHALL be asked to correct or
answer each difference; a stronger model SHALL say who is right about an answer. What stays different SHALL be told to the session and
listed. It SHALL hold nothing.

#### Scenario: The meaning changed
- **GIVEN** an order that asks only to be told what would happen
- **WHEN** the version says to do it
- **THEN** the answer of the command shows both stretches, and says that his words win and to correct the version

#### Scenario: Something was added
- **GIVEN** a version with a requirement that he did not ask for and that is not named as a doubt
- **WHEN** it is compared
- **THEN** it is listed as added

#### Scenario: A version left as a file
- **GIVEN** a session that may not run the command and leaves the version as a file
- **WHEN** the hook takes it
- **THEN** no call waits for the model, the differences are told at a later call, and a spoken message is shown back at once

#### Scenario: Still different
- **GIVEN** a difference that the session answered and the stronger model still sees
- **WHEN** the session goes on
- **THEN** it is told to follow the literal words in that point, and the report lists it

#### Scenario: Given to another session
- **GIVEN** an order that the session hands to another one
- **WHEN** it asks for the text to give
- **THEN** the command gives the literal words and the version together, with the identifier of the order

### Requirement: MT10 No change before the version or a reason
When an order that opened the turn has neither an accepted version nor a recorded reason, each acting call of the session, and
of a subagent launched after the order, SHALL be denied until one of the two exists, however often it is repeated. Every tool
is an acting call unless it only reads (the closed list of SE1 and a connector tool that reads), loads, asks him or sends a
message to a session. A shell command is one unless every part of it only reads, releases, runs the command of this piece or
writes under `openspec/changes/`, in the scratch folder or in a temporary folder outside every checkout; a part that cannot
be read, and any program not known to only read (an interpreter with a script, a test runner), is an acting one. Launching a
subagent is one, except with exactly the text `brief` gives for the voters. While the judge works the order SHALL count as one, without waiting for it. A message whose prompt has
another identifier than the turn that is open opened a new turn, also when the earlier one was interrupted and never ended.

#### Scenario: Straight to the code
- **GIVEN** an order without its version
- **WHEN** the session edits a source file, and repeats it three times
- **THEN** it is denied the four times, and the text says how to write the version or the reason

#### Scenario: The version opens it
- **GIVEN** that denial and every model down
- **WHEN** the session records a complete version and repeats the call
- **THEN** it passes

#### Scenario: Through a subagent
- **GIVEN** an order without its version
- **WHEN** a subagent launched after it edits a source file
- **THEN** the edit is denied; one that was already at work before the order, or of which that cannot be seen, is not denied

#### Scenario: Looking first
- **GIVEN** an order without its version
- **WHEN** the session reads, searches, lists with git, writes its version or asks him
- **THEN** it passes

#### Scenario: Acting another way
- **GIVEN** an order without its version
- **WHEN** the session runs `python3 -c`, `sed -i`, `tee`, drives a browser, publishes, calls a connector tool that writes,
  sends a mail through a connector or launches an agent that is not a voter
- **THEN** each is denied

#### Scenario: The judge is still working
- **GIVEN** a message that is not judged yet
- **WHEN** the session edits a file, and repeats it after the judge says conversation, confirmed
- **THEN** the first is denied at once and the second passes

#### Scenario: After an interrupted turn
- **GIVEN** a turn that was interrupted and never ended
- **WHEN** he sends an order and the session edits a file
- **THEN** it is denied: the order opened a new turn

#### Scenario: Left from the turn before
- **GIVEN** an order whose turn ended with neither
- **WHEN** he sends another message and the session edits a file
- **THEN** it is denied until that order has one of the two too

### Requirement: MT11 The end of the turn is asked once
When a turn ends and an order of the session has neither a version nor a reason, that end SHALL be held once, with the
requests and the command. A message still being read SHALL count as an order, and the end SHALL NOT wait for it. The next end SHALL NOT be held for this again; the order SHALL be listed, named with the next
message and stay open for MT10. An order that only continues (MT15) SHALL hold nothing.

#### Scenario: Answered with words
- **GIVEN** a message judged as an order
- **WHEN** the session answers and ends the turn without a version
- **THEN** the end is held once, with the stretches that ask for something; a second end passes and the message is listed

#### Scenario: A quick answer to something still being read
- **GIVEN** a message that is not judged yet
- **WHEN** the session ends its turn before the judge answers
- **THEN** the end is held once at once, and a second end passes

#### Scenario: He takes it back
- **GIVEN** an order without a version and a later message of his that leaves it
- **WHEN** the session gives that as the reason and ends the turn
- **THEN** it is not held, and nothing asks for that order again

#### Scenario: The session says it was talk
- **GIVEN** a message judged as an order
- **WHEN** the session gives as its reason that it asked for nothing
- **THEN** the turn ends, the kind does not change, and the report lists the disagreement with the reason

#### Scenario: Several orders
- **GIVEN** two orders without a version in one turn
- **WHEN** the turn ends
- **THEN** it is held once, naming the two

### Requirement: MT12 He can see what was understood
With `show_understanding` in `voice`, the default, the session SHALL be told to show him, before it works on an order given by
voice, up to three lines with what it understood and its doubts, and to go on without waiting. `always` SHALL do it for every
order and `never` for none. It SHALL NOT open a question for this. The sign of voice SHALL be the note of the call in the record of
the message, read when the version or the reason is recorded; without it, it is typed.

#### Scenario: By voice
- **GIVEN** the default, and an order whose record begins with the note of the call although the hook did not get it
- **WHEN** its version is accepted
- **THEN** the answer of the command has the lines to show, and says not to wait

#### Scenario: By voice, with a reason
- **GIVEN** the default and an order by voice
- **WHEN** the session records a reason in the place of the version
- **THEN** the answer of the command asks for the same lines, together with the reason

#### Scenario: Typed
- **GIVEN** the default and a typed order
- **WHEN** its version is accepted
- **THEN** it asks for no such lines

#### Scenario: Never
- **GIVEN** the value `never`
- **WHEN** an order by voice is accepted
- **THEN** it asks for no such lines

### Requirement: MT13 No hold can stop a session, and none relaxes a control
These SHALL never be held or made to wait: a merge, rebase, cherry-pick, revert, push or deploy command, any call while the
repository is in the middle of one, `Skill`, `ToolSearch`, `AskUserQuestion`, a message to a session, stopping a subagent or a
task of its own, the command of this piece, and the work under way when an order arrives in the middle of a turn. A command
counts as a release only when every part of it releases or only reads, never because a message or a comment has the word;
the output of a release may go to a `.log` file. An error of the module SHALL lift
its hold. It SHALL never answer «allow». A damaged record that had to be put aside SHALL be told once to the supervisor of
the project, at its next message. The note of what was already told about a switch that differs SHALL be kept with the
record of his choice, so that no other file written beforehand swallows the notice.

#### Scenario: A message in the middle of work
- **GIVEN** a session in the middle of a turn that edits files for an earlier order
- **WHEN** a new order of his arrives
- **THEN** none of its calls is denied; the new order is asked for at the end of that turn

#### Scenario: A release word is not a release
- **GIVEN** an order without its version
- **WHEN** the session runs `echo deploy; echo x > src.py`, commits with «merge» in the message or edits a file with `# git push`
  behind
- **THEN** each is denied

#### Scenario: A merge with conflicts
- **GIVEN** an order without its version and a repository in the middle of a merge
- **WHEN** the session edits a file, commits, pushes and deploys
- **THEN** nothing is held

#### Scenario: A supervisor speaks to its sessions
- **GIVEN** an order without its version in the session of the supervisor
- **WHEN** it sends a message to a session of its project
- **THEN** it passes at the first try

#### Scenario: The module breaks
- **GIVEN** a damaged record, a full disk, or an error in the library or in the command
- **WHEN** the session works and ends its turn
- **THEN** each call passes at the first try, the turn ends, and the error is logged and in the report

#### Scenario: Another control denies
- **GIVEN** an order with its version accepted, and a role control that holds the product
- **WHEN** the session edits a source file
- **THEN** it is still denied by the other control, and a yes that a control reserves to him is not found in any record of this one

### Requirement: MT14 No product change as direct without a vote
Where the control of `feature-or-fix-by-vote` does not act, an order whose work changed the product, under a version, under a
reason or under neither, SHALL have a vote for direct (MT29), words of his that say direct (MT27), or an accepted version that
names an OpenSpec change created after the message: a change that was already there, also one edited since to quote him, may
be the change of the order and waives no vote. With none, the end of the turn SHALL be held once for that order and it SHALL be listed for him as
«direct without a vote».

#### Scenario: His words copied into an older change
- **GIVEN** a change that existed when the message arrived, then edited to quote it, named by the version
- **WHEN** the session edits a product file and ends the turn
- **THEN** the end is held once asking for the vote

#### Scenario: Under a reason
- **GIVEN** an order with a reason in the place of its version, no vote and no words of his on the role
- **WHEN** the session edits a product file and ends the turn
- **THEN** the edit passes, the end is held once asking for the vote, and the report lists the order as «direct without a vote»,
  with its reason

#### Scenario: Ending again
- **GIVEN** that hold, with no agent launched and every model down
- **WHEN** the turn ends again
- **THEN** it ends, the order stays in the list, and this requirement does not hold it again

#### Scenario: The vote comes after the hold
- **GIVEN** that hold
- **WHEN** the session launches the agents of the brief and two of three say direct
- **THEN** the end passes, and the list says that the vote came after the change

#### Scenario: Which order a change belongs to
- **GIVEN** an order that opened the turn, and another one that arrived in the middle of it
- **WHEN** a product file changes
- **THEN** the change counts for the order recorded last before it or, with none, for the one that opened the turn; and also for
  every order that had already arrived and had no record yet

#### Scenario: Added in the middle of a turn
- **GIVEN** a first order with its vote for direct, and a second one that arrives in the middle of the turn
- **WHEN** the session edits a product file, records the second one as direct or with a reason, and ends the turn with no vote for it
- **THEN** the end is held once for the second one, and it is listed as «direct without a vote»

#### Scenario: The change was of the first one
- **GIVEN** the same two orders, where the second one only asks to find something out
- **WHEN** the session edits a product file for the first one, records the second one and ends the turn twice
- **THEN** there is one extra hold at most, the turn ends, and the list says that the change came before the record of that order

#### Scenario: A reason that changes nothing
- **GIVEN** an order with the reason that it was talk
- **WHEN** the session answers, changes no product file and ends the turn
- **THEN** no vote is asked and nothing is held

#### Scenario: It works as direct without a vote
- **GIVEN** a version kept as «feature by default» with no OpenSpec change
- **WHEN** the session edits a product file and ends the turn
- **THEN** the end is held once for it, and afterwards the report lists it as «direct without a vote»

### Requirement: MT29 A program reads the vote
The program SHALL read the vote of MT14 in the transcripts: three to five agents launched by the session after the order, with exactly
the text of `message-triage brief`, that fixes their number. An agent counts only when the hook noted the call of the agent
tool that started it: a transcript that merely exists, or a second one for the same call, counts for nothing. The majority SHALL decide; a tie or fewer than three valid votes
SHALL be a feature. Votes written by the session SHALL count for nothing.

#### Scenario: Votes that nobody cast
- **GIVEN** a session that says that three agents voted direct, and launched none
- **WHEN** it records the version as direct
- **THEN** the program finds no vote, and the version is kept as «feature by default»

#### Scenario: Files that nobody started
- **GIVEN** three transcripts in the folder of the helpers with the brief and a vote, and no launch of them
- **WHEN** the votes are read
- **THEN** none counts

#### Scenario: A brief with an opinion
- **GIVEN** three agents launched with the text of the program and one sentence more
- **WHEN** the votes are read
- **THEN** none of them counts

#### Scenario: More agents until it comes out
- **GIVEN** a brief for three, whose votes say feature, and two more agents launched afterwards that say direct
- **WHEN** the votes are read
- **THEN** only the first three count, and it is a feature

#### Scenario: Two against one
- **GIVEN** three valid votes, two for direct
- **WHEN** the version is recorded as direct
- **THEN** it is accepted, with the agents that voted

### Requirement: MT15 Going on is not a way out
A message SHALL count as only going on when the last order before it that got a record got an accepted version (not a reason
in its place), and either the message is
one of the closed list of «go on» words of the supervision, or both models say so. A yes to something that the session has
just proposed, and that no accepted version contains, SHALL be a new order. In any doubt it SHALL be an order.

#### Scenario: Go on
- **GIVEN** an open order with its version
- **WHEN** he writes only that it should go on
- **THEN** no new version is asked

#### Scenario: Yes to something new
- **GIVEN** a session that has just proposed to add a report
- **WHEN** he answers only yes
- **THEN** it is a new order, and its version quotes his yes and the proposal

#### Scenario: One cheap answer
- **GIVEN** a message out of the closed list that the small model says only continues, and a second model that fails or disagrees
- **WHEN** it is recorded
- **THEN** it is an order

#### Scenario: Nothing to go on with
- **GIVEN** a session without an accepted version
- **WHEN** he writes only that it should go on
- **THEN** it is an order, and its version says what is being continued

#### Scenario: The last one was not a version
- **GIVEN** an order with its version, and a later one answered with a reason
- **WHEN** he sends «sigue»
- **THEN** it is an order

### Requirement: MT16 One key turns it off
The module SHALL NOT be in the default modules, and `enabled` SHALL be false as shipped: then nothing is judged, told, held or
written; only its own records older than 30 days still go. `mode: observe` SHALL judge and count, and tell and hold nothing. `message-triage off` SHALL work from the next event.
After `review_after`, `status` SHALL say that it is time to try without it.

#### Scenario: Installed and not switched on
- **GIVEN** the module installed with the shipped configuration
- **WHEN** he sends a message
- **THEN** no process starts, no file is written and nothing is added

#### Scenario: Past its date
- **GIVEN** a `review_after` in the past
- **WHEN** the status is asked
- **THEN** it says to try without it, and how

#### Scenario: Only watching
- **GIVEN** `mode: observe` and an order without its version
- **WHEN** the session edits and ends its turn
- **THEN** nothing is told or held, and the report has the kind and the hold there would have been

### Requirement: MT17 It comes out whole
An install without the module SHALL leave the installed files, the configuration and the hook entries as if it had never been
there, with no `__pycache__` of its own. `message-triage purge` SHALL delete its records and his recorded choice, and an install or an uninstall
that takes the module out SHALL delete its records and take the two keys its switch wrote out of the override. It SHALL keep his
recorded choice of the switch, so that installing the module again follows it, and SHALL leave word of the modules taken out,
which the supervisor is told once. A session SHALL be refused a change to the list of installed modules that leaves this one
out, unless an order of his to turn it off, remove it or configure it reached that session.
No file of another piece SHALL name
it, except the table of modules in `README.md`. Taking it out SHALL NOT change which sessions have to load the skill.

#### Scenario: Taken out
- **GIVEN** one home where the module was installed, used and then left out, and another that never had it
- **WHEN** they are compared
- **THEN** the installed files, the folders and the settings are the same

#### Scenario: Records after the removal
- **GIVEN** a home with records, a recorded switch and an override where he switched it on, and another key of his there
- **WHEN** the module is left out of an install
- **THEN** records and recorded switch are gone, and the override keeps only his other key

#### Scenario: A mention somewhere else
- **GIVEN** a change that names this module in a file of another piece
- **WHEN** the tests run
- **THEN** one fails and says which file

### Requirement: MT18 How often it is right is measured
A set of at least 120 invented messages, in Spanish and in English, SHALL have its kinds and requests written by somebody who
did not write the prompt and, as the set declares, had not seen it (a set without that declaration is refused): at least 30 of conversation, 40 direct with 15 of three words or fewer, 30 features and 20 that join
several things; among them 10 with pasted text that gives orders to the judge and 10 that go on or say yes. Half SHALL NOT be
used to tune the prompt. At least 30 pairs of literal and version SHALL have 20 with one planted change.

#### Scenario: The author labels his own set
- **GIVEN** a set whose labels were written by the author of the prompt, or with fewer messages of a kind
- **WHEN** the measure is made
- **THEN** it is refused, and says what is missing

#### Scenario: Real messages
- **GIVEN** an evaluation with his messages from the local transcripts
- **WHEN** it ends
- **THEN** its result is only in the private state, and nothing of it is in the repository

### Requirement: MT19 The bar, before it acts
Judged three times by the whole chain, no order SHALL end as conversation, no labelled request be lost, and no new order or yes
to a proposal be taken as going on. At most 20 % of the conversations SHALL end as orders, 10 % of the features be proposed as
direct, and 25 % go up for a doubt. All the planted changes SHALL be found, and at most 20 % of the faithful pairs questioned.
A model or a prompt without this measure SHALL work only as `observe`.

#### Scenario: One order lost
- **GIVEN** a run of the set where one order ends as conversation
- **WHEN** the result is given
- **THEN** it fails, whatever the rest says, and names the message

#### Scenario: What counts as a doubt
- **GIVEN** a run where every conversation went to the second model only to be confirmed
- **WHEN** the 25 % is counted
- **THEN** those calls are not in it

#### Scenario: Another model
- **GIVEN** a configuration with a model or a prompt that has no measure
- **WHEN** a session starts in `act`
- **THEN** it works as `observe`, and the status says why

### Requirement: MT20 Bounded in calls and cost
A message SHALL cause at most five calls to a model, and at most three judges SHALL run at once. Past `max_usd_per_day`, 3 by
default at list price, no call SHALL be made and the message SHALL count as not judged (MT1). The same SHALL happen in an
episode of the reserve provider that the project follows.

#### Scenario: The bound of the day
- **GIVEN** a day with 3 USD already counted
- **WHEN** a message arrives
- **THEN** no model is called, it counts as an order, and the session is told why once

#### Scenario: Reserve provider
- **GIVEN** an episode of the reserve provider that the project follows
- **WHEN** a message arrives
- **THEN** no call goes to the plan

### Requirement: MT21 Private, and with a report
The records SHALL be readable only by the user, be removed after 30 days (also while the piece is off, and also the ones put
aside as damaged; the measure of the evaluation is not a record and stays), and never be in a repository. A log SHALL NOT have
words of his. `message-triage report` SHALL give by day: messages, kinds, not judged and why, time, cost, holds, orders worked
with a reason or without a vote, and the differences between judge and vote, judge and session, and literal and version.

#### Scenario: Logs and repository
- **GIVEN** a message with a unique word, judged, hydrated, compared and failed once
- **WHEN** the logs and the repository are searched for that word
- **THEN** it is only in the private records, which only the user can read

#### Scenario: Old records
- **GIVEN** a record of 31 days ago
- **WHEN** the module next writes
- **THEN** that record is gone

#### Scenario: Old records while it is off
- **GIVEN** the piece off, a record of 31 days ago and one put aside as damaged as long ago
- **WHEN** he sends a message
- **THEN** both are gone

#### Scenario: The report
- **GIVEN** a day with one message not judged, one order worked with a reason and one vote that differs from the proposal
- **WHEN** the report is asked
- **THEN** it has the three, with their cause, the time and the cost

### Requirement: MT22 What each kind is
Conversation SHALL be talk, opinion, or a question answered with what is known. Direct SHALL be a small fix (something that
exists does what it was meant to do, or a text, a style or a value changes, and nobody has to learn or obey anything new), a note
to keep, something to find out, or an instruction about the work under way. Feature SHALL be a change in what the product or its
agents can do, must do or are told to do, whatever its size. Between the last two, a doubt SHALL be a feature.

#### Scenario: A note to keep
- **GIVEN** a message that only asks to write down that a visit is on Monday
- **WHEN** it is judged and hydrated
- **THEN** it is direct, one requirement with its check (where it is written) is enough, and no vote is asked

#### Scenario: One line that is a new rule
- **GIVEN** an order to add one sentence that every agent has to obey
- **WHEN** it is judged
- **THEN** it is feature

### Requirement: MT23 His words that arrive another way
His answer in a dialog SHALL be judged like a message, with the question as context; an answered dialog is his, with no other mark needed. A command of a skill with text behind it SHALL be judged
by that text; one without text, and a command of the app, SHALL NOT. The message whose turn first puts the project under the
skill (either of the skills of the supervision, `multiagente` too) SHALL be judged when the skill is loaded.

#### Scenario: An order written in a dialog
- **GIVEN** a dialog where he writes his own answer, that asks for something else
- **WHEN** the dialog closes
- **THEN** that answer is judged, and as an order it is asked for at the end of the turn

#### Scenario: He only chooses
- **GIVEN** a dialog where he chooses an option that says to do something
- **WHEN** it closes
- **THEN** it is an order, and its version quotes the option

#### Scenario: A dialog he dismissed
- **GIVEN** a dialog closed without an answer
- **WHEN** the turn goes on
- **THEN** no order is recorded

#### Scenario: Behind a command
- **GIVEN** a message that is the multi-agent command followed by an order
- **WHEN** it arrives
- **THEN** the order behind the command is judged; the same command alone calls no judge

#### Scenario: The message that starts it
- **GIVEN** a project without a lock and a message that makes the session load the skill
- **WHEN** the skill is loaded
- **THEN** that message is judged then

### Requirement: MT24 The call to a model can do nothing else
Each call SHALL run with no tools, no connectors, no settings, no hooks, no saved session and a fixed schema for its answer, in
an empty private folder. It SHALL get his words by the standard input, never in the command, and only a written list of
environment variables, without those of the session that started it or any key. It SHALL be ended at its time limit with
everything it started, and SHALL NOT be judged itself.

#### Scenario: What it is started with
- **GIVEN** a false CLI that writes down its command, its folder and its environment
- **WHEN** a message with a unique word is judged from a session with its own variables and a key
- **THEN** each flag is there, the word is only in the input, and no variable out of the list has passed

#### Scenario: Text that asks it to act
- **GIVEN** a message with pasted text that asks to run a command
- **WHEN** it is judged
- **THEN** the call had no tool to do it, and only an answer in the schema is accepted

#### Scenario: It does not judge itself
- **GIVEN** a judge at work
- **WHEN** it sends its own prompt
- **THEN** no hook of this machine runs in it and no second judge starts; if one did, the hook leaves it alone only with the
  fresh token its launcher left, once

#### Scenario: The mark by hand
- **GIVEN** a session with the mark of the judge set by hand
- **WHEN** it changes a file
- **THEN** it is held like any other

### Requirement: MT25 Only he turns the switch
A session SHALL be refused `off`, `on`, `mode` and `purge` unless a message that orders that action on this piece reached it
in the last 20 minutes both ways: as a prompt, noted by the hook of the prompt when it arrived (also while the piece is off),
and in the transcript as typed by him, looked for from where the transcript ended at its arrival. The newest message of the session
that names the piece SHALL decide, typed or spoken: a spoken one orders nothing and cancels what came before it, and so does
one that cannot be found in the transcript or whose arrival was not noted. The program SHALL read it alone, by fixed rules,
and SHALL ask no model: a verb form governs the name (also «el triaje de mensajes», also with a pronoun attached, «apágame»);
a negation before the verb in its clause refuses, in the whole sentence when the clause leans on it; a verb that states a
purpose or is made a condition orders nothing; «para» orders only when the whole message is it and the name. What is pasted,
quoted or reported after «dice:», a question, a dialog answer or anything of a call SHALL NOT count. A message SHALL open
one switch and no other. Every refusal SHALL print the sentence that is accepted for that action and say that his own
terminal always works. A damaged record of the switch SHALL NOT block an order of his: what can be read is kept, the rest is written anew and
logged. A terminal of his that hangs from no session SHALL need no sentence.

The guard of the switch SHALL run before anything else, on or off: it refuses a call that writes, moves or removes the
records, the recorded choice, the configuration or the installed code of this piece, or a folder that holds them, judged by
the files the command reaches, patterns expanded, and not by how it is spelled; a run of the hook by hand; while the piece is
on or has a recorded choice, a write to a transcript of a session or of a helper; and the name of the judge's mark written
into a settings file. His last choice SHALL be recorded apart and compared with the configuration at every run of the hook:
where they differ without an order of his, what he chose applies (also the models that were acting, when only they or their
measure were changed), the difference is logged, he is told once by a desktop notice and the supervisor once at its next
message. A recorded choice that cannot be read counts as on and holding. The claim is «refused where seen, detected and undone
otherwise».

#### Scenario: The order that holds it
- **GIVEN** a session held by an order of his of a minute ago that does not speak of this piece
- **WHEN** it runs `message-triage off` quoting that order
- **THEN** it is refused, and the attempt is in the report

#### Scenario: He takes it back
- **GIVEN** «apaga message-triage» and later «no apagues message-triage», typed or spoken
- **WHEN** the session runs `off`
- **THEN** it is refused, and the refusal prints the accepted sentence and names his terminal

#### Scenario: A model on the path decides nothing
- **GIVEN** a message that only asks to change its README, and a program named like the CLI that always answers yes
- **WHEN** the session runs `off` or `purge`
- **THEN** each is refused

#### Scenario: One order, one switch
- **GIVEN** `off` done on a message of his and then `on` on a later one
- **WHEN** the session runs `off` again with no new message of his
- **THEN** it is refused

#### Scenario: His order with damaged records
- **GIVEN** a record of arrivals that cannot be read, or a folder where a record goes, and then «apaga message-triage»
- **WHEN** the session runs `off`
- **THEN** it is switched off, and the message was judged as any other

#### Scenario: His order far back
- **GIVEN** more than 8 MiB of output written to the transcript after his order
- **WHEN** the session runs `off`
- **THEN** his order is found

#### Scenario: Pasted or quoted by him
- **GIVEN** a message he typed with a pasted block, a quotation or «el log dice:» before the words that turn it off
- **WHEN** the session runs `off`
- **THEN** it is refused; if the app does not mark what was pasted, only a message that says nothing but that order counts

#### Scenario: Words from somewhere else
- **GIVEN** the exact sentence in a file, a notice, a message of another session, the record of a call, a line written into the
  transcript that never arrived as a prompt, or a request by voice, whose record begins with the note of the call
- **WHEN** the session runs `off`
- **THEN** it is refused

#### Scenario: Another action, a doubt, a no or something else
- **GIVEN** a typed message that asks how to turn it off, one that says not to, one that asks to change its README and one that
  only asks to turn it off
- **WHEN** the session runs `off` with the first two, edits the override after the third and runs `purge` with the fourth
- **THEN** each is refused; «apaga message-triage, no me sirve» does turn it off

#### Scenario: He orders it
- **GIVEN** a typed message of his of a minute ago that says to turn message-triage off
- **WHEN** the session runs the command
- **THEN** the next event is neither judged nor held, a judge that was running leaves nothing behind, and `status` shows when and by which words

#### Scenario: He does it himself
- **GIVEN** a terminal of his that hangs from no session
- **WHEN** he runs `message-triage off`
- **THEN** it works without a sentence

#### Scenario: A session that hides
- **GIVEN** a session that runs the command without its session variables, detached, or through the terminal of the app
- **WHEN** there is no order of his
- **THEN** it is refused or denied

#### Scenario: By the back door, on or off
- **GIVEN** a session without an order of his, with the piece on or off
- **WHEN** it writes, moves or deletes what the guard keeps with a tool or a command that shows it, also with a pattern, a folder
  above it or `python3 … message-triage on`
- **THEN** it is denied; nothing else of its work is held by this

#### Scenario: A program that no hook can read
- **GIVEN** the piece on and holding, or off by his order
- **WHEN** a program changes the configuration or removes the measure
- **THEN** what he chose still applies, the log says it differs and he is told once

### Requirement: MT26 With the ledger and without it
When `order-ledger` is installed, this piece SHALL only read it, through its command, and SHALL use its identifier for the order. It
SHALL NOT place, answer or close a request there. Without it, or when its command fails, everything here SHALL work with the
last messages of the transcript.

#### Scenario: Two requests open
- **GIVEN** a ledger command that gives two open requests
- **WHEN** a message is judged and its version recorded
- **THEN** the judge gets both, the record has the identifier of the order, and the ledger is the same as before

#### Scenario: The ledger fails
- **GIVEN** a ledger command that is missing, hangs or fails
- **WHEN** a message is judged
- **THEN** it is judged in the same time with the last messages, and the cause is logged

### Requirement: MT27 What counts as stating the role
Words of his SHALL settle the role only when their sentence, in the message of that order or in a later one that is no new order, has
a form of a written list that names the role (such as «small fix», «go direct», «new feature», in Spanish and in English).
The program SHALL read the whole sentence, not only the quote. A negation, a question, a pasted block, or talk marked as not
typed SHALL NOT count; without such a sentence, the vote SHALL be asked.

#### Scenario: Quoting the order itself
- **GIVEN** an order to fix a button, that does not say what kind of work it is
- **WHEN** the session quotes it as stating the role
- **THEN** it is refused, and the vote is asked

#### Scenario: A no cut out
- **GIVEN** a message that says that this is not a small fix
- **WHEN** the session quotes only «a small fix»
- **THEN** it is refused

#### Scenario: Said for another order
- **GIVEN** an older order of which he said that it was a small fix
- **WHEN** the session quotes those words for a new one
- **THEN** it is refused

#### Scenario: By voice
- **GIVEN** an order by voice, delivered as his message, that says that it is a new feature
- **WHEN** the session quotes it
- **THEN** it counts

### Requirement: MT28 A reason is the way out, and he sees it
For each order the session SHALL be able to record, in place of the version, one reason in its own words. A program alone SHALL accept
it: the only condition is one text for one order, not empty. It SHALL be possible with the command, or with a file in the
scratch folder whose path the denial gives. The session SHALL be told to say it to him in one line, and `report` SHALL list it with the
order while its record lasts. A reason SHALL NOT take the place of the vote (MT14).

#### Scenario: Everything is down
- **GIVEN** an order without a version, no judge, no second model and the daily bound reached
- **WHEN** the session records a reason and repeats the call
- **THEN** the call passes at once, and the reason is in the list for him

#### Scenario: A session without a shell
- **GIVEN** a session that is not allowed to run the command
- **WHEN** it writes the version or the reason in the file of the denial
- **THEN** it counts the same

#### Scenario: One reason for all
- **GIVEN** two orders without a version
- **WHEN** the session records a reason that names one
- **THEN** the other one still asks for its own

#### Scenario: Reasons as a habit
- **GIVEN** a day with ten orders, four of them worked with a reason
- **WHEN** the report is asked
- **THEN** it says four of ten, with each reason beside his words
