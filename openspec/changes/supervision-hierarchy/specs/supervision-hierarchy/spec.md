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
In the root's session a tool call SHALL be denied when it changes a product file, runs a git command that writes, runs
`integrate`, matches the project's `deploy_commands`, or launches a suite (`cloud-tests request`, `heavy-job run`). The
denial SHALL give the command that opens a mission. Reading, `git fetch`, messages, supervision commands, the registry,
the question queue and launching subagents SHALL NOT be denied. A project without `deploy_commands` SHALL be shown as not
enforced for deployments.

#### Scenario: The root integrates
- **WHEN** the root runs `git merge feature/x`, `git push` or `supervisor-lock integrate -- make merge`
- **THEN** the call is denied and the text names `mission open`

#### Scenario: The root edits
- **WHEN** the root edits a source file, or ticks a box of a `tasks.md` that git tracks
- **THEN** the call is denied

#### Scenario: The root deploys
- **GIVEN** a project whose `deploy_commands` has `make deploy*`
- **WHEN** the root runs `make deploy-staging`
- **THEN** the call is denied

#### Scenario: The root audits
- **WHEN** the root runs `git fetch`, `git log`, `supervisor-lock sessions`, reads a file or writes its registry
- **THEN** nothing is denied

#### Scenario: The developer orders something in the root's session
- **GIVEN** the developer has just typed in it that a button must change
- **WHEN** the root edits the file of the button
- **THEN** the call is denied, and the same order is accepted as the source of a mission

#### Scenario: The root's subagent without a mission
- **WHEN** a subagent of the root changes a product file that is not in the worktree of a mission it carries
- **THEN** the call is denied and tells it to report to the root

### Requirement: H3 The role of every session can be read
`supervisor-lock role --session <id>` and the row of `supervisor-lock sessions` SHALL give, for every session of the
project, its role (`root`, `feature`, `support`, `questions`, `closing`, `reports`, `usage`, `replaced` or `none`), where
that is known from, its owner, its mission, its finish and its deadline. No session SHALL be answered with «no role
needed». A role that a lock states SHALL be read from the lock and not stored again.

#### Scenario: A supervisor
- **WHEN** the role of the owner of the `main` lock is asked
- **THEN** the answer is `root`, from the lock

#### Scenario: A session that never wrote a file
- **GIVEN** a session of the project without a role record
- **WHEN** the root lists the sessions
- **THEN** its role is `none` and it is a finding of H7

#### Scenario: A replaced supervisor
- **GIVEN** a lock whose `reclaimed_from` names a session that is not archived
- **WHEN** its role is asked
- **THEN** the answer is `replaced` and its owner is the new supervisor

### Requirement: H4 Work starts with a mission
`supervisor-lock mission open` SHALL record a goal, its source (an order, a specification, the backlog or a finding, with
its reference), the kind, the owner, the finish, `progress_min` and a stored copy of the brief, and SHALL refuse with exit
2 and no record when the goal, the source or the finish is missing. The finish of a feature SHALL always include its steps
done, its tasks closed, its change integrated, its deployment where it is authorized, and its proofs; that of a support
mission, a named result that can be looked at. Only the root SHALL open a mission, or a mission supervisor one that hangs from its own.

#### Scenario: No finish
- **WHEN** the root opens a support mission without a finish
- **THEN** it exits 2, names the field and records nothing

#### Scenario: A brief with a mission
- **GIVEN** an open mission
- **WHEN** the root opens a session whose brief has the line of the role with that mission
- **THEN** the role record of the new session names the mission, and the mission names the session as its carrier

#### Scenario: A brief without a mission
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
The state of a mission SHALL come from what its branch, its change, its recorded turns and its named result show. A
message, an uncommitted file, a renewed wait or a new subagent SHALL NOT count as progress. A wait SHALL stop the deadline
only when it is a cloud run, a queued job, a turn, another mission or a third party, recorded with its identifier and its
end, and only until that end.

#### Scenario: It says that it is almost done
- **GIVEN** a mission without a commit, a ticked task or a new proof for longer than `progress_min`
- **WHEN** its session writes that it is almost done
- **THEN** the mission is still due

#### Scenario: A commit
- **WHEN** a commit reaches its branch
- **THEN** the deadline starts again and the ladder goes back to the start

#### Scenario: A wait that ended
- **GIVEN** a mission waiting for a cloud run until 10:00
- **WHEN** it is 10:01, or the run ended earlier
- **THEN** the deadline runs again

