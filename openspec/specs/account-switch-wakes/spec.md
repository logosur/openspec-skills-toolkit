# account-switch-wakes Specification

## Purpose

TBD - created by archiving change account-switch-wakes. Update Purpose after archive.

## Requirements

### Requirement: Supervisors wake first, by the lock they own
After an account switch the stopped sessions SHALL be woken in this order: the owners of a supervisor lock and the idle
watchers, then the questions sessions that owe a dialog, then the rest. The owner of a lock SHALL count as a supervisor however
old its heartbeat is. In each class, the sessions of a paused project SHALL go last. On a large plan the supervisors go in
waves and the rest is let through at once.

#### Scenario: The limit kept the supervisors from beating
- **GIVEN** sixteen stopped sessions, a plan with little quota and supervisors whose heartbeats are seventeen hours old
- **WHEN** the first wave opens
- **THEN** it takes two supervisors, although the titles of other sessions sort first

### Requirement: Every project with a supervision has its supervisor back
After a switch every supervisor lock that was not released SHALL be checked, in every project and subproject, and its owner
SHALL be working again or be named with what holds it. That includes a supervisor that was already stopped before the switch,
whatever the age of its heartbeat. The only one left out SHALL be the one its owner ordered to leave asleep.

#### Scenario: A supervisor that was dead before the switch
- **GIVEN** a lock whose owner last beat three days before the switch
- **WHEN** the switch is claimed
- **THEN** it is listed with the others and takes its place in a wave

### Requirement: Which rule wins for a supervisor after a switch
Two limits apply to every stopped session: one that would cost `ask_from_tokens` or more waits for the owner's approval, and,
with `fresh_context_tokens` above 0 (0 by default, which is off), one whose thread is that long is not reopened by any automatic
message and its work goes to a fresh session by the verified relay. With `after_switch_supervisors` on, neither applies to a
supervisor of the live switch: it SHALL return in its own conversation, without a question. Every other long or expensive session
SHALL keep both limits, also after a switch. Above the pass SHALL stand an order to leave the session asleep, the
owner's refusal, and an account that answers nobody. While the key is off and the approval is on, `status` and `audit` SHALL say
in one line that the supervisors do not return by themselves.

His refusal of a session SHALL stand until he says otherwise or works there: neither the time that passes, nor a session that
becomes idle, nor another switch SHALL end it.

#### Scenario: Conversations of real size with both limits on
- **GIVEN** supervisors of 200000 tokens and more in several projects, both limits on and the key on
- **WHEN** one claimant follows its instructions to the end
- **THEN** each was sent its wake and nobody was asked about one of them

#### Scenario: A worker as long as them
- **THEN** it is not reopened, and it waits for the owner or for its relay

### Requirement: Only what is settled leaves the list
A listed session SHALL leave the list of the switch only when it holds the notice, ran a turn since the switch, was archived or is
asleep by order, or when its last turn ended by itself and it supervises nothing. One cut inside a turn that wrote after the switch and less than two minutes ago is too recent to tell: it SHALL
stay listed, take no place in a wave, be sent nothing and be looked at again in every pass, and the switch SHALL NOT be closed
meanwhile. What it wrote before the switch is no proof that it works, and a transcript that cannot be read proves nothing. A row
that left because of a mark he lifts later SHALL come back at the next claim.

#### Scenario: Cut inside a turn moments before the claim
- **GIVEN** a supervisor, or a work session, whose last entry is a tool result nobody answered, written 30 seconds before the claim
- **WHEN** the two minutes are over and it ran no turn
- **THEN** it is sent its notice, once

#### Scenario: It was still working
- **WHEN** it answers after the switch, gets the notice from another claimer or is asleep by order
- **THEN** it is sent nothing

### Requirement: The switch is for every session
A work session SHALL be looked at again in every pass exactly as a supervisor is: one that the switch cut inside a turn, also in the
middle of a command, of a thought or between a text and its tool, and one whose record or conversation could not be read when the
switch was noticed. What decides is what was open at the moment of the switch, never what came after it. The approval of an
expensive resume, the admission by memory and the text of a paused project stay as they are.

#### Scenario: Cut in the middle of a command
- **GIVEN** a work session whose last entry is a tool call without its result
- **WHEN** the account changes
- **THEN** it is listed by the switch, or by the next pass when it could not be read then, and it is sent its notice once

#### Scenario: Found too late
- **GIVEN** a work session that the switch cut and that no pass could see
- **WHEN** it is found more than 60 minutes after the switch, whether or not the switch was closed
- **THEN** it is sent nothing and the switch does not open again: the audit names it, and `supervisor-lock wait --owner` tells the
  supervisor of its project, who decides

