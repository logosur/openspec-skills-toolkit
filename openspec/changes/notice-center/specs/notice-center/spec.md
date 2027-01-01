## ADDED Requirements

### Requirement: One notice per slot on screen
The service SHALL keep at most one notice that asks for a decision and at most one passing notice on the desktop, whatever the number of open matters, and SHALL withdraw its previous notice of a slot before another one of that slot appears.

#### Scenario: Forty matters
- **GIVEN** a present developer and an empty desktop
- **WHEN** 40 decisions with different keys are posted within 10 seconds
- **THEN** after the grouping wait there is one notice, its title gives 40, it lists 4 and says "and 36 more"

#### Scenario: A new matter joins the one on screen
- **GIVEN** a decision notice on screen
- **WHEN** another decision is posted
- **THEN** after the grouping wait there is still one notice, and it lists both

#### Scenario: Another one within the interval
- **GIVEN** a decision notice that appeared one minute ago
- **WHEN** a normal matter is posted
- **THEN** it is in the notice after the grouping wait without a banner, and one banner comes when the interval ends

#### Scenario: Decisions and news at once
- **WHEN** 3 decisions and 5 informative matters are open
- **THEN** the desktop has received one notice of each slot

### Requirement: Nothing obsolete is shown
A matter that was resolved, whose life ended or whose check answers that it no longer holds SHALL NOT be shown, and SHALL leave the notice on screen without a new banner. A check that fails in any other way SHALL keep the matter.

#### Scenario: Resolved while on screen
- **GIVEN** a notice with two matters
- **WHEN** one is resolved
- **THEN** within 2 seconds the notice lists the other one only, and no banner appears

#### Scenario: The last one is resolved
- **WHEN** the only matter on screen is resolved
- **THEN** the notice is withdrawn within 2 seconds

#### Scenario: Its time passed
- **GIVEN** a matter valid until a given time and an absent developer
- **WHEN** the developer returns after that time
- **THEN** it is not shown

#### Scenario: The check says it is over
- **GIVEN** a decision whose check exits 1
- **WHEN** it is about to be shown
- **THEN** it is closed as resolved and nothing is sent to the desktop

#### Scenario: News held behind an urgent banner
- **GIVEN** a passing notice that the desktop has not displayed yet
- **WHEN** the life of its matters ends
- **THEN** the service withdraws it

#### Scenario: The check cannot answer
- **WHEN** the check exits 3, is missing or takes more than 10 seconds
- **THEN** the matter is kept and shown

### Requirement: Absence holds notices
While the developer is absent the service SHALL make nothing appear: it only withdraws or quietly rewrites what is there. On return it SHALL drop what no longer holds and show the rest as one notice per slot.

#### Scenario: A night
- **GIVEN** an absent developer, 60 postings of 12 matters, 9 of them resolved before the return
- **WHEN** there is input again
- **THEN** one decision notice appears with 3 matters, and none was sent before

#### Scenario: A short and a long absence
- **GIVEN** a decision that appeared and was not closed
- **WHEN** the developer returns after 10 minutes, and another day after 2 hours
- **THEN** nothing appears the first time, and it appears once the second time

#### Scenario: All solved
- **WHEN** every matter was resolved or expired before the return
- **THEN** nothing is sent

#### Scenario: Presence cannot be read
- **WHEN** the desktop offers no presence interface
- **THEN** the developer counts as present

### Requirement: Repetitions are one matter
Posting an open key again SHALL update it without a new appearance, unless its state changes, its severity rises or it becomes a decision. A different text, count or time SHALL NOT bring it back.

#### Scenario: A timer that repeats
- **GIVEN** a seen decision
- **WHEN** it is posted 20 times with other figures in its text
- **THEN** nothing is sent and its count is 21

#### Scenario: It gets worse
- **GIVEN** a seen decision with state `quiet`
- **WHEN** it is posted with state `limit`
- **THEN** it appears again

#### Scenario: The life of an informative matter
- **WHEN** an informative matter of 600 seconds is posted again at second 500
- **THEN** it still ends at second 600

