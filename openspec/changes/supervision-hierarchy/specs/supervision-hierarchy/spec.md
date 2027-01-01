## ADDED Requirements

### Requirement: H1 One root per project, and only the root is permanent
The owner of the `main` lock SHALL be the root of its project and answer for every other session, mission, scope and
helper of that project. Only the root SHALL enter guard duty or be told to stay with nothing to do. `beat --phase guardia`
of any other lock SHALL be refused with exit 7 and SHALL name how it ends instead.

#### Scenario: A supervisor of a scope asks for guard
- **GIVEN** live locks of `main` and `app-web`
- **WHEN** the owner of `app-web` runs `beat --phase guardia`
- **THEN** it exits 7, its phase does not change and the text names `release --handover`

#### Scenario: The root goes on guard
- **GIVEN** a root with no open mission, finding or backlog
- **WHEN** it runs `beat --phase guardia`
- **THEN** it is accepted, and the lock is kept

#### Scenario: The root with an open mission
- **GIVEN** a root with one mission open
- **WHEN** it runs `beat --phase guardia`
- **THEN** it is refused with exit 7 and the mission is named

### Requirement: H2 The root executes nothing
In the root's session a call that certainly does one of these SHALL be denied: writing a file outside the supervision
folder, merging, pushing to the main branch, merging a pull request, launching a workflow, releasing, deploying, or
installing. The denial SHALL give the command that opens a mission. An order typed there SHALL NOT lift it: it is the
source of a mission. Reading, messages, supervision commands, its registry, the queue and launches SHALL NOT be denied.

#### Scenario: Each certain case
- **GIVEN** `root_executes: deny`
- **WHEN** the root edits a source file, redirects a command into one, or runs `git merge x`, `git push origin HEAD:main`,
  `supervisor-lock integrate -- make merge`, `gh pr merge 7`, `gh api -X PUT …/pulls/7/merge`, `gh workflow run x.yml`,
  `gh release create v2`, `git push --tags` or the installer of the toolkit
- **THEN** each call is denied, and the text names `mission open`

#### Scenario: A push without a branch
- **WHEN** the root runs `git push` with the main branch checked out, and then with a work branch checked out
- **THEN** the first is denied and the second is not

#### Scenario: The root deploys a project that declares nothing
- **GIVEN** a project without `deploy_commands`
- **WHEN** the root runs `make deploy-staging`, `./bin/deploy` or `npm publish`
- **THEN** each is denied by the built-in list

#### Scenario: The root audits
- **WHEN** the root runs `git fetch`, `git log`, `supervisor-lock sessions`, `gh run list`, `actions-launch --check`, reads
  a file, or writes its registry, its session's temporary folder, its memory or a folder of `root_write_dirs`
- **THEN** nothing is denied

#### Scenario: The developer orders something in the root's session
- **GIVEN** the developer has just typed in it that a button must change
- **WHEN** the root edits the file of the button
- **THEN** the call is denied, and the same order is accepted as the source of a mission

### Requirement: H37 What is doubtful is counted, not denied
An inline program, a command that cannot be parsed, a commit, a push of another branch, a suite and a copy to another
machine SHALL pass in the root's session and SHALL be recorded with the time, the class, the first word and the sign that
was seen, never the whole command. `supervisor-lock root-gate --report` SHALL print, by class, how many were counted and
denied in a period. Which classes are denied later SHALL be decided with that report.

#### Scenario: An inline program
- **WHEN** the root runs `python3 - <<'E'` with a text that opens a file to write
- **THEN** it passes, and the report has one more of the class `inline`, with the sign «write»

#### Scenario: A command that cannot be read
- **WHEN** the root runs a command whose target is built by another command
- **THEN** it passes and is counted as `unparsed`; the reader of shell writes says «could not read» and not «writes nothing»

#### Scenario: A certain case next to a doubtful one
- **GIVEN** `root_executes: deny`
- **WHEN** the root runs an inline program followed by `git push origin main` in the same line
- **THEN** it is denied for the push

### Requirement: H38 The denial is switched on first in one project
`root_executes` SHALL be `count` or `deny`, with `count` as the value shipped: the certain cases pass and are recorded as
denials that would have been. A project SHALL be able to declare `deny` in its own override without any approval, because
it restricts. In both modes the round of the root SHALL say the mode and the count since the last one.