#### Scenario: Found too late and nobody supervises its project
- **GIVEN** one found too late in a project without a supervisor
- **THEN** the audit says that something differs, and the owner is told its name once

#### Scenario: It had a turn since
- **WHEN** it ran any turn after the switch, whoever started it
- **THEN** the switch did not leave it stopped, and it is sent nothing

#### Scenario: The last lines of the process that was stopped
- **GIVEN** an answer dated within five seconds after the switch, with no prompt after the switch before it
- **THEN** it belongs to the turn that was cut, and the session is sent its notice

#### Scenario: It was stopped before the switch
- **GIVEN** a work session with an unfinished turn whose last entry is more than fifteen minutes older than the logout, and that the app
  did not close at the logout
- **THEN** it is sent nothing: the audit names it, and `supervisor-lock wait --owner` tells the supervisor of its project
- **AND** when the app's log says later that it was closed then, it is sent its notice as the others

#### Scenario: The app's log does not show the switch
- **GIVEN** the same session, and a log that cannot be read or that shows no process closed at the switch
- **THEN** nothing proves that it was stopped before: the audit says that something differs, and when nobody supervises its project the
  owner is told once, by its name
- **AND** what a log said once counts for the whole life of the switch, also after it rotates: the sessions that it named stay named,
  and one whose record arrives afterwards is a cut of the switch

#### Scenario: The owner, or the pause of its project, had stopped it
- **GIVEN** a turn that ends in «interrupted by user», or whose last entry is older than the pause of its project
- **THEN** it is sent nothing and is not named; an interruption in the moment when the app closes it at the logout is the app's, and is a cut

#### Scenario: Nothing was cut
- **WHEN** it works, ended its turn by itself, is archived, was quiet long before the switch or the owner is writing in it
- **THEN** it is sent nothing

### Requirement: A notice settles nothing, the answer after it does
A session that was sent a notice and did not answer SHALL be sent a second one ten minutes later (fifteen when its process was born
after the switch and lives), and never a third. A send that the app refused is not a notice: it is tried again every ten minutes for the
hour in which everybody is brought back. The app's answer says it, in the conversation of the sender; without one, the conversation of the
recipient does, and when that cannot be read the send counts. The session is then named as not recovered in the audit and in the late notice. The message
gate writes down each notice it lets go, and judges each send with the same rule as the list. `done` does not close the switch
while a notice waits for its answer. A later cut by the limit counts anew.

#### Scenario: It died before answering
- **GIVEN** a session that holds its notice and has no answer after it
- **WHEN** ten minutes have passed
- **THEN** it is listed again and sent the second one, by the same claimant or another

#### Scenario: The app refuses it
- **GIVEN** sends that the gate let go and the app refused
- **WHEN** the reason is over within the hour
- **THEN** the next send is its first notice; after the hour, the owner is told that the app did not deliver them

#### Scenario: Two without an answer
- **WHEN** the second one is not answered either
- **THEN** the gate refuses a third, `done` closes the switch, and the owner is told its name once

### Requirement: No doubt is for ever
A session that wrote after the switch and has not answered yet SHALL be held as one that may be working for two minutes since it wrote,
or longer while its process, born after the switch, lives; whatever its kind, for the gate as for the list, and fifteen minutes at
most since its last entry: a new one begins another doubt. A file dated in the future says nothing: the date inside its last line decides, and without one the session was cut.

#### Scenario: A file dated in the future
- **WHEN** its conversation has a date later than now
- **THEN** it is sent its notice as any other, and the claimant ends

#### Scenario: A long thought
- **GIVEN** a session that the app opened again after the switch and that is silent for three minutes
- **THEN** it is sent nothing, and it is settled when it answers

### Requirement: A place in a wave is for a row that can go
A row that waits for the approval, or that the owner refused, SHALL NOT take a place in a wave, and SHALL give back the one it
had. The next candidate SHALL be asked and take the place in the same pass. A wave SHALL NOT grow beyond its size. A place
granted and not sent SHALL be given back when the next wave opens, and the sessions that had fewer places SHALL go first, so that
what could be sent at once never exceeds one wave. No wave SHALL open while the use of the 5-hour window cannot be read.

#### Scenario: Claimants that die before sending
- **GIVEN** eight supervisors and claimants that take a wave and never send it
- **WHEN** four waves have opened
- **THEN** each offered two sessions, and the eight had a place

