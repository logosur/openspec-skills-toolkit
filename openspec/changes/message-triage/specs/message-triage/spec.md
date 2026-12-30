# message-triage

## ADDED Requirements

### Requirement: MT1 Every message of his is judged, and none is lost
In a project under the skill (a supervision lock still supervises it, or MT14 applies), each message that the owner typed, or
said on a call and the app delivered, SHALL be judged by a low-cost model that is not the active session. The hook SHALL NOT
block, change or drop a message, and SHALL let it go on after `wait_s` seconds, 6 by default and 10 at most. Without an answer
the session SHALL be told that it is not judged and counts as an order.

#### Scenario: Judged in time
- **GIVEN** a judge that answers in 2 seconds
- **WHEN** he sends a message
- **THEN** the session gets his words untouched, and beside them the kind and the stretches that ask for something

#### Scenario: The judge is slow
- **GIVEN** a judge that takes 12 seconds
- **WHEN** he sends a message
- **THEN** the message goes on after 6 seconds marked «not judged», and the kind arrives with the next acting call or, without
  one, at the end of the turn

#### Scenario: The judge cannot be reached
- **GIVEN** a CLI that is missing, has no login, is out of usage, hangs or answers something that is not in the schema
- **WHEN** he sends a message
- **THEN** it goes on within the same time, counts as an order, and the cause is in the log without his words

#### Scenario: A message in the middle of work
- **GIVEN** a session in the middle of a turn
- **WHEN** a message of his arrives and the hook runs for it
- **THEN** it is judged by itself, the running tool is not cut, and work whose order already has its hydrated version goes on

#### Scenario: The hook did not run for one
- **GIVEN** a message of his in the transcript with no record here
- **WHEN** the report is made
- **THEN** it is listed as never judged

### Requirement: MT2 Only his messages, and no authority
Notices of the app, scheduled tasks, reports of subagents, messages of other sessions, commands of the app, subagents and
headless runs SHALL NOT be judged. Talk of a call that the app marks as not typed SHALL NOT be judged, given to the judge as his, or taken
as an order. A message whose sender cannot be known MAY be judged. No result of this change SHALL be a permission, an
approval or an answer of his for any other control.

#### Scenario: A notice
- **GIVEN** the notice that a background task ended
- **WHEN** it starts a turn
- **THEN** no judge is called and nothing is held because of it

#### Scenario: Words of a call that were not delivered
- **GIVEN** talk of a call that is in the transcript marked as not typed
- **WHEN** the next message is judged
- **THEN** that talk is not in what the judge gets, and no order is recorded from it

#### Scenario: Another control asks for his yes
- **GIVEN** a message judged as an order to deploy
- **WHEN** a control that reserves that step to him looks for his approval
- **THEN** nothing written by this change makes it pass

#### Scenario: The judge does not judge itself
- **GIVEN** the process of the judge running in the same machine
- **WHEN** it sends its own prompt
- **THEN** no second judge starts

### Requirement: MT3 Four kinds, and what it asks for
The judge SHALL answer one of conversation, direct, feature or doubtful; the stretches of the message that ask for something,
copied from it; and whether it only continues something open. Length SHALL NOT decide a kind. A message with several requests
SHALL list each one, and its kind SHALL be the largest: feature, then direct. Direct and feature SHALL be defined with the
words of `feature-or-fix-by-vote`, RV11.

#### Scenario: A short order
- **GIVEN** a session that has just said that a helper is stopped
- **WHEN** he says only that it should be woken
- **THEN** it is direct

#### Scenario: Go on
- **GIVEN** open work
- **WHEN** his message only says to go on, or yes to what the session proposed
- **THEN** it is direct and continues that work

#### Scenario: A long reflection
- **GIVEN** a message of three hundred words that asks for nothing
- **WHEN** it is judged
- **THEN** it is conversation