### Requirement: H7 What nobody specified is a finding the root settles
A session, a lock of a scope, or a linked worktree or branch with recent commits that belongs to the project and to no
mission SHALL be a `NOMISSION` finding with what it is and who launched it if that is known. When an order, a
specification or the written goal of the project backs it, the root SHALL give it a mission. Otherwise it SHALL ask that
session once for its reason and, without one that is written somewhere, stop it with everything kept and tell the
developer. Delivery 1 covers sessions and locks; worktrees and branches, delivery 2.

#### Scenario: A session nobody gave a mission
- **GIVEN** an idle session of the project without a mission
- **WHEN** the watcher of the root looks
- **THEN** it ends with `NOMISSION` and the identifier of the session

#### Scenario: An order backs it
- **WHEN** the root opens a mission for it with its source
- **THEN** the finding is gone, and the session keeps its conversation and its work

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

#### Scenario: Another project
- **GIVEN** a session of another repository without a mission
- **WHEN** the root looks
- **THEN** there is no finding

### Requirement: H8 The ladder of obligation
For a mission without progress the root SHALL go through ask, order and reassign, in that order and with the times of
`progress_min`, `round_min` and the hour of the order. `mission step` SHALL refuse a step out of order, one before its
time, and an ask or an order whose message is not in the transcript of the carrier. Reassigning SHALL save the work of the
former carrier, record the new one and leave the former to be closed. After `max_carriers` carriers without a finish it
SHALL be refused, and the mission SHALL be redefined, split or parked with a decision recorded.

#### Scenario: It does not answer
- **GIVEN** a mission asked for its result, with no progress after `round_min`
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:order`

#### Scenario: It obeys
- **GIVEN** an order with its hour
- **WHEN** a commit that the mission lacked arrives before that hour
- **THEN** the ladder is back at the start and nothing else is due

#### Scenario: It does not obey
- **GIVEN** the hour of the order passed without progress
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:reassign`

#### Scenario: A step is skipped
- **WHEN** the root records an order for a mission it never asked, whose carrier is alive
- **THEN** the command refuses and names the step that is due

#### Scenario: A message that was never sent
- **WHEN** the root records the ask and no message of it is in the transcript of the carrier
- **THEN** the command refuses

#### Scenario: The third carrier fails
- **GIVEN** `max_carriers` is 3 and the third carrier passed the hour of its order
- **WHEN** the root tries to reassign
- **THEN** the command refuses and asks for the mission to be redefined, split or parked

#### Scenario: Reassigning does not land on the root
- **WHEN** the root names itself as the carrier
- **THEN** the command refuses

### Requirement: H9 The mission supervisor carries its feature to the end
The carrier of a feature SHALL do the steps of the flow, the integration, the deployment where it is authorized and the
check of what it deployed, without handing any of them to the root. It SHALL NOT take a lock, enter guard or open a
mission that does not hang from its own.

#### Scenario: Integration in its turn
- **GIVEN** a carrier with its steps done and a turn to integrate
- **WHEN** it runs `integrate -- <the command of the project>`
- **THEN** the command runs, although the carrier owns no lock

#### Scenario: Without a turn
- **WHEN** it runs `integrate` with no turn granted
- **THEN** it exits 5 without running the command, and the text says how to ask for one

### Requirement: H10 The root grants turns, one at a time
`supervisor-lock turn ask` SHALL be accepted only from the carrier of an open mission whose steps and tasks allow it, with a
clean tree, and not for a deployment of an excluded project or under `--no-deploy`. `turn grant` SHALL be the root's, for
one mission, one operation and a limited time, and SHALL be refused while another turn of the project is in use. A turn
SHALL end with its command or its time. It SHALL give no permission that is not written elsewhere, and SHALL say so.

#### Scenario: Two missions ask
- **GIVEN** a turn in use by one mission
- **WHEN** the root grants one to another
- **THEN** it is refused and the holder is named

#### Scenario: Steps missing
- **WHEN** a carrier whose change has no ready verdict asks for a turn
- **THEN** it is refused with the missing step, and the root is not woken

#### Scenario: The holder dies
- **GIVEN** a turn whose holder has no process and no command running
- **WHEN** its time ends
- **THEN** the turn is free, and the mission is `orphan`

#### Scenario: No authorization
- **GIVEN** a project where nothing written authorizes a deployment
- **WHEN** a mission ends its integration
- **THEN** its finish does not include the deployment, and the operation waits in the question queue

### Requirement: H11 A mission does not wait for the developer to come back
When a session cannot be started because the turn is not the developer's, the root SHALL give the mission to a subagent of
its own with the same brief. Before it is launched the mission, its brief, its worktree and its branch SHALL be on disk;
`mission carry` SHALL record the subagent, the session and the process that host it. That subagent SHALL change files only
in the worktree of its mission and under its steps.