#### Scenario: The first candidates wait for approval
- **GIVEN** three supervisors whose resume waits for approval
- **WHEN** the first wave opens
- **THEN** the two next supervisors take its places, and the three keep the reason of the approval

#### Scenario: Everything waits
- **GIVEN** a wave in which every row waits for approval
- **WHEN** the owner approves one
- **THEN** it takes a place of that same wave

### Requirement: The quota is the one of the destination account, and is worked out again
The app changes account before the credentials of the CLI do. The plan and the usage SHALL be believed only when the
organization of the CLI's login is the destination of the switch and the credentials did not change between the two questions.
Until then they are not known: the command SHALL wait up to 45 seconds and read again, only in the first 5 minutes of the
switch and never under the lock of the record, and SHALL NOT store the previous account's plan or usage as the destination's.
Every step (`mine`, `remote-next`, a claim and a rescue) SHALL work the quota out again, whatever was stored.

While a supervisor waits for its wave or for memory, `remote-next` SHALL send no Remote Control notice, and SHALL say when a
stopped session can go. Its loop SHALL still end, and the notices that wait SHALL stay queued for the next claim.

A large plan whose usage can be read and has no 5-hour window SHALL be treated as a large plan, also at the moment of sending.
An answer that cannot be read, or one without any known window, SHALL stay conservative.

#### Scenario: The credentials arrive 34 seconds later
- **GIVEN** a switch from a small plan at 100 % to a large one, and the CLI still in the previous account
- **WHEN** the claimant asks for its list and the credentials change meanwhile
- **THEN** the list has the first wave of supervisors, and the stored plan is the new one

#### Scenario: The CLI never reaches the new account
- **WHEN** it is still in the previous one
- **THEN** each supervisor is reported as stopped with that reason

#### Scenario: Only weekly windows
- **GIVEN** a large plan whose usage answer has `five_hour` null and a weekly window
- **WHEN** the switch is claimed
- **THEN** no session waits for quota, except the supervisors of the pass, which go two per wave

#### Scenario: The use is read between the list and the send
- **GIVEN** a place given while the use could not be read, because a session of the switch answered
- **WHEN** the send reads an answer without a 5-hour window and with the weekly one below 100 %
- **THEN** it goes; with the week at 100 %, a use about to be paid apart, a 5-hour window at the stop or an answer that has no
  number for either window, it waits

### Requirement: An account that answers nobody wakes nobody

While the destination account has its 5-hour or its weekly window at 100 % and no extra usage pays for more, no wake of any
kind SHALL be sent, on any plan: neither the resumes nor the Remote Control notices. That is read again at the claim, by every
command of the claimant and at the send. What waits SHALL be named with that reason and with the time of the reset when it is
known, the owner SHALL be told once, and the wakes SHALL go on by themselves once the account answers again. Below 100 % the
weekly window stops nothing: the stop below it is of the 5-hour window alone.

#### Scenario: A large plan with its week spent

- **GIVEN** a large plan without a 5-hour window and the weekly one at 100 %
- **WHEN** the resume task claims the switch
- **THEN** nothing is sent, each supervisor is named with the weekly limit, and after the reset they are woken

#### Scenario: The week fills between the list and the send

- **THEN** the send is refused, nothing is asked of the owner, and the same row goes when the account answers again

### Requirement: The switch does not end while a session waits
While a listed session waits for quota, memory or the owner's approval, the switch SHALL NOT expire, in any of its readers
(account-switch, the sender gate, the pause and the fallback hold), and a claimant SHALL NOT close it. After the last wait there
SHALL be a whole lifetime to send that wave. Its life SHALL be bounded as «The life of a switch counts from when the account
answers» says. The owner SHALL be able to close it by hand. A rescue
SHALL NOT be due while no waiting session could go.

#### Scenario: A quota window that takes hours
- **GIVEN** a switch twenty hours old with a row deferred for quota
- **WHEN** the claimant sends it the resume in its wave
- **THEN** the sender gate and the pause let it through

#### Scenario: A supervisor that was not sent its wake
- **WHEN** the claimant asks to close the switch and a supervisor was neither sent its wake nor refused by the owner
- **THEN** it is refused, with its name and its reason, and only the owner can close it by force

### Requirement: A session cut again goes on in the next waves
A session whose last answer is a usage-limit error dated after the switch SHALL count as stopped again, whatever it received or
ran before that error, also when an earlier claim dropped it from the list. It SHALL queue again, in waves of the configured
size and with the configured stop, also on a plan that let everything through at once. The place it used in the open wave SHALL
stay used. The sender gate SHALL judge a repeated resume from that error on.