#### Scenario: Comes and goes
- **GIVEN** a seen decision resolved 5 minutes ago
- **WHEN** it is posted again
- **THEN** it is open and seen

### Requirement: Closing means seen
A notice closed by the developer SHALL mark its matters as seen: they stay open, do not come out on their own and are counted when a matter not seen appears. Closing SHALL NOT record any answer. A notice that expires, is withdrawn by the service or is lost with the desktop SHALL NOT count as seen.

#### Scenario: Closed and quiet
- **WHEN** the developer closes a notice with 2 matters and nothing changes
- **THEN** nothing is sent during the following 24 hours

#### Scenario: Counted with the next one
- **WHEN** a third matter is posted after that
- **THEN** one notice shows it and says that there are 2 earlier ones

#### Scenario: The desktop restarts
- **WHEN** the owner of the notification service changes while a notice is open
- **THEN** its matters are not seen, old identifiers are forgotten and one notice is sent to the new owner

#### Scenario: The service restarts
- **GIVEN** a decision notice on screen
- **WHEN** the service restarts and the notice is pressed
- **THEN** the one on screen is a new notice, the earlier one was closed, and the press opens the explanation

### Requirement: A decision says where its answer goes
A matter SHALL be a decision only when its sender names a waiting batch of resumes, or what was
tried before concluding that only a person can do it. Any other SHALL be stored as informative. The service SHALL NOT
record answers by itself, and a decision tied to a batch SHALL end when the batch is closed, wherever it was answered.
What something is already mending SHALL be only in the list until that way is exhausted.

#### Scenario: A question already answered elsewhere
- **GIVEN** a decision of a batch of resumes
- **WHEN** the batch is answered in another session
- **THEN** the decision is closed the next time it would be shown, and within the recheck time if it is on screen

#### Scenario: Something a task will solve
- **GIVEN** a stopped supervision that the revival task is going to wake
- **WHEN** the watchdog posts it
- **THEN** it is informative and only in the list, and it becomes a decision, and comes out, only when the revival is exhausted

#### Scenario: Nothing wakes a supervision that ended its turn without a watcher
- **GIVEN** its matter in the list
- **WHEN** it has been quiet for an hour and no automatic way has woken it
- **THEN** it is a decision on screen

### Requirement: Only what needs a decision insists
An informative matter SHALL be shown at most once, in a transient notice that never stays until attended, and only within its life. A matter with a decision pending SHALL have no end of its own unless its sender declares one, and a relative one SHALL count only from when the developer closed it or from its last repetition. Opening its explanation SHALL NOT count as an answer: 24 hours later a matter that is still open SHALL be told again.

#### Scenario: News while present
- **WHEN** 3 informative matters are posted within the grouping wait
- **THEN** one transient notice lists them and the service sends nothing else about them

#### Scenario: Same news an hour later
- **WHEN** the same informative key and state is posted again after one hour
- **THEN** it is stored and not shown

#### Scenario: News that got old
- **WHEN** the developer returns 11 minutes after an informative matter with the default life
- **THEN** it is not shown and `notice list --all` has it

#### Scenario: Nobody was there
- **GIVEN** a decision whose sender gave a life of 12 hours
- **WHEN** the developer returns three days later and it is not resolved
- **THEN** its notice comes out

#### Scenario: Opened and not decided
- **WHEN** 24 hours pass after the press and the matter is still open, whether its session was shown, sent, archived by anybody or deleted
- **THEN** its notice comes out again, without the matters that were resolved or left as they are

### Requirement: Pressing opens an explanation to decide on
Pressing a decision notice SHALL open one session in the desktop app that already contains an explanation of every open matter of the notice, with numbered options and their consequences. It SHALL answer on screen at once, run one preparation at a time, and fall back to a filled draft when the session cannot be prepared or opened within its limits.

#### Scenario: A press
- **WHEN** the notice is pressed
- **THEN** "Preparing the explanation…" replaces it within 1 second, one session identifier is prepared and that one is opened