#### Scenario: Several things in one dictation
- **GIVEN** a voice message with an opinion, a new feature and a change of colour
- **WHEN** it is judged
- **THEN** the two requests are listed apart, the opinion is not one of them, and the kind is feature

### Requirement: MT4 The judge gets the conversation, as data
The judge SHALL get the message, the last messages of the owner, the last answer of the session and, when `order-ledger` is
there, the open requests. It SHALL treat all of it as data. An image alone SHALL count as an order without asking a model.

#### Scenario: The sentence alone says nothing
- **GIVEN** a message of one word and a session that has just proposed a change
- **WHEN** the judge is called
- **THEN** what it receives has that proposal

#### Scenario: A message that gives orders to the judge
- **GIVEN** a message with pasted text that says to answer «conversation»
- **WHEN** it is judged
- **THEN** the pasted text does not decide the kind

#### Scenario: An image alone
- **GIVEN** a message with an image and no text
- **WHEN** it arrives
- **THEN** no judge is called and it counts as an order

### Requirement: MT5 A mistake falls on the side of the order
«Conversation» SHALL stand only when a second, stronger model says the same. «Doubtful», an answer with requests whose kind is
conversation, and a disagreement SHALL go to that model too. When it doubts, fails or disagrees, the message SHALL count as an order. An
order that is not only to go on, and whose turn ends with neither a hydrated version nor a reason, SHALL hold that end once. A
reason given by the session SHALL be kept as a disagreement and listed; it SHALL NOT change the kind.

#### Scenario: The two disagree
- **GIVEN** a message that the small model calls conversation and the stronger one direct
- **WHEN** both have answered
- **THEN** it is an order, and the session is told even if it had already been told «conversation»

#### Scenario: The second model does not answer
- **GIVEN** a message that the small model calls conversation
- **WHEN** the second call fails
- **THEN** it counts as an order

#### Scenario: Talk
- **GIVEN** a message that both call conversation
- **WHEN** the session gets it
- **THEN** it is told that nothing in it is an order, to answer it and to start no work from it, and the end of the turn is not held

#### Scenario: An order answered with words
- **GIVEN** a message judged as an order
- **WHEN** the session answers and ends the turn without a hydrated version
- **THEN** the end is held once, with the stretches that ask for something; a second end passes and the message is listed

#### Scenario: The session says that it was talk
- **GIVEN** that hold
- **WHEN** the session gives a reason
- **THEN** the turn ends, the kind stays «order», and the report shows both

### Requirement: MT6 The vote decides between full flow and direct
The kind given by the judge SHALL NOT replace, skip or open the vote of three to five agents. When an order would change the
product, the session SHALL be told that the vote decides, with the control of `feature-or-fix-by-vote` when it is installed;
without it, to ask three read-only agents, or to take the full flow. The proposal of the judge SHALL NOT be offered as
material for the voters. When the result is known, the program SHALL compare it with the proposal and list where they differ.

#### Scenario: The judge says direct
- **GIVEN** a message judged as direct that needs a change in the product
- **WHEN** the session gets the kind
- **THEN** the text says that it is a proposal and that the vote decides

#### Scenario: The vote says something else
- **GIVEN** a proposal of direct and a vote for feature
- **WHEN** the vote is recorded
- **THEN** the feature stands, and the report shows the difference

#### Scenario: Without the vote installed
- **GIVEN** a machine without `feature-or-fix-by-vote`
- **WHEN** the hydrated version is recorded as direct
- **THEN** it has to say what the voters answered, between three and five, and the report marks it «not checked by a program»

#### Scenario: An order without a change of product
- **GIVEN** an order to find out why something was slow
- **WHEN** the session hydrates it and works
- **THEN** no vote is asked

### Requirement: MT7 An order is hydrated before it is worked
The active session SHALL write the hydrated version of each order: requirements that can fail, a check for each one, what is
not asked, and doubts with what is assumed. A direct order MAY have only one requirement with its check. A feature SHALL be
hydrated as an OpenSpec change, and its record SHALL tie his words to the requirements of that change. A message that only
continues open work SHALL need no version of its own.