#### Scenario: The window fills minutes after the first wave
- **GIVEN** two supervisors woken by the first wave and cut by the limit, and fourteen sessions still waiting
- **WHEN** the window resets hours later
- **THEN** the sixteen go on in waves of two, the supervisors first

### Requirement: An optional pass for the supervisors of a switch
With `after_switch_supervisors` on (off by default), a session that owns a supervisor lock and is listed in the live switch
SHALL be resumed without the cost approval, in its own conversation, two per wave and with no new wave from the configured
stop on, on every plan, whatever list of small plans the machine keeps. Where the only window is the weekly one there is nothing
for that stop to measure: the waves are still of two, and what stops them is that window at 100 %. One claimant SHALL open every
wave until none is left. Every use SHALL be bound to the switch and logged with its cost.
The pass SHALL last until the supervisor is back: one the limit cuts again SHALL go in a later wave without a question. A wake
that never reached the session SHALL use nothing. Three wakes that reached it SHALL be the most in one switch; after them it
SHALL be asked about as any other, and the owner SHALL be told once, by name. The stop and the place in the wave SHALL be checked
again at the moment of sending; a use that cannot be read SHALL count as full.
The pass covers what the switch stopped, not a later cut. It SHALL end 48 hours after the switch could begin, which is room for
several resets of the 5-hour window. A cut more than 6 hours after the last wake of a supervisor that has worked since (one
window and a margin) SHALL be an ordinary one.
The sender gate SHALL ask for it only for a message it let through as a resume of that switch. A refusal by the owner, a wake
that would bill extra usage and every other session SHALL keep the approval as it is. Another waker SHALL wait for the switch
without opening a question.

#### Scenario: A supervisor above the threshold
- **GIVEN** the key on and a supervisor of 300000 tokens in the open wave
- **WHEN** the claimant sends it the resume
- **THEN** it goes without a question, and once it has worked a second resume asks

#### Scenario: Only a weekly window, and it fills between two waves
- **GIVEN** four supervisors, a large plan without a 5-hour window and the first wave sent
- **WHEN** the weekly window is at 99 % ten minutes later
- **THEN** the second wave of two goes
- **WHEN** it is at 100 % instead
- **THEN** nothing is sent, the two are named with that reason, and they go after the reset

#### Scenario: Cut again inside the switch
- **GIVEN** three supervisors, two of them woken and cut by the limit twenty minutes later
- **WHEN** the window resets
- **THEN** the three go in waves of two and nobody is asked

#### Scenario: Cut every time
- **WHEN** a supervisor was woken three times and the limit cut it each time
- **THEN** it waits for his approval and he gets one notice with its name

#### Scenario: The window fills between the claim and the send
- **WHEN** the 5-hour window is at 85 % when the claimant sends
- **THEN** the message does not go, he is not asked, and it goes in a later wave

#### Scenario: An ordinary cut three days later
- **WHEN** the switch is still open and the limit cuts a supervisor that had been working
- **THEN** its resume asks

#### Scenario: Outside a switch
- **GIVEN** the key on and no live switch
- **WHEN** something would wake that supervisor
- **THEN** it waits for the owner's approval

### Requirement: What waits for its wave is not woken by its own stopped tasks
A row deferred for quota SHALL be held from the notices of its stopped tasks for as long as it is deferred, as the rows
deferred for memory or approval are.

#### Scenario: A monitor of a deferred session ends
- **GIVEN** a session deferred for quota
- **WHEN** the notice of its stopped task arrives
- **THEN** the notice is held until the session has its wave

### Requirement: A refused relay leaves one owner and tells it
No relay SHALL be issued or accepted for a stopped session that is awake again. A relay refused to the session it was meant for
SHALL be over: its ticket SHALL NOT be accepted later, the new session SHALL be told to archive itself, and the original SHALL
be told, once, in its next turn. A session that is not the expected one SHALL NOT end a ticket. The control that makes a new
session load its skills SHALL let the acceptance command through when it is alone. While a supervisor lock cannot be read no relay
SHALL be issued or accepted, because nobody can tell what the original is responsible for.

#### Scenario: The lock is damaged
- **WHEN** the new session accepts a relay and a lock file cannot be parsed
- **THEN** it is refused, the lock is left as it was, and both sessions are told

#### Scenario: The original woke up first
- **GIVEN** a relay ticket for a stopped supervisor that then woke up
- **WHEN** the new session accepts it
- **THEN** it is refused and told to archive itself, and the original keeps the supervision and learns of it