#### Scenario: Counting
- **GIVEN** a project without the key
- **WHEN** the root runs `git merge x`
- **THEN** it passes and the report has it as `would-deny merge`

#### Scenario: Switched on in one project
- **GIVEN** two projects, one with `root_executes: deny` in its override
- **WHEN** both roots run `git merge x`
- **THEN** only the one of that project is denied

#### Scenario: The control breaks
- **GIVEN** a root control that raises an exception on any input, in either mode
- **WHEN** the root runs a command
- **THEN** it passes, the error is logged, and the next round of the root says that the control is not working

### Requirement: H3 The role of every session can be read
`supervisor-lock role --session <id>` and the row of `supervisor-lock sessions` SHALL give, for every session of the
project, its role (`root`, `feature`, `support`, `answer`, `questions`, `closing`, `reports`, `usage`, `replaced` or `none`),
its owner, its mission, its finish and its deadline. A role that a lock states SHALL be read from the lock. The title the
app shows SHALL carry the project, the role and the mission, except one that the developer wrote.

#### Scenario: A supervisor
- **WHEN** the role of the owner of the `main` lock is asked
- **THEN** the answer is `root`, from the lock

#### Scenario: A session that never wrote a file
- **GIVEN** a session of the project without a role record
- **WHEN** the root lists the sessions
- **THEN** its role is `none` and it is a finding of H7

#### Scenario: What he sees in the app
- **GIVEN** a session with the mission «export of invoices» and a title that names neither
- **WHEN** `titles` runs
- **THEN** it prints one `RENAME` line with the project, «funcionalidad» and «export of invoices», and none for a session he titled

#### Scenario: A replaced supervisor
- **GIVEN** a lock whose `reclaimed_from` names a session that is not archived
- **WHEN** its role is asked
- **THEN** the answer is `replaced` and its owner is the new supervisor

### Requirement: H4 Work starts with a mission
`supervisor-lock mission open` SHALL record in one line a goal, its source with its reference, the kind (`feature`,
`support` or `answer`), the owner and the finish, and SHALL exit 2 when the goal, the source or the finish is missing. Only
the root SHALL open one, or a mission supervisor one that hangs from its own. The same change SHALL NOT have two open.

#### Scenario: The finish of a feature
- **WHEN** a feature mission is opened without a written finish
- **THEN** it gets its steps, its tasks, its integration, its deployment where authorized, and its proofs

#### Scenario: No finish
- **WHEN** the root opens a support mission without a finish, or with one that names no result to look at
- **THEN** it exits 2, names the field and records nothing

#### Scenario: A question he asked in a conversation
- **GIVEN** a session that he opened to get an answer
- **WHEN** a mission of kind `answer` is opened with his message as its source
- **THEN** no finish is asked for: it is a reply after that message, no work of its own on disk, and nothing running

#### Scenario: A session opened with a mission
- **WHEN** the root opens a session whose brief has the line of the role with an open mission
- **THEN** the role record of the new session names the mission, and the mission names the session as its carrier

#### Scenario: A session opened without one
- **WHEN** the root calls `start_session` for its project with a role line and no mission
- **THEN** the call is denied and the text gives the command that opens one

#### Scenario: The same work twice
- **GIVEN** an open mission for the change `x`
- **WHEN** another mission for `x` is opened
- **THEN** it is refused and the first one is named

### Requirement: H5 The root sees the whole project
For the root, `sessions`, `open`, `closable`, `backlog` and the watcher SHALL cover every scope of the project, whether or
not the scope has a live lock. A scope without a live lock SHALL be the root's own. A mission with its own sessions SHALL
be shown with them under it. Other projects SHALL never appear.

#### Scenario: A scope whose supervisor left
- **GIVEN** a declared scope `marketing` with no lock and an idle session in its folder
- **WHEN** the root lists, and asks what is closable
- **THEN** the session is in the list and is judged like one of `main`

#### Scenario: A supervisor of a scope that released its lock
- **GIVEN** its lock was released and its session is still open
- **WHEN** the root lists
- **THEN** it is shown with its role, and it can be closed by the root

#### Scenario: A project without scopes
- **GIVEN** a repository with no declared scope
- **WHEN** the root lists the sessions
- **THEN** the same sessions as before this change are listed