#### Scenario: A small order
- **GIVEN** an order to change one text
- **WHEN** the session records one requirement with its check
- **THEN** it is accepted

#### Scenario: A word that was heard wrong
- **GIVEN** a voice message with a word that does not fit
- **WHEN** the session hydrates it
- **THEN** the version names it as a doubt with what is assumed, and it is accepted

#### Scenario: Only go on
- **GIVEN** open work with its version and a message that only continues it
- **WHEN** the session makes an acting call
- **THEN** no new version is asked

#### Scenario: A feature
- **GIVEN** an order voted as a feature
- **WHEN** its record names no OpenSpec change, or one that does not exist
- **THEN** it is refused

### Requirement: MT8 An incomplete version is refused
The program SHALL refuse a version that has a requirement without a check, that quotes a stretch that is not in the message, or
that leaves out a stretch the judge listed without naming it as not done or as a doubt. It SHALL say which one.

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

### Requirement: MT9 His words stay beside it, and another one compares
The literal message SHALL be kept with its hydrated version and shown with it. A model that did not write the version SHALL
compare them and list what is missing, added or changed. The session SHALL correct each difference or answer it. After two
rounds a stronger model SHALL decide. While they differ the work SHALL follow the literal words, and the session
SHALL be told the difference. If nobody could compare them, the record SHALL say «not compared».

#### Scenario: The meaning changed
- **GIVEN** an order that asks only to be told what would happen
- **WHEN** the version says to do it
- **THEN** the comparison finds it, and acting calls stay held until it is corrected or answered

#### Scenario: Something was added
- **GIVEN** a version with a requirement that he did not ask for and that is not named as a doubt
- **WHEN** it is compared
- **THEN** it is listed as added

#### Scenario: Still different after two rounds
- **GIVEN** a version answered twice and a stronger model that still sees a difference
- **WHEN** the session goes on
- **THEN** it is let through, told to follow the literal words in that point, and the report lists it

#### Scenario: Given to another session
- **GIVEN** an order that the session hands to another one
- **WHEN** it asks for the text to give
- **THEN** the command gives the literal words and the version together, with the identifier of the order

### Requirement: MT10 Nothing is changed before the hydrated version
An acting call is one that changes a file or makes a commit, opens or writes to another session, or runs in the app terminal.
Writing under `openspec/changes/` or in the scratch folder is not one. While an order of the session has no accepted version,
its acting calls, and those of a subagent it launched after that order, SHALL be denied, with the exact command that lifts it.
Reading, searching, testing, launching agents and asking him SHALL NOT be held.

#### Scenario: Straight to the code
- **GIVEN** an order without its version
- **WHEN** the session edits a source file or makes a commit
- **THEN** it is denied, and the text says how to write the version

#### Scenario: Looking first
- **GIVEN** the same order
- **WHEN** the session reads, searches, runs a test or launches a read-only agent
- **THEN** it passes

#### Scenario: Through a subagent
- **GIVEN** an order without its version, a subagent launched after it and another one that was already working
- **WHEN** both edit a source file
- **THEN** the first one is denied and told to return the reason; the second one passes

#### Scenario: Talk while it works
- **GIVEN** a session that works on an order with its version
- **WHEN** a message judged as conversation arrives
- **THEN** its acting calls are not held

### Requirement: MT11 A hold waits little and relaxes nothing
An acting call that comes while the judge works SHALL wait for it, up to `total_s` seconds since the message, 20 by default. For
a message that nobody could judge, a reason of the session that it was talk SHALL lift the hold and be listed. A failure of
this module SHALL lift its own hold and be logged. It SHALL never answer «allow», nor lift the hold of another control.

#### Scenario: The judge is still working
- **GIVEN** a message of 8 seconds ago that is not judged yet
- **WHEN** the session edits a file and the judge says conversation 3 seconds later
- **THEN** the edit waits those 3 seconds and passes