### Requirement: The approval question has one live place in its own project
A session SHALL only ever ask the owner about stopped sessions of its own project, by every path: the prompt hook, the session
that has the account switch, the commands that show and answer a batch, and the questions sessions. A worktree counts as its
checkout. The project of a batch and the project of a session SHALL be told as the question queue tells them: by the path of the
root folder, never by its name. Two folders with one name SHALL have a batch, a question and a desktop notice each, and the notice
of the second SHALL say its folder. A folder that is no project SHALL count as its own. A session whose folder is gone SHALL be
given none. An open batch that an older version mixed SHALL keep its id for the project of its folder, SHALL show only the
sessions of that project, and the others SHALL go to a batch of their own in the next pass.

When no questions session of a batch can ask (it does not run, it waits for approval itself, or its wake has been owed for
more than five minutes), the question SHALL go to one live session of that project the owner is in: the session that has the
account switch, if it is of that project and he has just typed there, or the first session of that project he types in. Each
project SHALL have its own place, so two projects may ask at once, each in its own. While a session holds the place no other
session of the project SHALL be told and no wake SHALL be owed for those batches; the place SHALL pass on when its session has
no process, or after an hour without a dialog on screen. The record of an older version, with one place for every project, SHALL
be read, and SHALL give its session only the batches of its project.

When he types in no session of a project, nobody else SHALL ask: its batch SHALL stay open, and its desktop notice SHALL say where it
is answered. Where no session can ask, because the folder is gone or the project is paused, the notice SHALL say so and that it is
answered in the notice itself, and SHALL NOT promise a question. A project that is paused or asleep by his order SHALL NOT ask. Several projects stopped at once SHALL give one
desktop notice.

A questions session listed for a batch that ends before it was told anything SHALL be listed again for the next one its project owes, unless that project is paused.
The session that asks SHALL never wait for the answer it has to ask for: the questions session of an open batch is not held by
the cost of its own wake, in a wave or at the send, also when it is in that batch itself. After a switch each one that owes a
question SHALL be woken right after the supervisors, with a text that says which batches to present, and SHALL be told once.

One whose thread is above `fresh_context_tokens` SHALL NOT be reopened for it. Its supervisor SHALL be told to open a fresh one
with `supervisor-lock handoff --questions`, which takes over the mailbox and the open batches by the verified relay. Without a live
supervisor the question SHALL go to the first session of that project the owner types in, and he SHALL get one notice. Meanwhile `status`,
`audit` and the list of batches SHALL say that the question has not reached him, and no pass SHALL plan the notice.

An approval SHALL be recorded only by the session that asks about the batch, and there, outside a questions session, only with
his message in it. No session SHALL approve its own resume. His typed order for a session that needs a relay SHALL open the
relay from the session where he typed it, if it is of the same project; in another one it SHALL open nothing and say where the
question is answered. What he presses on the desktop notice of a batch SHALL be his yes for that batch, with his words, whatever
folder the explanation opens in: the relay SHALL be opened from there and accepted. The command of one notice SHALL NOT open the
sessions of another batch.

#### Scenario: He presses «Reanudarlas» on the notice and a session needs a relay
- **GIVEN** the notice of a batch whose session has a long thread, explained in a folder of no project
- **WHEN** he chooses to resume it there
- **THEN** the relay is opened from that session, and the fresh one is accepted

#### Scenario: Two projects in folders with the same name
- **GIVEN** a stopped session in each, and a questions session of the first
- **WHEN** the batches are made
- **THEN** there are two, the questions session shows only its own, and the other is asked about in a session of its folder

#### Scenario: The folder of the project is gone
- **WHEN** its batch is announced
- **THEN** the notice says that no session can ask about it and that it is answered there

#### Scenario: Every questions session is stopped
- **GIVEN** two projects whose batches wait and no questions session that can ask
- **WHEN** the owner types in a session of the first one, or of one of its worktrees
- **THEN** that session gets the question of its project and not the other, and a second session of that project gets none

#### Scenario: He types in a project that has nothing waiting
- **GIVEN** the batch of one project
- **WHEN** the owner types in a session of another project, or orders that batch there
- **THEN** nothing is asked there, the order is told where the question is answered, and the batch stays open with its notice

#### Scenario: The questions session died with the switch
- **GIVEN** a batch of some days ago and a stopped questions session that is expensive itself
- **WHEN** the supervisors have had their places
- **THEN** it takes the next one and presents the batch, and the revive task does not tell it again