### Requirement: H6 Progress is measured on disk
Progress SHALL be a new commit of the branch of the mission, a ticked task, a step of the flow, a proof that stopped being
pending, or the result the mission named. A message, an uncommitted file, a renewed wait or a new subagent SHALL NOT be
progress. A wait SHALL stop the deadline only when it is a cloud run, a queued job, another mission or a third party,
recorded with its identifier and its end, and only until that end.

#### Scenario: It says that it is almost done
- **GIVEN** a mission without progress for longer than `progress_min`
- **WHEN** its session writes that it is almost done
- **THEN** the mission is still due

#### Scenario: A commit
- **WHEN** a commit reaches its branch
- **THEN** the deadline starts again and nothing is due

#### Scenario: A wait that ended
- **GIVEN** a mission waiting for a cloud run until 10:00
- **WHEN** it is 10:01, or the run ended earlier
- **THEN** the deadline runs again

### Requirement: H7 What nobody specified is a finding the root settles
A session, the lock of a scope, or commits on the main branch that belong to the project and to no mission SHALL be a
`NOMISSION` finding. When an order, a specification or the written goal of the project backs it, the root SHALL give it a
mission; otherwise it SHALL ask that session once and, without a written reason, stop it with everything kept and tell the
developer. Each round SHALL have one free line: what the root saw that fits no list, or «nothing».

#### Scenario: A session nobody gave a mission
- **GIVEN** an idle session of the project without a mission
- **WHEN** the watcher of the root looks
- **THEN** it ends with `NOMISSION session <id>`

#### Scenario: Commits that no mission explains
- **GIVEN** two commits on the main branch since the last round that no mission recorded as its integration
- **WHEN** the watcher looks
- **THEN** it gives one `NOMISSION commits <first>..<last>` with who wrote them, and not again once the root settled it

#### Scenario: Nothing backs it
- **GIVEN** a session asked for its reason a round ago, with no answer that names an order or a specification
- **WHEN** the root settles it
- **THEN** its uncommitted work is saved, it is stopped, its branch and worktree stay, and the next message to the developer names it

#### Scenario: Asked twice
- **WHEN** the root asks the same session for its reason again
- **THEN** the command refuses and names stopping it as the step that is due

#### Scenario: The developer opened it
- **GIVEN** a session in which the developer typed an order
- **WHEN** the root looks
- **THEN** that order is its source, and it is never stopped for lack of one

#### Scenario: What fits no list
- **WHEN** the root closes its round without the free line
- **THEN** `beat` says that it is missing, and the round is not counted as done

### Requirement: H8 The ladder of obligation
A mission without progress for `progress_min` SHALL be `due:order`: the root sends one concrete action with its proof and
its hour, `order_max_min` at most. When that hour passes without progress, or the carrier ended without `done`, it SHALL
be `due:replace`: the root saves the work and gives the mission to another carrier, or closes it with its reason.
`mission step` SHALL refuse a step out of order, before its time, or whose message is not in the transcript of the carrier.

#### Scenario: It obeys
- **GIVEN** an order with its hour
- **WHEN** a commit that the mission lacked arrives before that hour
- **THEN** nothing else is due, and the next deadline is `progress_min` from that commit

#### Scenario: It does not obey
- **GIVEN** the hour of the order passed without progress
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:replace`

#### Scenario: Many messages and none orders it to finish
- **GIVEN** a supervisor of a scope without progress, to which the root wrote six times about other things
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:order`