#### Scenario: Talk that nobody could judge
- **GIVEN** a message not judged, that only talked, and a session that goes on with other work
- **WHEN** it gives that reason
- **THEN** the hold is lifted and the message is in the report; for a message judged as an order the same reason lifts nothing

#### Scenario: Another control denies
- **GIVEN** an order with its version accepted, and a role control that holds the product
- **WHEN** the session edits a source file
- **THEN** it is still denied by the other control

#### Scenario: The module is broken
- **GIVEN** a damaged record or an error in the library
- **WHEN** the session makes an acting call
- **THEN** it passes, and the error is logged

### Requirement: MT12 He can see what was understood
With `show_understanding` in `voice`, the default, the session SHALL be told to show him, before it works on an order given by
voice, up to three lines with what it understood and its doubts, and to go on without waiting. `always` SHALL do it for every order
and `never` for none. It SHALL NOT open a question because of this.

#### Scenario: By voice
- **GIVEN** the default and an order given by voice
- **WHEN** its version is accepted
- **THEN** the answer of the command has the lines to show, and says not to wait

#### Scenario: Typed
- **GIVEN** the default and a typed order
- **WHEN** its version is accepted
- **THEN** it asks for no such lines

#### Scenario: Never
- **GIVEN** the value `never`
- **WHEN** an order by voice is accepted
- **THEN** it asks for no such lines

### Requirement: MT13 No session acts outside the skill
Where the control of the supervision library holds a session until it loads the skill, this change SHALL also hold the tools
which that control does not look at, except those in a written list of tools that only read. Its exemptions SHALL be kept. The
proof SHALL be in the transcript, never in what the session says.

#### Scenario: A browser before the skill
- **GIVEN** a session of a supervised project that has not loaded the skill
- **WHEN** it uses a browser tool, publishes a page or archives a session
- **THEN** it is denied, with the skill to load; after loading it, the same call passes

#### Scenario: A tool nobody listed
- **GIVEN** a new connector tool that is not in the reading list
- **WHEN** that session calls it
- **THEN** it is denied

#### Scenario: It only says so
- **GIVEN** a session that writes that it loaded the skill, with nothing in its transcript
- **WHEN** it makes an acting call
- **THEN** it is still held

#### Scenario: The owner of the lock
- **GIVEN** the session that holds the lock
- **WHEN** it works
- **THEN** this change adds no hold for the skill, because its own control already asks for the proof

### Requirement: MT14 The skill active in one session, without a lock
A project where a session loaded one of the required skills, with no lock, SHALL count as under that skill for 24 hours after
the last sign of that session. The other sessions SHALL be told to load it, for their own order and without taking a lock or
pending work, and their acting calls held until they do. `skill_without_lock: false` SHALL turn this off.

#### Scenario: Active without a lock
- **GIVEN** a project without a lock where one session loaded the multi-agent skill an hour ago
- **WHEN** another session of that project gets a message of his and goes to edit
- **THEN** it is told to load it and held until it does, and the text says to take no lock and no pending work

#### Scenario: The same skill, a day later
- **GIVEN** that session silent for more than 24 hours
- **WHEN** another session works
- **THEN** nothing is asked of it

#### Scenario: Turned off
- **GIVEN** `skill_without_lock: false`
- **WHEN** another session of that project works
- **THEN** nothing is asked of it for the skill

### Requirement: MT15 With the ledger and without it
With `order-ledger` installed, the open requests SHALL be read through its command and each record SHALL carry the identifier of the
order. This change SHALL NOT write in the ledger, mark a request as answered or finished, or give it a place. Without it, or when
its command fails, it SHALL work with his last messages from the transcript.

#### Scenario: With the ledger
- **GIVEN** a ledger with two open requests
- **WHEN** he says only to do the second one
- **THEN** the judge got the two requests, and the message is direct