#### Scenario: A sender that offers nothing to choose
- **WHEN** a decision without options is pressed
- **THEN** its explanation offers to put it right in that session or to leave it as it is

#### Scenario: Several signals of one press
- **WHEN** the desktop emits the same press 5 times
- **THEN** one session is prepared

#### Scenario: Already solved
- **WHEN** every matter stops holding between the notice and the press
- **THEN** it says that it is already solved and no model is called

#### Scenario: No usage left in the account
- **WHEN** the preparation exits with an error or passes its limit
- **THEN** a draft is opened with the facts and the options readable in it

#### Scenario: Nothing can be opened
- **WHEN** neither the session nor the draft can be opened
- **THEN** the notice comes back saying so and its matters are not seen

#### Scenario: Pressed again without changes
- **GIVEN** a session prepared for the same matters with the same states
- **WHEN** the notice or `notice open` is used again
- **THEN** that session is opened and no model is called

#### Scenario: Pressing the notice that could not be opened
- **WHEN** the notice that says so is pressed
- **THEN** it is tried again, and the press is not taken as a close

#### Scenario: A matter with its own action
- **GIVEN** a sign-in matter with an action
- **WHEN** its button is pressed
- **THEN** its command runs and no explanation is prepared; pressing the body explains, as in any other

#### Scenario: The service restarts after a press
- **GIVEN** an app that was closed and that the press started
- **WHEN** the service restarts
- **THEN** the app goes on

### Requirement: The temporary session has an owner and an end
The service SHALL record each session it opened with its matters and its time, and SHALL consider it finished when those
matters are resolved and it has not been used for 10 minutes, or 24 hours after its last use. `notice sessions --finished` SHALL list the finished ones that are not
archived, for the task of the app that archives. The session SHALL NOT count as work of a project nor be resumed by an
account change or by the revival task.

#### Scenario: Its matters are resolved
- **WHEN** the last matter of a session is resolved and nobody uses it for 10 minutes
- **THEN** the session is listed as finished until `notice sessions --archived` names it

#### Scenario: Left as it is
- **WHEN** the developer chooses there to leave the last matter as it is and nobody uses the session for 10 minutes
- **THEN** it is listed as finished, and the matter is told again only if it changes

#### Scenario: Settled while it is being read
- **WHEN** the last matter of a session is resolved and the developer has written in it in the last 10 minutes
- **THEN** it is not listed as finished yet

#### Scenario: Sent from a draft
- **WHEN** a session sent from a draft is quiet for 30 minutes and none of the matters that drafts were opened for in the last 24 hours is waiting
- **THEN** it is listed as finished

#### Scenario: Forgotten
- **WHEN** 24 hours pass with its matters open and nobody uses it
- **THEN** it is listed as finished, and pressing the notice, which is out again, prepares another one

#### Scenario: Archived before it is noted
- **WHEN** the app already says that a session is archived and `notice sessions --archived` names it
- **THEN** it is noted and the exit code is 0

#### Scenario: Deleted in the app
- **WHEN** the developer deletes a session of a press
- **THEN** it is not listed as finished

#### Scenario: An account change
- **WHEN** the account changes with a temporary session open
- **THEN** it is not among the sessions to resume

### Requirement: The explanation handles text as data
The preparation SHALL run without tools, settings, hooks or project files, in a folder outside any repository, and without the variables of a parent session. Matter texts SHALL travel inside a block declared as data, where they cannot close it. An option SHALL be applied only after the developer chooses it, with `notice choose`, which runs the stored command and nothing taken from the texts.

#### Scenario: Text with orders
- **WHEN** a matter text contains the end mark of the block followed by instructions
- **THEN** the mark is neutralised and the text stays inside the block

#### Scenario: A restricted routine
- **WHEN** `routines notify` receives a check, an action or an option
- **THEN** it exits 2 and stores nothing

#### Scenario: A yes that needs the words of the developer
- **WHEN** `notice choose` applies an option whose command asks for them
- **THEN** it runs with the text of `--order` whole, in the environment of that session, and without that text or without the version that was explained it exits 2 and runs nothing