#### Scenario: The developer is away
- **GIVEN** a mission with no carrier and a turn opened by a signal
- **WHEN** the root launches a subagent and records it
- **THEN** the mission shows a subagent as its carrier, and no proposal waits for a click

#### Scenario: Launched first, recorded never
- **GIVEN** a subagent of the root with no mission recorded
- **WHEN** it changes a product file
- **THEN** the call is denied, as in H2

#### Scenario: Outside its worktree
- **WHEN** the subagent of a mission changes a product file of another worktree
- **THEN** the call is denied

### Requirement: H12 The death of a carrier loses nothing and is not missed
A mission whose carrier has no process, or ended without `done`, SHALL be `orphan`. A new root process SHALL be told its
orphans before anything else. `mission resume` SHALL print the stored brief and, read from disk, the last commit, the open
tasks, the uncommitted files and the jobs still running. A second carrier SHALL be refused while the first is alive.

#### Scenario: The root's process dies
- **GIVEN** a mission carried by a subagent with two commits and one uncommitted file
- **WHEN** the root starts again with another process
- **THEN** its first context names the orphan, and `mission resume` names both commits and the file

#### Scenario: The next carrier
- **WHEN** another subagent is recorded for that orphan
- **THEN** it keeps the mission, the worktree, the branch and the deadline, and the first is in `past_carriers`

#### Scenario: The first one is only slow
- **GIVEN** a subagent whose transcript was written a minute ago
- **WHEN** a second carrier is recorded
- **THEN** it is refused

### Requirement: H13 A mission ends by proof and hands over
`mission done` SHALL be refused while any part of its finish is not proved on disk, and SHALL list what is missing. When it
is accepted, and when a supervisor of a scope runs `release --handover`, its open questions, parked work, holds, sessions
and cloud runs SHALL pass to the root, and what was passed SHALL be printed. A released scope SHALL need nothing else for
the root to have it.

#### Scenario: A proof still pending
- **GIVEN** a feature whose `VERIFY.md` has one requirement pending
- **WHEN** its carrier runs `mission done`
- **THEN** it exits 6 and names that requirement

#### Scenario: Questions of a scope
- **GIVEN** a supervisor of `marketing` with two open questions in the queue and one parked change
- **WHEN** it releases with `--handover`
- **THEN** both questions and the parked change are listed for `main`, and nothing stays filed under a supervisor that left

#### Scenario: Work still open
- **GIVEN** that supervisor has a session at work
- **WHEN** it releases with `--handover`
- **THEN** the session keeps working, now owned by the root, with its mission

### Requirement: H14 The root closes and archives what ended
A mission that is `done` SHALL wait for the root to check its finish on disk and to close it, and its session SHALL then be
archived in that round. A session SHALL NOT be archived while it has unsaved work, an unanswered question of its own, a
message of the developer without an outcome, something he has not been shown, or while he drives it. Where archiving is
not authorized in writing, it SHALL be queued once and SHALL stop being a finding.

#### Scenario: Done and proved
- **GIVEN** a mission done
- **WHEN** the watcher of the root looks
- **THEN** it gives `MISSION <id> done`, and after `mission close` its session is a candidate to archive

#### Scenario: The root finds it is not
- **WHEN** the root runs `mission reopen` with what fails
- **THEN** the mission is open again with that reason, and its ladder starts

#### Scenario: A message nobody answered
- **GIVEN** a closed mission in whose session the developer wrote and nobody replied
- **WHEN** the candidates are listed
- **THEN** it is not one, and the reason is printed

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
The watcher of the root SHALL end with `MISSION <id> <state>` (`due:ask`, `due:order`, `due:reassign`, `orphan`, `done`,
`turn:<operation>`) or `NOMISSION <what> <id>`, also on guard. The end of a turn of the root SHALL be held while one of
those was printed to it and nothing was done about it, once for each set of them and again after a round. A line SHALL
count as told only when it was printed.

#### Scenario: Attended
- **GIVEN** a mission due to be asked
- **WHEN** the root sent the message, recorded the step and ends its turn
- **THEN** the turn ends

#### Scenario: Ignored
- **GIVEN** the same mission
- **WHEN** the root ends its turn having done nothing about it
- **THEN** the turn is held and the text names the mission and the step

#### Scenario: The same set again
- **WHEN** the turn ends again at once with the same set
- **THEN** it is not held until `round_min` has passed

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
A closing or reports session SHALL exist only while its role is on. A supervisor that was replaced SHALL be a finding of
the new one until it is archived, in any scope. No other session SHALL be exempt from H14 for its title.