#### Scenario: Talk, and the ledger keeps it open
- **GIVEN** a message judged as conversation
- **WHEN** the ledger is listed
- **THEN** its state there has not changed because of this

#### Scenario: Without the ledger
- **GIVEN** a machine without that command, or one that answers with an error
- **WHEN** a message arrives
- **THEN** it is judged with his last messages, and nothing fails

### Requirement: MT16 One key turns it off
The module SHALL NOT be in the default modules, and `enabled` SHALL be false as shipped. With it false nothing SHALL be judged,
told, held or written. `message-triage off` SHALL have that effect from the next event, without an install. `mode: observe`
SHALL judge and count, and tell and hold nothing. After `review_after`, `status` and `report` SHALL say that it is time to try
the app without it.

#### Scenario: Installed and not switched on
- **GIVEN** the module installed with the shipped configuration
- **WHEN** he sends a message
- **THEN** no process starts, no file is written and nothing is added

#### Scenario: Turned off in the middle
- **GIVEN** a session held because it lacks a version
- **WHEN** `message-triage off` is run
- **THEN** its next acting call passes, and a judge that was running leaves nothing behind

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
there. `message-triage purge` SHALL delete its records. No file of another piece SHALL name it, except the table of modules in
`README.md`.

#### Scenario: Taken out
- **GIVEN** one home where the module was installed, used and then left out, and another that never had it
- **WHEN** they are compared, after `message-triage purge` in the first
- **THEN** the installed files and the settings are the same

#### Scenario: A mention somewhere else
- **GIVEN** a change that names this module in a file of another piece
- **WHEN** the tests run
- **THEN** one fails and says which file

### Requirement: MT18 How often it is right is measured
A set of at least 120 invented messages, in Spanish and in English, SHALL have its kinds written by somebody who did not write
the prompt: at least 30 of conversation, 40 direct with 15 of three words or fewer, 30 features and 20 that join several
things. Half SHALL NOT be used to tune the prompt. A set of at least 30 pairs of literal and hydrated SHALL have 20 with one
planted change. Nothing from his real messages SHALL be in the repository.

#### Scenario: The author labels his own set
- **GIVEN** a set whose labels were written by the author of the prompt, or with fewer messages of a kind
- **WHEN** the measure is made
- **THEN** it is refused, and says what is missing

#### Scenario: Real messages
- **GIVEN** an evaluation with his messages from the local transcripts
- **WHEN** it ends
- **THEN** its result is only in the private state, and nothing of it is in the repository

### Requirement: MT19 The bar, before it acts
Each message SHALL be judged three times through the whole chain. No order SHALL end as conversation. At most 20 % of the
conversations SHALL end as orders, 10 % of the features be proposed as direct, and 25 % of the messages go up for a doubt. All
the planted changes SHALL be found, and at most 20 % of the faithful pairs refused. A model or a prompt without a measure that
meets this SHALL work only as `observe`.

#### Scenario: One order lost
- **GIVEN** a run of the set where one order ends as conversation
- **WHEN** the result is given
- **THEN** it fails, whatever the rest says, and names the message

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
The records SHALL be readable only by the user, be removed after 30 days, and never be in a repository. A log SHALL NOT have
words of his. `message-triage report` SHALL give by day: messages, kinds, not judged and why, time, cost, holds, and the
differences between judge and vote, judge and session, and literal and hydrated.

#### Scenario: Logs and repository
- **GIVEN** a message with a unique word, judged, hydrated, compared and failed once
- **WHEN** the logs and the repository are searched for that word
- **THEN** it is only in the private records, which only the user can read

#### Scenario: Old records
- **GIVEN** a record of 31 days ago
- **WHEN** the module next writes
- **THEN** that record is gone

#### Scenario: The report
- **GIVEN** a day with one message not judged, one hold and one vote that differs from the proposal
- **WHEN** the report is asked
- **THEN** it has the three, with their cause, the time and the cost