#### Scenario: Choosing too late
- **WHEN** `notice choose` is used on a resolved matter, or on one that changed after it was explained
- **THEN** it exits 3 and runs nothing

### Requirement: Only listed commands are stored
A command SHALL be stored only if script, subcommand and options are in the configured list of its use: what runs by itself, or what the developer chooses. Nothing that records an answer SHALL run by itself.

#### Scenario: A command that is not in the list
- **WHEN** a matter is posted with a check, an action or an option whose script is allowed with another subcommand
- **THEN** it is stored without that command, which is never run

#### Scenario: A check that would record an answer
- **WHEN** a matter is posted with a check that approves or refuses a resume
- **THEN** it is stored without that check

### Requirement: No notice is lost and none needs the service
`notice post` SHALL exit 0 only once the matter is stored or delivered. Without a live service that processes, a decision SHALL reach the desktop directly in a single replaced notice whose text gives the command that opens the explanation. A piece that notifies SHALL NOT fail or wait more than 5 seconds because of a notice.

#### Scenario: Service stopped
- **WHEN** 5 decisions are posted with the service stopped
- **THEN** the desktop receives them replacing the same notice; when the service starts it closes it and shows what is still open

#### Scenario: Service alive but stuck
- **GIVEN** a service that holds its lock and has left a matter unprocessed for more than 20 seconds
- **WHEN** a decision is posted
- **THEN** it is delivered directly, and that notice is closed when the service processes again

#### Scenario: A rehearsal
- **GIVEN** a program with another home, with a store of its own or inside a test, started with or without the address of the real desktop
- **WHEN** it notifies, by the center, the client without it or the stand-in
- **THEN** nothing reaches the real desktop

#### Scenario: A rehearsal that presses
- **WHEN** a rehearsal opens the explanation of a matter
- **THEN** no session is prepared nor opened with the programs of the machine

#### Scenario: Module not installed
- **WHEN** a piece notifies in an installation without the module
- **THEN** it does so as before this change, with an ordinary notice

#### Scenario: The same thing told three times without the service
- **GIVEN** an installation without the module, or one whose program fails
- **WHEN** a piece posts the same key three times
- **THEN** the desktop has one notice, with what the last one said, also when they are simultaneous

#### Scenario: A new desktop without the service
- **GIVEN** a notice sent before the developer logged in again
- **WHEN** its key is posted in the new desktop
- **THEN** it never takes the place of the notice of another key

#### Scenario: Damaged store
- **WHEN** a matter file cannot be read
- **THEN** it is set aside, the others are served and `notice doctor` says so

### Requirement: Event driven
The service SHALL wake only for a change in the store, a desktop signal, its next deadline or the systemd watchdog, and SHALL call a model only after a press.

#### Scenario: Ten quiet minutes
- **WHEN** nothing happens for 10 minutes with matters open and seen
- **THEN** the service has neither woken for its own reasons nor written the store

### Requirement: The same trouble in several places is one line
Matters of a notice whose titles are equal up to a colon SHALL be one line that names up to 4 of them and how many more.

#### Scenario: Resumes of three projects
- **WHEN** the resumes of three projects wait and nothing else does
- **THEN** the notice has that title once and the three names

### Requirement: Inhibition, silence and order
Matters held by another open one or silenced by configuration SHALL be listed and not shown. The notice SHALL order by severity and then by age, and an urgent matter SHALL NOT wait more than 5 seconds for others.

#### Scenario: Account without usage
- **GIVEN** the matter of an account without usage is open
- **WHEN** 6 supervisions stop
- **THEN** only the first one is shown, and the others come out if they still hold when it ends

#### Scenario: Urgent goes first
- **WHEN** an urgent matter arrives after 5 normal ones
- **THEN** it is the first line and the notice stays until attended

### Requirement: Every sender goes through it
Every piece of the toolkit that notifies SHALL do it through the client with a stable key, a declared kind and a resolution that can happen or a life. A test SHALL fail when a file outside the allowed list starts `notify-send`. `routines notify TITLE TEXT` SHALL keep working.