#### Scenario: A replaced supervisor
- **GIVEN** a lock reclaimed from another session an hour ago, and that session idle and open
- **WHEN** the watcher of the new supervisor looks
- **THEN** it gives `NOMISSION replaced <id>`

### Requirement: H19 A questions session exists only while there is something to ask
The questions session SHALL be archived like any other when no admitted item of its queue is open or asked, and no
reminder, signal or desktop notice SHALL ask for one then. When an admitted question is due, the root SHALL bring that same
session back and register it, before the plan of the expensive resumes delivers anything to it. When it cannot be brought
back, the question SHALL wait in the queue and the work SHALL go on.

#### Scenario: The queue is empty
- **GIVEN** a registered questions session and a queue with nothing open or asked
- **WHEN** the candidates to archive are listed
- **THEN** it is one of them

#### Scenario: A new question
- **GIVEN** an archived questions session
- **WHEN** a question becomes due
- **THEN** the root is told to bring that session back, not to open another

#### Scenario: A batch of expensive resumes
- **GIVEN** an archived questions session and a batch that waits for approval
- **WHEN** the revival task plans its delivery
- **THEN** the batch stays pending, the root is told to bring the session back, and the batch is delivered after that

#### Scenario: Nothing to ask
- **WHEN** a supervision runs for hours without a questions session and with an empty queue
- **THEN** nothing says that it is missing

### Requirement: H20 What the root does not touch
The ladder, the findings and the closing SHALL leave out other projects, sessions asleep by the developer's order, paused
projects, and a session in which he typed within `presence_min`. What is left out by order SHALL be one line, without its
missions, and SHALL hold no turn. Waking a session that is expensive to resume SHALL keep its approval. A hard limit or an
approval of the developer SHALL NOT be taken by the root, a mission or a turn.

#### Scenario: Asleep by order
- **GIVEN** a supervisor of a scope that the project declares asleep
- **WHEN** the root lists, watches and ends its turn
- **THEN** it gets one line that says it is left out, and no `MISSION` or `NOMISSION` about it or its sessions

#### Scenario: He is typing there
- **GIVEN** a mission due to be asked in whose session he typed 5 minutes ago
- **WHEN** the watcher looks
- **THEN** nothing is due yet

#### Scenario: Expensive to wake
- **GIVEN** a mission due whose session waits for the approval of its resume
- **WHEN** the root looks
- **THEN** the mission is shown as waiting for the developer, and reassigning it from disk is still possible

### Requirement: H21 Cost is evidence of inefficiency
Where the usage module is installed, the row of a mission SHALL show what it spent since its last progress and how many
carriers it had. Passing `mission_cost_tokens` without progress SHALL bring `due:ask` forward, naming the cost, and SHALL
never close or reassign by itself. Delivery 2.

#### Scenario: Busy and expensive
- **GIVEN** a mission that spent more than `mission_cost_tokens` since its last progress, 20 minutes ago
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:ask` and the cost

#### Scenario: The module is not installed
- **WHEN** there is no usage module
- **THEN** the column is absent and nothing else changes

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
After its first principle (I1), `SKILL.md` SHALL state the hierarchy and one table with, for each role, who it answers to, its mission, when it ends
and who archives it. `skill-lint` SHALL fail when the installed skill passes the size of its delivery, when a file passes
its own, when a role has to read more than its limit, or when a file states as general that a supervisor keeps its lock,
stays on guard or is never archived. The core SHALL keep its limit of 17 500 characters.

#### Scenario: An old overlay
- **GIVEN** a machine whose overlay still replaces the references with their old text
- **WHEN** `skill-lint` runs on the installed skill
- **THEN** it fails and names the files that pass their size

#### Scenario: A deleted reference
- **WHEN** a text links to a reference that this change deleted
- **THEN** the lint fails

### Requirement: H24 It can be turned off and never breaks a session
`hierarchy: off` SHALL give back the controls of before; for one project, only in an override its owner approved. An error
of these controls SHALL let the call or the turn through and be logged. A session outside every supervised project SHALL
meet none of them.

#### Scenario: Off
- **GIVEN** `hierarchy: off`
- **WHEN** the owner of a scope goes on guard and the root integrates
- **THEN** both work as before this change

#### Scenario: A broken store
- **WHEN** the folder of the missions cannot be read
- **THEN** no call is denied for it, the turn ends and the error is logged

#### Scenario: No supervisor
- **GIVEN** a project without a lock
- **WHEN** a session edits, commits and pushes there
- **THEN** nothing of this change runs