#### Scenario: A questions session with a long thread
- **GIVEN** `fresh_context_tokens` at 200000, a batch and its questions session of 300000
- **WHEN** its supervisor opens a fresh one that accepts the relay
- **THEN** the fresh one presents the batch at once and the old one is never woken

#### Scenario: Nobody has answered
- **WHEN** the session that holds the place records an approval without a recent message of his
- **THEN** it is refused and the sessions keep waiting

### Requirement: An approval is used only by a wake that reached the session
His yes SHALL be used up only together with a send that the gate allowed, and SHALL come back when that wake never reached the
session. Until then it SHALL stand for as long as it is valid, whatever else the pass sends, and neither a session that becomes
idle nor another switch SHALL close it. A project he paused after his yes SHALL use up nothing.

What he approved SHALL go first in a pass of the revive task, the supervisors before the rest. N supervisors approved after the
claimant finished SHALL all be sent within ⌈N / `revive_max_per_pass`⌉ passes, as far as memory lets them start. A notice of a
switch sent late by another session SHALL stay refused, and the refusal SHALL say who delivers the wake and when.

#### Scenario: Two questions in the same pass
- **GIVEN** an approved supervisor and two questions sessions that owe a question, with a cap of two per pass
- **WHEN** the pass runs
- **THEN** the supervisor goes, and its approval is used only when its message goes

### Requirement: Looking at the plan changes nothing
`supervisor-lock revive --look` SHALL show what a pass would wake without writing a plan, counting an attempt or asking for an
admission, and its help SHALL say so. Only the run that is going to send SHALL plan and count.

#### Scenario: A supervisor looks before the task runs
- **WHEN** the scheduled task runs a minute later
- **THEN** its plan is the same as if nobody had looked

### Requirement: A session its owner ordered to leave asleep
A project SHALL be able to declare, in `asleep` of its own `supervision.json`, sessions that nothing automatic wakes: the whole
project, a subproject or a session. It SHALL be in force as soon as it is written. Such a session SHALL be left out of the waves
of a switch, of the revive task, of the questions about resumes and their figures, of the Remote Control list and of the report
of stopped supervisors, which MAY say in one line that it is asleep by order. An approval of every session SHALL NOT include it,
and one given before SHALL NOT be delivered. What the owner types in it SHALL work as in any other.

#### Scenario: He approves them all
- **GIVEN** a subproject left asleep and a batch of its repository
- **WHEN** he approves every session
- **THEN** the sessions of that subproject are neither in the figures nor woken

### Requirement: Remote Control comes back in every session that had it
After an account switch every open session that had Remote Control before it, resumed or not and whatever its project, SHALL be
listed by `account-switch remote-check` until it reads "on". A session with a process SHALL be given it with the app's own
switch, which costs it no turn, without a quota per switch. One without a process cannot be given
it: it gets it back when it next runs a turn, and until then `remote-check`, `status` and `audit` SHALL name it as still off, with
that reason; no turn SHALL be run only for that beyond the short notices of the pass. A refusal (an open question, still connecting) SHALL be tried again. The switch SHALL NOT end while one is
missing, for `remote.give_up_min` minutes; what is missing then SHALL reach the owner once, by name. Paused projects and
retired helper sessions SHALL be left out, and every count SHALL say how many are out. Neither a claimant with nothing to send nor
the age of the notices SHALL end the switch before. A notice already sent is not a Remote Control: that session SHALL stay
listed, and the audit SHALL count it as a difference. So SHALL a session whose notice was deferred: the registered behaviour
`AS-REMOTE-NOTICE` says so and replaces `AS-REMOTE-CONTROL`, which said the opposite.

What a session reports SHALL be kept as reported. Where the app's log shows Remote Control being enabled, only that SHALL
confirm it. An open session whose record is missing or damaged in the new account SHALL stay listed, by the name another account
has for it, and with that reason.

A run of a scheduled task SHALL NOT use the app's switch, because the app asks the owner there: every session in bypass
permissions that starts meanwhile, opened or resumed, SHALL be asked to do it.

#### Scenario: A resumed supervisor without Remote Control
- **WHEN** a session of the switch has been resumed and its Remote Control is still off
- **THEN** it stays listed and the switch is not finished

#### Scenario: The time is over
- **WHEN** one is still missing after the limit
- **THEN** he gets one notice with its name, and the switch can end

#### Scenario: A session without a process
- **GIVEN** an open session that had Remote Control and has no process after the switch
- **WHEN** the audit runs
- **THEN** it names it as still off, «sin proceso: lo recupera en su próximo turno», and stops naming it once it has run a turn