#### Scenario: A new direct call
- **WHEN** a script of `global/` starts `notify-send` by itself
- **THEN** the repository test names the file and fails

#### Scenario: A supervision recovers
- **GIVEN** the notice of a stopped supervision
- **WHEN** the watchdog sees it healthy
- **THEN** its matter is resolved in that pass

#### Scenario: A supervision that ends stopped
- **WHEN** its lock is released or its project paused
- **THEN** its check answers that it no longer holds

#### Scenario: A stop that gets worse
- **GIVEN** an informative stop already notified
- **WHEN** the revival is exhausted
- **THEN** the watchdog posts it again as a decision

#### Scenario: A supervision that waits for an answer
- **WHEN** the watchdog finds it stopped in a question to the developer
- **THEN** it is posted as a decision in that pass, also if an earlier version had told it and left nothing in the list

#### Scenario: The session of a resume was archived
- **GIVEN** a batch of resumes waiting for a yes
- **WHEN** its only session is archived in the app
- **THEN** the batch closes at the next pass and its notice leaves the screen, and it is not asked again while the session stays archived

#### Scenario: Two supervisions stopped by an account change, and one comes back
- **GIVEN** the matter of the differences of an account change, with two stopped supervisions
- **WHEN** one of them works again, and the other gets more time for it
- **THEN** the next look of the watchdog, or any audit, leaves only the other in the text, without a banner; with none left the matter is resolved

#### Scenario: What an account change left and nobody has to do anything about
- **WHEN** the differences have neither a stopped session that only the developer can open nor a sidebar that nobody put back
- **THEN** they are told once as news, and wait for nobody

#### Scenario: A batch of resumes is answered
- **WHEN** the batch closes, wherever it was answered
- **THEN** its matter is resolved

#### Scenario: The same sessions stop waiting and wait again
- **GIVEN** the matter of a project's resumes, closed by the developer without answering
- **WHEN** its batch ends unanswered and another one is made with the same sessions within the time of a flap
- **THEN** it does not come out again, and one with another session does

#### Scenario: Resumes of a paused project
- **WHEN** a session of a paused project waits for approval
- **THEN** it is only in the list, and it comes out when the project is resumed

#### Scenario: A routine works again
- **WHEN** a failed routine ends well
- **THEN** its matter is resolved

#### Scenario: Three failures in a row
- **GIVEN** a routine whose failure was notified two hours ago
- **WHEN** it fails for the third time in a row
- **THEN** its matter becomes a decision at that moment

#### Scenario: A routine that will not run again
- **WHEN** a failed routine is disabled or removed
- **THEN** its matter is resolved

### Requirement: Outside scripts can be covered
The stand-in for `notify-send` SHALL turn a plain call into a matter and SHALL run the real program, never itself, for a call that waits, asks for an identifier, replaces or has actions.

#### Scenario: A plain critical call
- **WHEN** a script calls it with `-u critical`, a title and a text
- **THEN** there is a decision with the key of its application and title, which ends two days after it is closed or last repeated

#### Scenario: A script tells the end of its trouble
- **WHEN** two calls have the same replacement hint of the desktop
- **THEN** the second takes the place of the first

#### Scenario: A call with a button
- **WHEN** it is called with `-A`
- **THEN** the real program receives the same arguments and its output and exit code are returned

### Requirement: The state can be inspected
`notice list` SHALL show the open matters with the reason why each one is or is not on screen, `--all` the recent ended ones, and `notice doctor` SHALL exit 1 naming what does not work. `notice replay FILE` SHALL tell how many notices a recorded log would have produced, without sending any.

#### Scenario: Why is it not shown
- **WHEN** a matter is held, silenced, seen or waiting for the return
- **THEN** its line says which one

#### Scenario: Replaying a log
- **GIVEN** a log of 1,000 notices of 4 repeating families
- **WHEN** it is replayed
- **THEN** it prints the exact number of banners that the configured times give for that log, and sends nothing