#### Scenario: The carrier is gone
- **GIVEN** a mission whose carrier is an archived session, or a subagent that ended without `done`
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:replace`, without an order before

#### Scenario: An order that was never sent
- **WHEN** the root records the order and no message of it is in the transcript of the carrier
- **THEN** the command refuses

#### Scenario: Replacing does not land on the root
- **WHEN** the root names itself as the carrier
- **THEN** the command refuses

### Requirement: H9 The carrier takes its mission to the end
The carrier of a feature SHALL do the steps of the flow, the integration, the deployment where it is written as authorized,
and the check of what it deployed, without handing them to the root. `integrate` SHALL accept the owner of the lock or the
carrier of an open mission from the worktree of that mission. It SHALL NOT take the `main` lock, enter guard, or open a
mission that does not hang from its own. It gets no permission that is not written elsewhere.

#### Scenario: Integration by a feature session
- **GIVEN** a feature session with its steps done
- **WHEN** it runs `integrate -- <the command of the project>` in the worktree of its mission
- **THEN** the command runs, although the session owns no lock

#### Scenario: Two at once
- **WHEN** two carriers of one repository integrate at the same time
- **THEN** the second waits for the first, as today

#### Scenario: Nothing written authorizes the deployment
- **WHEN** a mission ends its integration in a project whose deployment nobody authorized
- **THEN** its finish does not include the deployment, and the operation waits in the question queue

### Requirement: H11 A mission does not wait for the developer to come back
Outside a turn of the developer, when no session can be started, the root SHALL launch a subagent of its own as carrier.
Every launch of a subagent by the root SHALL have a line `Mission: <id>` or `Mission: none`, and the control SHALL refuse
one without it. With an id, the control itself SHALL record the carrier by the identifier of the call before the launch.
That subagent SHALL change files only in the worktree of its mission.

#### Scenario: The developer is away
- **GIVEN** an open mission with its brief, worktree and branch on disk, and a turn opened by a signal
- **WHEN** the root launches a subagent with the line of that mission
- **THEN** the mission has it as its carrier before its first call, and no proposal waits for a click

#### Scenario: A launch without the line
- **WHEN** the root launches a subagent whose text has no such line, or names a mission that is closed or has a live carrier
- **THEN** it is refused, and the text gives the line to add or the carrier that exists

#### Scenario: A panel or an auditor
- **GIVEN** a subagent launched with `Mission: none`
- **WHEN** it runs one of the certain cases of H2
- **THEN** it is judged like the root

#### Scenario: Outside its worktree
- **GIVEN** `root_executes: deny`
- **WHEN** the subagent of a mission changes a product file of another worktree
- **THEN** the call is denied

#### Scenario: A subagent of the carrier
- **WHEN** the carrier launches another subagent without the line, and that one changes a file of the worktree of the mission
- **THEN** both calls pass: it is found by the chain of its parents

### Requirement: H39 The control knows who calls, the command does not
A command cannot tell a subagent from the session that launched it. So the hook SHALL decide who may run `integrate`, a
deployment and `mission done` (the carrier of that mission), and `mission open`, `step`, `close`, `reopen` and `audit` (the
root, or the mission supervisor for those that hang from its own). It SHALL find the mission of a subagent from the
identifier of the call that launched it. No command SHALL claim to check it.

#### Scenario: A subagent that carries a mission
- **GIVEN** a subagent of the root recorded as the carrier of a mission
- **WHEN** it runs `integrate -- make merge` in the worktree of the mission, and the root runs the same
- **THEN** the first passes and the second is a certain case of H2

#### Scenario: A subagent closes its own mission
- **WHEN** that subagent runs `mission close`
- **THEN** it is denied, and the text says `mission done`

#### Scenario: Its metadata cannot be read
- **GIVEN** a subagent of the root whose metadata is missing
- **WHEN** it runs `integrate`
- **THEN** it is judged as the root, and the reason is logged

### Requirement: H13 A mission ends by proof and hands over
`mission done` SHALL exit 6 and list what is missing while a part of the finish is not proved on disk. When all that is left
is a third party, a hard limit or an operation the root keeps, `mission done --remaining <what> <who>` SHALL be accepted:
that rest SHALL pass to the root as its own wait, with the day on which it is looked at again. `release --handover` of a
scope SHALL pass its questions, parked work, holds, sessions and cloud runs to the root and print them.

#### Scenario: A proof still pending
- **GIVEN** a feature whose `VERIFY.md` has one requirement pending
- **WHEN** its carrier runs `mission done`
- **THEN** it exits 6 and names that requirement

#### Scenario: Only a third party is left
- **GIVEN** the supervisor of a scope with its work merged, whose publication waits for the review of a store
- **WHEN** it runs `mission done --remaining "publication" "the review of the store"`
- **THEN** it is accepted, the root has that wait with its day, and the session is archived in that round

#### Scenario: Something of its own is left
- **WHEN** it runs it naming as remaining a task of its own, or a hard limit that is not in the question queue
- **THEN** it exits 6 and nothing passes to the root

#### Scenario: The day comes
- **GIVEN** a wait of the root with its day
- **WHEN** that day comes and the store has not answered
- **THEN** the watcher gives `MISSION <id> rest` once, and the root writes the next day or opens a mission

#### Scenario: Questions of a scope
- **GIVEN** a supervisor of `marketing` with two open questions in the queue, one parked change and a session at work
- **WHEN** it releases with `--handover`
- **THEN** all of it is listed for `main`, and the session keeps working with its mission

### Requirement: H14 The root closes and archives what ended
A mission that is `done`, or whose finish is proved and its carrier is silent, SHALL be checked on disk and closed by the
root, and its session archived in that round. A session SHALL NOT be archived with unsaved work, live background work, an
unanswered question, a message of the developer without an outcome, something he has not been shown, or while he drives
it. Where archiving is not authorized in writing, it SHALL be queued once and stop being a finding.

#### Scenario: Done and proved
- **GIVEN** a mission done
- **WHEN** the watcher of the root looks
- **THEN** it gives `MISSION <id> done`, and after `mission close` its session is a candidate to archive

#### Scenario: A question already answered
- **GIVEN** a mission of kind `answer` whose reply is given, with no work of its own and nothing running
- **WHEN** `presence_min` passes without a message of his
- **THEN** it is a candidate to archive, without `mission done`

#### Scenario: The same session with something on disk
- **GIVEN** that mission, and uncommitted work in its session
- **WHEN** the candidates are listed
- **THEN** it is not one, and the reason is printed

#### Scenario: A question asked in it
- **GIVEN** a session with an item `asked` in it that has no answer, and that nobody replaced
- **WHEN** the candidates are listed
- **THEN** it is not one, and the reason names the item

#### Scenario: An armed watcher
- **GIVEN** the supervisor of a scope with its mission closed and its watcher running
- **WHEN** the candidates are listed
- **THEN** its line says to end that watcher first

#### Scenario: The root finds it is not done
- **WHEN** the root runs `mission reopen` with what fails
- **THEN** the mission is open again with that reason, and it is `due:order`

#### Scenario: A hold renewed for ever
- **GIVEN** a session held twice from archiving with the same reason and nothing new on disk
- **WHEN** it is renewed a third time
- **THEN** it is refused, and the session is a finding of the root

### Requirement: H15 A supervisor of a scope needs a mission
`acquire --subproject <id>` SHALL be refused when no open mission names that scope, and no text or control SHALL ask the
root for a supervisor because a scope has none. Without a declared scope nothing SHALL change in `acquire`.

#### Scenario: A scope without a supervisor
- **GIVEN** a declared scope with no lock and no mission
- **WHEN** the root starts a round
- **THEN** nothing asks it to open a supervisor there

#### Scenario: A mission names it
- **GIVEN** an open mission for the scope `app-web`
- **WHEN** its carrier acquires the lock of `app-web`
- **THEN** it gets it

### Requirement: H16 The root is told, and does not rest on it
The watcher of the root SHALL end with `MISSION <id> <state>` (`due:order`, `due:replace`, `done`, `rest`) or `NOMISSION
<what> <id>`, also on guard. The end of a turn of the root SHALL be held once for each set of lines printed to it that it did
nothing about, and again after `round_min`. When the same set was ignored for three rounds, the control itself SHALL tell
the developer in one line. A line SHALL count as told only when it was printed.

#### Scenario: Attended
- **GIVEN** a mission due to be ordered
- **WHEN** the root sent the order, recorded the step and ends its turn
- **THEN** the turn ends

#### Scenario: Ignored
- **GIVEN** the same mission
- **WHEN** the root ends its turn having done nothing about it
- **THEN** the turn is held and the text names the mission and the step; ending again at once with the same set passes

#### Scenario: Ignored for three rounds
- **GIVEN** the same set held in three rounds in a row
- **WHEN** the third one ends with nothing done
- **THEN** one notice names the project and how many things are unattended, and there is no second notice for that set

#### Scenario: A state that cannot be written
- **WHEN** the store of what was told cannot be written
- **THEN** the watcher does not end with the same line in a loop, and the error is logged

### Requirement: H17 Whoever ended can rest
The end of a turn of a session whose mission is `done` or closed SHALL NOT be held for a watcher, a report or a heartbeat.
Neither its start nor the revival task SHALL tell it to rearm or wake it. A supervisor of a scope whose mission is done and
that still has its lock SHALL be told once to release it with `--handover`.

#### Scenario: A finished mission supervisor
- **WHEN** it ends its turn with no watcher
- **THEN** the turn ends

#### Scenario: Its process dies
- **GIVEN** a mission done whose session lost its process
- **WHEN** the revival task runs
- **THEN** that session is not in its plan

#### Scenario: A live mission of a scope
- **GIVEN** a supervisor of a scope with its mission open and a job it waits for
- **WHEN** it ends its turn without a watcher
- **THEN** it is held as today

### Requirement: H18 Helpers and replaced supervisors end too
A supervisor, questions, closing or reports session that was replaced SHALL be a finding of the root until it is archived,
in any scope. A closing or reports session SHALL exist only while its role is on. The helpers of a scope SHALL end with
its supervisor. No text SHALL tell a new supervisor to leave the former one alone, and no title SHALL exempt from H14.

#### Scenario: A replaced supervisor
- **GIVEN** a lock reclaimed from another session an hour ago, and that session idle and open
- **WHEN** the watcher of the new supervisor looks
- **THEN** it gives `NOMISSION replaced <id>`

#### Scenario: He still writes in the old one
- **GIVEN** a replaced supervisor in which the developer typed an order after the relay
- **WHEN** the new one looks
- **THEN** the order is in the list of his messages without an outcome, the new one takes it, and the old one is archived
  once `presence_min` has passed and that message has its outcome

#### Scenario: A replaced questions session
- **GIVEN** a questions session registered this morning, and the former one still open with five items `asked` in it
- **WHEN** the findings and the candidates to archive are listed
- **THEN** the former one is in both, and the five items, which are open again (I16), do not hold it

#### Scenario: The helpers of a scope
- **WHEN** a supervisor of a scope releases with `--handover`
- **THEN** its questions and reports sessions are findings of the root

### Requirement: H19 A questions session exists only while there is something to ask
The questions session SHALL be archived like any other when no item of its queue is admitted and open, or asked, and no
reminder, signal or desktop notice SHALL ask for one then. When an admitted question is due, the root SHALL bring that same
session back and register it, before any batch of expensive resumes is delivered to it. When it cannot be brought back, the
question SHALL wait in the queue and the work SHALL go on.

#### Scenario: The queue is empty
- **GIVEN** a registered questions session and a queue with nothing open or asked
- **WHEN** the candidates to archive are listed
- **THEN** it is one of them

#### Scenario: Asked and not answered
- **GIVEN** the same session with one item `asked`
- **WHEN** the candidates are listed, or the account is switched
- **THEN** it is not a candidate, and the switch lists it as today

#### Scenario: A new question
- **GIVEN** an archived questions session
- **WHEN** a question becomes due
- **THEN** the root is told to bring that session back, not to open another

#### Scenario: A batch of expensive resumes
- **GIVEN** an archived questions session and a batch that waits for approval
- **WHEN** the revival task plans its delivery
- **THEN** the batch stays pending, the root is told to bring the session back, and the batch is delivered after that

#### Scenario: Archived and brought back without him
- **GIVEN** an idle questions session in bypass permissions, and a turn of the root that a signal opened
- **WHEN** the root archives it, and brings it back when a question is due
- **THEN** neither needs a turn of the developer, and no card asks him

#### Scenario: It cannot be brought back in this turn
- **WHEN** the app refuses it, or answers with a card, as it may in another permission mode
- **THEN** the question stays in the queue and on the page of I7, and the next turn of his in that project brings the session back

### Requirement: H20 What the root does not touch
The ladder, the findings and the closing SHALL leave out other projects, sessions asleep by the developer's order, paused
projects, and a session in which he typed within `presence_min`. What is left out by order SHALL be one line, without its
missions, and SHALL hold no turn. Waking a session that is expensive to resume SHALL keep its approval. A hard limit or an
approval of the developer SHALL NOT be taken by the root or by a mission.

#### Scenario: Asleep by order
- **GIVEN** a supervisor of a scope that the project declares asleep
- **WHEN** the root lists, watches and ends its turn
- **THEN** it gets one line that says it is left out, and no `MISSION` or `NOMISSION` about it or its sessions

#### Scenario: He is typing there
- **GIVEN** a mission due to be ordered in whose session he typed 5 minutes ago
- **WHEN** the watcher looks
- **THEN** nothing is due yet

#### Scenario: Expensive to wake
- **GIVEN** a mission due whose session waits for the approval of its resume
- **WHEN** the root looks
- **THEN** the mission is shown as waiting for the developer, and replacing its carrier from disk is still possible

### Requirement: H22 A running machine moves over without stopping
`mission audit` SHALL list, for the root, every session and lock of the project without a mission, and propose its goal,
source and finish from its role record, its change, its branch and its title, writing nothing. Reloading the skill SHALL
require it once of each root. Supervisors asleep, paused or expensive to wake SHALL be told nothing by this step.

#### Scenario: The day it is installed
- **GIVEN** a root, an awake supervisor of a scope, one asleep by order, a feature session and a replaced supervisor
- **WHEN** the root runs `mission audit`
- **THEN** it proposes a mission for the feature and the awake supervisor, names the replaced one as to be archived, and
  only says of the one asleep that it is left out

### Requirement: H23 The text says it first and stays short
After its first principle (I1), `SKILL.md` SHALL state the hierarchy and one table with, for each role, who it answers to,
its mission, when it ends and who archives it. Each role SHALL have one file to read. `skill-lint` SHALL fail when the core
passes 17 500 characters, the installed skill 205 000, what a role reads its limit, or when a file says as general that a
supervisor keeps its lock, stays on guard or is never archived.

#### Scenario: An old overlay
- **GIVEN** a machine whose overlay still replaces the references with their old text
- **WHEN** `skill-lint` runs on the installed skill
- **THEN** it fails and names the files that pass their size

#### Scenario: A deleted reference
- **WHEN** a text links to a reference that this change deleted
- **THEN** the lint fails

### Requirement: H24 It can be turned off and never breaks a session
`hierarchy: off` SHALL give back the controls of before; for one project, only in an override its owner approved. An error
of these controls SHALL let the call or the turn through and be logged, except for dialogs (I11). A session outside every
supervised project SHALL meet none of them.

#### Scenario: Off
- **GIVEN** `hierarchy: off`
- **WHEN** the owner of a scope goes on guard and the root integrates
- **THEN** both work as before this change

#### Scenario: A broken store
- **WHEN** the folder of the missions cannot be read
- **THEN** no call is denied for it, every turn ends, and the error is logged

#### Scenario: No supervisor
- **GIVEN** a project without a lock
- **WHEN** a session edits, commits and pushes there
- **THEN** nothing of this change runs

### Requirement: H25 Watching is cheap
The watcher of the root SHALL wake it only for something it has to decide, in every phase and not only on guard. The end of
a turn of a session whose mission is not due SHALL NOT wake it. Findings that are ready together SHALL come in one wake. A
finding SHALL NOT be announced again while its facts are the same, except when a step of the ladder becomes due.

#### Scenario: A session ended a turn
- **GIVEN** a mission inside its deadline
- **WHEN** its session ends a turn
- **THEN** the watcher keeps waiting, on guard or not

#### Scenario: Something only a third party can settle
- **GIVEN** a session that cannot be archived for a reason recorded with whoever has to settle it
- **WHEN** the watcher is armed twenty times in two days
- **THEN** the root is told once, and again only if the reason changes

#### Scenario: Three at once
- **WHEN** three missions become due while the watcher looks
- **THEN** it ends once, with three lines

### Requirement: H27 What he approved reaches its session
An approved resume SHALL be owed by the root until the session it names has a turn after the approval. Sending it SHALL NOT
count as delivered. One without that turn after `round_min` SHALL be the finding `NOMISSION approval <id>`, and the
root SHALL deliver it or give the mission to another carrier, and say which.

#### Scenario: Nobody delivered it
- **GIVEN** a resume he approved 40 minutes ago and a session with no turn since, sent or not
- **WHEN** the watcher of the root looks
- **THEN** it gives `NOMISSION approval <id>`

#### Scenario: The questions session was archived after his answer
- **WHEN** the session that showed him the question no longer exists
- **THEN** the approval is still owed by the root