#### Scenario: The first session dies with the errand
- **WHEN** a second session in bypass permissions starts and one is still missing
- **THEN** it gets the errand too

### Requirement: Supervisors still stopped are reported with their reason
When `resume_admission.supervisors_late_min` minutes have passed since the switch, or since the last supervisor that came back, and one is
still stopped, `account-switch status`, `account-switch audit` and the watchdog SHALL name it with the reason that holds it, also
when the switch was closed. The owner SHALL be told once for each stop, by name. A supervisor he refused himself SHALL be named
and SHALL NOT cause a notice.

#### Scenario: Supervisors waiting half an hour after the switch
- **WHEN** the watchdog runs and some supervisors wait for approval and others for their wave
- **THEN** each has its own reason and he gets one notice, however many times the watchdog runs

### Requirement: Damaged state never reads as nothing pending
When the record of the switch or a store of the resume approval is damaged, its last good copy SHALL be read, the damaged file
SHALL be kept beside it and the owner SHALL be told once. An empty file, one of another shape and one that is gone while its
copy is there SHALL count as damaged. So SHALL the record of the relays, which never stops a wake by being damaged. The copy SHALL be written before the file, so that it is never older: his refusals, the
approvals already used and the passes already used are in it.

When his decisions can be read from neither, no session that was stopped by then SHALL be woken, however cheap, until he
decides about it again. When the switch can be read from neither, `status` SHALL say that it is not known whether something is
left, SHALL NOT say that there was no switch, and a stopped session SHALL be costed as after a switch, with a cold cache.

Accepted limit: these files belong to the user. Whoever can forge the record of a switch as this user can also write an
approval, so a forged record is not defended against. It can only ever wake a session that owns a supervisor lock and is stopped.

#### Scenario: The list of waiting resumes is cut in half
- **WHEN** `pending.json` cannot be parsed
- **THEN** the resumes that waited are still listed and he is told once

#### Scenario: His decisions are lost
- **GIVEN** a supervisor he refused
- **WHEN** `approvals.json` is damaged, emptied or deleted
- **THEN** it is still refused, or without a copy it waits for him, and no pass or approval is given twice

#### Scenario: The record of the switch is not a record
- **WHEN** `event.json` is `null`, `[]`, `"x"`, half a file or gone
- **THEN** the good copy is used, he is told once, and no reader fails

#### Scenario: One entry of the record is not a session
- **GIVEN** a record with an entry that is not an object or lacks one of its two ids, first, in the middle or last in any of its lists of sessions
- **WHEN** `mine`, `status`, `audit`, the rescue or the message gate read it
- **THEN** it counts as no entry: it lets nothing pass and holds nobody back, and the others are woken as without it
- **AND** `status` says how many were left out, also after the record is written again without them

#### Scenario: No entry of the record is a session
- **WHEN** the record lists sessions and none of them is an object with its two ids
- **THEN** the record is damaged: the good copy is used and, without one, the gate denies and `status` says that it is damaged

### Requirement: Only the machine writes its own switch
One function SHALL say where the state of the switch is, for whoever reads or writes it. A process SHALL write nothing in the folder
of the machine, by whatever name it reaches it, when the home that it uses or any place where it finds its data (locks,
conversations, the app's sessions, log and settings, the login, the approvals) is not the machine's, or when it runs inside a
test. A variable that says where such data is SHALL be in the list of those places. `account-switch status` SHALL still read the
record there, say that it is a rehearsal, and check nothing. It SHALL say so once on its error output, with the reason and how to name a folder of its own, and it
SHALL NOT mark a damaged record either, because the notice to the owner goes with that mark. A process that names its own folder
SHALL write there. What the gates read SHALL NOT depend on any of this, so nothing passes them that did not pass before.
When the library that reads the switch is missing, damaged or of another version, each control SHALL answer as strictly as it does
with no switch on record, and the gate that holds stopped tasks SHALL go on holding them.

Accepted limit: a process that a test starts and detaches is not seen as part of it. The gate that holds stopped tasks keeps the
usual place for when the library is missing, because without it it would hold less.

#### Scenario: A rehearsal with its own locks
- **GIVEN** a switch on record and a process with `SUPERVISOR_LOCK_HOME` in another folder and no `ACCOUNT_SWITCH_STATE`
- **WHEN** it runs the watchdog with `--notify`
- **THEN** no file of the machine's switch changes, the owner is told nothing, and the process says why

#### Scenario: The status of a rehearsal
- **WHEN** `account-switch status` runs with other locks and no `ACCOUNT_SWITCH_STATE`
- **THEN** it ends with 0, shows the switch on record and says that it is a rehearsal, and it neither writes nor asks the account

#### Scenario: Another home that is a link to the real one
- **WHEN** a process with another `HOME` whose `.claude` is a link to the machine's would write
- **THEN** it writes nothing and says that its home is not the one of this user

#### Scenario: A test with the real home
- **WHEN** a test run, or a process it started, would write with no variable set
- **THEN** it writes nothing and says that it runs inside a test

#### Scenario: The library of another version
- **GIVEN** a library that lacks a function the gate of messages asks for
- **WHEN** a session writes to another project, with the marker of the switch or without it
- **THEN** the message is denied, as it is without the library

### Requirement: A use that cannot be read never leaves the supervisors asleep
While the use of the destination account cannot be read, the last reading of that organization SHALL be used when it is still
good. Without one, nothing SHALL go for ten minutes from the switch; then one supervisor alone, and the rest in their waves once
it has answered. One cut by the limit SHALL mean no use until the hour it gives. A work session SHALL never be the one that goes
without his yes, and an archived or sleeping session SHALL never be the probe.

#### Scenario: The endpoint refuses every question
- **GIVEN** six supervisors and a use that cannot be read
- **WHEN** ten minutes have passed since the switch
- **THEN** one goes, and after its answer the rest go two per wave, with no question to him

### Requirement: The pass covers only the exact notice
The gate of the sender SHALL let a supervisor through with the pass only for the text printed for that session and that switch,
sent by the claimant. The same text SHALL be repeated only while nothing reached the session, with the same pass.

#### Scenario: An order added to the notice
- **WHEN** another session, a work session or the claimant with a longer text sends it
- **THEN** it is refused

### Requirement: Supervisors cut again after the claimant closed the switch come back by themselves
Within the life of the switch, supervisors that the limit cuts after `done` SHALL open it again and go in waves without asking
him. One closed by force SHALL stay closed for what it left, and a cut out of its life SHALL be an ordinary one.

#### Scenario: Six cut after the close
- **GIVEN** a switch closed with its six supervisors woken
- **WHEN** the limit cuts the six and the window resets
- **THEN** they return two by two and nothing is asked

### Requirement: The stops hold at the moment of sending, whatever the size
No new wave from the configured stop of the 5-hour window and no wake with a spent week SHALL hold at each send and in the
revive task, for a conversation of any size.

#### Scenario: A small supervisor past the stop
- **GIVEN** 70 % of the window used and supervisors still to go
- **WHEN** the resume task, the revive task or another waker asks
- **THEN** none is woken

### Requirement: The life of a switch counts from when the account answers
A switch SHALL live seven days from the moment the destination account could answer, and fourteen days from the switch at most.

#### Scenario: The week was spent for six days
- **WHEN** the account answers again
- **THEN** the sessions that waited still have their wave, and nothing goes on after fourteen days from the switch

### Requirement: A supervisor no wake has reached is listed or named
A supervisor whose record in the app arrives late SHALL be listed and woken, in the open switch or in one already closed. One
that no wake can reach (no record, a damaged one, one without a conversation or archived) SHALL be named to him with that reason
until its lock is released.

#### Scenario: The record arrives after the claim
- **THEN** the next pass lists that supervisor and sends it its wake

### Requirement: Each stop is told once
A stopped supervisor SHALL be told to him once; the same one stopped again later SHALL be told again, and waves that go on SHALL
not count as a stop. Every open supervisor without Remote Control SHALL be told, also one that had it off before the switch.

#### Scenario: Woken and cut again
- **WHEN** a supervisor he was told of comes back and is stopped for another half hour
- **THEN** he is told a second time, and no more while it stays stopped

### Requirement: What he ordered asleep is declared where it is read
While `after_switch_supervisors` is on, `account-switch doctor` SHALL fail while one entry of `asleep_ordered` of the machine has
no matching `asleep` in the `supervision.json` of its project.

#### Scenario: Only one subproject is declared
- **GIVEN** the whole project in `asleep_ordered` and only one of its subprojects declared
- **THEN** doctor names it as not declared

### Requirement: No notice to reload the skill for one left asleep
The notice that asks a supervisor to reload a changed skill SHALL not be planned, asked about, counted or written down for one
left asleep by his order.

#### Scenario: The skill changes
- **GIVEN** two supervisors, one of them of a subproject left asleep
- **WHEN** the revive task plans
- **THEN** only the other one is named, and the log does not mention the sleeping one
