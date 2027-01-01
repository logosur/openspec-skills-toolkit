# supervised-session-roles Specification

## Purpose

Gives every work session of a supervised project one of two roles. A feature session takes one change through the OpenSpec
steps before it touches the product; a support session fixes and maintains without opening new features. The control reads
the role and the steps from disk, tells the supervisor what is missing, and lets the work go on when it fails itself.

## Requirements

### Requirement: SR1 A work session has one of two roles
A work session of a supervised project SHALL have the role `support` or `feature`, or none yet. `support` SHALL work as
a work session does today. `feature` SHALL owe the steps prepara-tarea, repasa-spec and run-spec for its change; under a
supervisor it SHALL NOT take the supervision lock nor deploy. The role SHALL never be deduced from the text of a
message.

#### Scenario: A feature session tries to become the supervisor
- **GIVEN** a session whose role is feature and a developer who has not typed in it within `presence_min`
- **WHEN** it runs `supervisor-lock acquire` or `reclaim`
- **THEN** the call is denied

#### Scenario: Support works as today
- **GIVEN** a session opened by the supervisor whose brief declares support
- **WHEN** it edits a product file, runs commands and ends its turn
- **THEN** nothing is denied or announced by this control

#### Scenario: Words decide nothing
- **GIVEN** a session without a role
- **WHEN** a message that describes a whole feature without a marker arrives
- **THEN** no role is recorded

### Requirement: SR2 No role, no change to the product
A session without a role SHALL be denied any recognised change to a product file. The denial SHALL describe both roles,
say that in doubt it is feature, and give the exact command. Reading, asking, loading skills, running a command that
changes no product file, and the `role` and `steps` commands SHALL NOT be denied.

#### Scenario: A feature told in words to a child session
- **GIVEN** a session opened by the supervisor with no marker in its brief
- **WHEN** it calls Write on a source file
- **THEN** the call is denied and the text gives the command that declares the role

#### Scenario: A session the developer opened, supervisor live
- **GIVEN** a session opened by hand in a project with a live supervisor
- **WHEN** it calls Edit on a source file
- **THEN** the call is denied until a role is recorded

#### Scenario: A session the developer opened, supervisor not live
- **GIVEN** the lock file of the project exists and its last heartbeat is 30 hours old
- **WHEN** a session opened by hand calls Edit on a source file
- **THEN** the call is denied until a role is recorded

#### Scenario: Opened before the installation
- **GIVEN** a session that was working before this control was installed and has its skills loaded
- **WHEN** it edits a source file
- **THEN** the call is denied until a role is recorded, and until then it is told nothing

#### Scenario: Questions are free
- **WHEN** a session without a role reads files, runs `git log` and a test, answers and ends its turn
- **THEN** nothing is denied and the turn is not held

### Requirement: SR3 What a product file is
A product file SHALL be a file inside a checkout of a supervised project, outside `openspec/changes/` and `.git/`, not
ignored by git and not matched by `session_role_free_paths`. The project, the branch and the changes that count SHALL be those of
the checkout that holds the file, not those of the folder where the session was opened.

#### Scenario: A nested OpenSpec tree
- **GIVEN** a checkout with `app/openspec/changes/` and none at its root
- **WHEN** a session without a role writes `app/openspec/changes/x/proposal.md`
- **THEN** the call passes, and the changes that count for `app/src/` are those of that tree

#### Scenario: A project without git
- **GIVEN** a supervised folder that is not a git checkout
- **WHEN** a session without a role writes a file of it outside `openspec/changes/`
- **THEN** the call is denied

#### Scenario: A file of a worktree
- **GIVEN** a session opened in the main checkout
- **WHEN** it writes a source file of a linked worktree of the project
- **THEN** the branch and the changes that count are those of the worktree

#### Scenario: Scratch files are free
- **WHEN** a session without a role writes outside every checkout, or to a file git ignores
- **THEN** the call passes

### Requirement: SR4 Changes made through the shell count
The control SHALL recognise the files that a command of Bash, Monitor or a terminal tool changes by redirection, with
the usual file commands or with the git commands that write the tree (the list is in `design.md`, D6), following `cd`,
`git -C`, nested shells and substitutions. A target that cannot be resolved SHALL pass, except in a commit (SR5); the check
at the end of the turn covers it.

#### Scenario: Redirection after a cd
- **WHEN** a session without a role runs `cd <worktree>/src && printf x > a.py`
- **THEN** the call is denied and names that file

#### Scenario: Mentioned, not written
- **WHEN** it runs `grep -n "a > b" src/a.py 2>/dev/null` or a heredoc sent to a file outside every checkout
- **THEN** the call passes

#### Scenario: Usual file commands
- **WHEN** it runs `sed -i`, `tee`, `cp`, `mv`, `rm` or `git apply` on a product file
- **THEN** the call is denied and names that file

### Requirement: SR5 A commit is judged by what it would commit
`git commit` SHALL be denied when the session could not change the product files it would commit, with those that `git add`
or `git stage` adds earlier in the same command. Files that cannot be fully resolved from the command SHALL count as every
changed file it could take, and the denial SHALL ask for the paths. The commit that ends a merge SHALL be judged only by
the files that differ from both parents, and an amend by what it adds. Commands that only bring in committed work SHALL pass.

#### Scenario: Ending a merge with conflicts
- **GIVEN** a feature session without its steps, in the middle of a merge of the integration branch
- **WHEN** it commits the merge and its only own resolution is under `openspec/changes/`
- **THEN** the call passes

#### Scenario: A commit of files written by a program
- **GIVEN** product files staged by a script the control did not recognise
- **WHEN** a session without a role runs `git commit`
- **THEN** the call is denied and names the staged product files

#### Scenario: Added and committed in one command
- **GIVEN** a feature session without its steps and a product file written by a program, not staged
- **WHEN** it runs `git add -A && git commit -m <text>`
- **THEN** the call is denied and names the file

#### Scenario: Files the command does not name
- **GIVEN** a feature session without its steps and a changed product file
- **WHEN** it runs `git add $(git ls-files -m) && git commit -m <text>`, the same through `xargs git add`, or `git add src/* &&
  git commit -m <text>` where that file is the 80th of `src/`
- **THEN** the call is denied; with the path of a file under `openspec/changes/` instead, it passes

#### Scenario: Files the command does not name, without a supervisor
- **WHEN** the same command runs in a folder of a project without a supervisor
- **THEN** it passes and the control starts no program

#### Scenario: Updating a branch
- **WHEN** a session without a role runs `git fetch`, `git merge origin/main` or `git switch`
- **THEN** the call passes

### Requirement: SR6 The disk overrules a declaration
The role SHALL become `feature`, whatever was declared, when the session changes product files in a checkout whose
branch matches `feature_branch_globs`, or where there is a new change. The record SHALL keep the signal that forced it.

#### Scenario: Declared support, creates a change
- **GIVEN** a session that declared support
- **WHEN** it creates `openspec/changes/<new>/proposal.md` and then edits a source file
- **THEN** its role is feature, forced by the new change, and the edit is denied with the missing steps

#### Scenario: Declared support on a feature branch
- **GIVEN** a session that declared itself support
- **WHEN** it edits a source file on `feature/x`
- **THEN** its role is feature and the edit is judged by the steps

### Requirement: SR7 What a new change is
In a linked worktree a change SHALL be new when no merge base with an integration branch (the remote's default, `main`,
`master` or `develop`) has its folder. In the main checkout, which sessions share, only a change that the session itself
created SHALL be new.

#### Scenario: The development branch is ahead
- **GIVEN** a worktree cut from `develop`, which has a change that `main` does not have yet
- **WHEN** a support session edits a source file there
- **THEN** that change is not new and the role stays support

#### Scenario: Another session's change in the main checkout
- **GIVEN** a new change folder in the main checkout that this session did not create
- **WHEN** a support session edits a source file there
- **THEN** its role stays support

#### Scenario: Ticking a task of an existing change
- **WHEN** a support session edits `tasks.md` of a change that the integration branch already has
- **THEN** its role stays support

### Requirement: SR8 What a session can declare
`supervisor-lock role feature [--slug]` SHALL be open to the session itself, and `role support --why` only while its
role is not feature and no unreleased signal stands. A session that declares again the support a feature session gave it
SHALL stay judged by that session's steps. Without a role the command SHALL show the record. A subagent SHALL
NOT declare one. A slug SHALL name a new change or one with an open task, `[prod-verify]` tasks aside.

#### Scenario: The session cannot release itself
- **GIVEN** a session whose role is feature
- **WHEN** it runs `supervisor-lock role support --why <text>`
- **THEN** the command refuses and names who can

#### Scenario: A finished change is no cover
- **WHEN** a session declares feature with the slug of a change whose tasks are all ticked
- **THEN** the command refuses

### Requirement: SR9 Who releases a wrong feature
Only the owner of the project's lock (`--session`, `--why`) SHALL turn a feature into support, or a quote (`--order`) that
names support and that the app marks as typed by the developer in the calling session within `presence_min` minutes. The
record SHALL keep who, when, why and the signals released; one that appears later SHALL force again. A support they give
SHALL release the branch signal in advance, never the new-change signal.

#### Scenario: The supervisor releases a wrong one
- **GIVEN** a session forced to feature by its branch
- **WHEN** the supervisor runs `supervisor-lock role support --session <id> --why <text>`
- **THEN** the session can edit source files, and the record keeps the supervisor, the reason and the branch

#### Scenario: Released, then a new change
- **GIVEN** a session released to support
- **WHEN** it creates another new change
- **THEN** its role is feature again

#### Scenario: Order without the developer
- **WHEN** a session runs `role support --order <text>` and the developer has not typed in it within `presence_min`
- **THEN** the command refuses

#### Scenario: Words he did not write
- **GIVEN** a feature session in which the developer has just typed about something else
- **WHEN** it runs `role support --order <text>` with words that are in none of his recent messages
- **THEN** the command refuses and its role stays feature; the same with fewer than three words in a row of a longer message

#### Scenario: Words that do not give support
- **GIVEN** a feature session in which the developer typed «Haz la feature» and then interrupted a turn
- **WHEN** it runs `role support --order` with those words, or with the text the app wrote for the interruption
- **THEN** the command refuses, says which words name support (apoyo, soporte, support), and its role stays feature

#### Scenario: Support given on a feature branch
- **GIVEN** a brief of the supervisor that declares support with its reason
- **WHEN** the session edits a source file on `feature/x`
- **THEN** its role stays support and the call passes

### Requirement: SR10 The steps are read from disk
The control SHALL read the steps of the change in the checkout of the file, and in its archive when it was archived.
Prepara-tarea, repasa-spec and run-spec SHALL each be done only when their artefacts exist with content (`design.md`,
D8). The verdict of `READY-TO-APPLY.md` SHALL be the first one after its title, and only ready or applied SHALL count.

#### Scenario: Empty verification
- **GIVEN** a `VERIFY.md` with headings and no text under them
- **WHEN** the steps are read
- **THEN** prepara-tarea is missing

#### Scenario: Never reviewed
- **GIVEN** a new change with a ready `READY-TO-APPLY.md` and no `GAPS.md`
- **WHEN** the steps are read
- **THEN** repasa-spec is missing

#### Scenario: An untouched run template
- **GIVEN** a `RUN-LOOP.md` whose verdict row still lists every possible value
- **WHEN** the steps are read
- **THEN** run-spec is missing

#### Scenario: Title without verdict
- **GIVEN** a `READY-TO-APPLY.md` whose title is ready and whose verdict is «NEEDS HYDRATION»
- **WHEN** the steps are read
- **THEN** repasa-spec is missing

#### Scenario: After the archive
- **GIVEN** the change of the record was archived during the session
- **WHEN** the steps are read
- **THEN** they are read from the archived folder

### Requirement: SR11 A feature session does not touch the product before its steps
While `VERIFY.md` or the ready verdict of its change is missing, or the `GAPS.md` of a new change, a feature session
SHALL be denied recognised changes to product files. The denial SHALL name the change, the missing step and the next
command. Files under `openspec/changes/` SHALL stay free.

#### Scenario: A change written by hand
- **GIVEN** a feature session whose change has only proposal, design, specs and tasks
- **WHEN** it writes a source file
- **THEN** the call is denied and the text names prepara-tarea and repasa-spec

#### Scenario: Prepared and reviewed
- **GIVEN** its change has `VERIFY.md` and a ready `READY-TO-APPLY.md`
- **WHEN** it writes a source file
- **THEN** the call passes

#### Scenario: Preparing the change
- **WHEN** a feature session with no step done writes under `openspec/changes/<slug>/` and commits only those files
- **THEN** nothing is denied

### Requirement: SR12 Which change counts
The change SHALL be the recorded one or, without a slug, the only new change of the checkout. With several, the session
SHALL be asked to name it, and again when another one appears; with none, to name one or prepare it. Where no OpenSpec
tree holds the file the steps SHALL NOT be demanded, and that SHALL be shown.

#### Scenario: A second change appears
- **GIVEN** a feature session whose recorded change has its steps
- **WHEN** it creates another change and then edits a source file
- **THEN** the call is denied until it names the change it is working on

#### Scenario: The specification was integrated first
- **GIVEN** a worktree whose integration branch already has the prepared change with open tasks
- **WHEN** a session declares feature with that slug and edits a source file
- **THEN** the call passes

#### Scenario: Several new changes
- **GIVEN** a feature session without a slug and two new changes in its worktree
- **WHEN** it writes a source file
- **THEN** the call is denied and the text lists both and the command that names one

#### Scenario: Project without OpenSpec
- **GIVEN** a supervised project whose checkout has no `openspec/`
- **WHEN** a feature session writes a source file
- **THEN** the call passes and the listing says that there are no steps to check

### Requirement: SR13 A subagent works under the role of its session
A change to a product file by a subagent SHALL be judged with the role and steps of the session that launched it. The
denial SHALL tell the subagent to end and report it. A subagent SHALL NOT be asked for a role nor for skills, and
launching one SHALL NOT be held. A new order that waits for the declaration of the session SHALL NOT stop a subagent that
was at work when it came, and SHALL hold one launched, or sent to work again, after it.

#### Scenario: Delegated around the control
- **GIVEN** a feature session without its steps
- **WHEN** its subagent writes a source file
- **THEN** the call is denied and tells the subagent to report to its session

#### Scenario: An order arrives while a subagent works
- **GIVEN** a support session with a subagent at work
- **WHEN** a new order reaches the session and the subagent writes a source file
- **THEN** the call passes, and a change by the session itself is still denied until it declares its role again

#### Scenario: A subagent launched after the order
- **GIVEN** a support session with an order that waits for its declaration
- **WHEN** it launches a subagent and that one writes a source file
- **THEN** the call is denied, and passes once the session declares support again

#### Scenario: Subagent of the supervisor
- **WHEN** a subagent of the supervisor writes a source file
- **THEN** the call passes

### Requirement: SR14 The end of the turn finds what the calls did not show
At the end of a turn, in each linked worktree the session used, the control SHALL compare product files and commits with
those at the start of the turn. If some changed while the role or a blocking step was missing, the turn SHALL be held
once for that set of files, in the same block as other reasons.

#### Scenario: Written by a program
- **GIVEN** a session without a role in a linked worktree
- **WHEN** a script writes a source file and the turn ends
- **THEN** the turn is held and the text names the file and how to declare the role

#### Scenario: The same files again
- **WHEN** the turn ends again with the same set of files
- **THEN** the turn is not held

#### Scenario: The branch was updated
- **WHEN** a session without a role merges the integration branch in its worktree and ends the turn
- **THEN** the turn is not held, because those commits and files are the integration branch's

#### Scenario: Files that were already there
- **GIVEN** a worktree with product changes made before the turn
- **WHEN** a session without a role only reads in it and ends the turn
- **THEN** the turn is not held

### Requirement: SR15 The end of the turn says what is missing
For a feature session with missing steps, the end of each turn SHALL show one line with the change, the steps done and
the steps missing, without opening another turn, also when the turn had been held.

#### Scenario: A claim beside the facts
- **GIVEN** a feature session without repasa-spec
- **WHEN** its turn ends
- **THEN** the line shown says that repasa-spec and run-spec are missing

### Requirement: SR16 One command says the steps
`supervisor-lock steps [--session ID] [--json]` SHALL print the role, who gave it and why, the change, and each step
done or missing with its evidence and whether it was started in that session. It SHALL exit 0 for a support session,
for a feature session with every step or with none to check (SR12), and for a session outside this control (SR24), and 1
otherwise.

#### Scenario: Artefacts written by hand
- **GIVEN** a change with every artefact and a session that never started repasa-spec
- **WHEN** `supervisor-lock steps` runs
- **THEN** it says that the step has its artefacts and was not started in that session

#### Scenario: Before integrating
- **WHEN** `supervisor-lock steps --session <id>` runs on a feature session without run-spec
- **THEN** it lists the step as missing and exits 1

### Requirement: SR17 The supervisor sees role and steps in every round
The row of `supervisor-lock sessions` SHALL carry the role and the missing steps, before the mark of missing skills, for
every session with a record or with a denied change. The JSON output SHALL NOT change. `supervisor-lock closable` SHALL
say it of a candidate with missing steps.

#### Scenario: The supervisor's round
- **GIVEN** a feature session without repasa-spec and a support session
- **WHEN** the supervisor runs `supervisor-lock sessions`
- **THEN** the first row shows the feature role, its change and the missing steps, and the second shows support

### Requirement: SR18 A brief declares the role
A call that opens a session, or hands work to a new one, for a supervised project SHALL be denied when its text has no
line `<session_role_marker> apoyo: <reason>` or `<session_role_marker> feature <slug|nueva>: <goal>`. The helper
sessions and the calls without a text SHALL pass, and so SHALL a call that opens a supervisor.

#### Scenario: Opening the supervisor of a subproject
- **WHEN** start_session is called with a text that starts with `/supervisa-sesiones`
- **THEN** it is not denied for lack of a marker

#### Scenario: Brief without a role
- **WHEN** a session calls start_session for a supervised project with a text without the marker
- **THEN** the call is denied and the text gives both lines

#### Scenario: Handed-off work
- **WHEN** hand_off_to_session is called with a plan without the marker
- **THEN** the call is denied in the same way

### Requirement: SR19 The marker gives the role
A session SHALL get its role from the marker of its first message: given by the supervisor when the owner of the lock
opened it, by the brief otherwise. A marker in a later message SHALL count by its sender. Only one written by the
supervisor or the developer SHALL turn a feature into support. A support given by a feature session SHALL be judged by
that session's steps, and only a marker of that session, the supervisor or the developer SHALL change it.

#### Scenario: Around the control through a child
- **GIVEN** a feature session without its steps
- **WHEN** it opens a session whose brief declares support, and that one edits a source file
- **THEN** the call is denied with the missing steps of the change of the first

#### Scenario: The child declares support again
- **GIVEN** the child of the previous scenario
- **WHEN** it runs `supervisor-lock role support --why <text>` and edits a source file
- **THEN** the call is denied with the same missing steps

#### Scenario: The child starts with its role
- **GIVEN** a brief of the supervisor with the feature marker
- **WHEN** the first message reaches the child
- **THEN** its record says feature, given by the supervisor

#### Scenario: A marker from another session
- **GIVEN** a feature session
- **WHEN** a session that is not the supervisor sends it a message with the support marker
- **THEN** its role stays feature

#### Scenario: A marker from a session that did not give the support
- **GIVEN** a child whose support was given by a feature session without its steps
- **WHEN** another session sends it a marker, of support or of feature
- **THEN** the child stays under the first one: its change is denied, also after it declares support again

### Requirement: SR20 A role covers the work it was declared for
A new order (typed by the developer or sent by another session, and not one of the automatic notices) SHALL leave a
support role awaiting confirmation: the next change to a product file SHALL be denied until the role is declared again.
An order with the marker, or one that only says to go on, needs no confirmation. Nothing SHALL be asked while no product
file changes.

#### Scenario: New work from the supervisor
- **GIVEN** an idle support session
- **WHEN** the supervisor sends it a message with other work and no marker, and it edits a source file
- **THEN** the edit is denied until the role is declared

#### Scenario: Go on
- **WHEN** the developer types only that it should continue
- **THEN** the support role stays confirmed

#### Scenario: A feature after a small fix
- **GIVEN** a support session that finished a small fix
- **WHEN** the developer types another order and the session edits a source file
- **THEN** the edit is denied until the role is declared for that order

#### Scenario: Automatic notices
- **WHEN** a task notification, an account-switch notice or a skill-reload notice arrives
- **THEN** the support role stays confirmed

### Requirement: SR21 A finished feature does not cover the next one
When a new order reaches a feature session whose change is archived or has no open task, `[prod-verify]` ones aside, the
role SHALL await a new declaration, and the session itself SHALL be able to declare support or another feature. The
branch that carried the finished change SHALL NOT force feature again for that session. Until a new order arrives the
finished change SHALL keep covering its last fixes.

#### Scenario: A second feature in the same session
- **GIVEN** a feature session whose change is finished
- **WHEN** the developer types another feature in words and it edits a source file
- **THEN** the edit is denied until it declares a role, and as feature it owes the steps of another change

#### Scenario: A small fix after the feature
- **GIVEN** the same session, still on its feature branch
- **WHEN** a new order asks for a small fix and it declares support
- **THEN** the edit passes

#### Scenario: An unfinished feature
- **WHEN** a new order reaches a feature session whose change has open tasks
- **THEN** its role and its change stay

### Requirement: SR22 The role outlives the process
The record SHALL be found by the app id of the session or, without one, by its CLI id, so that compaction, a resume, an
account switch and a new CLI id keep it. After a compaction the session SHALL be told its role and missing steps.
`/clear` SHALL keep a feature role and drop a support one. An unreadable record SHALL count as no role.

#### Scenario: Compaction
- **WHEN** a feature session is compacted
- **THEN** its record is unchanged and its context gets its role, change and missing steps

#### Scenario: Account switch
- **GIVEN** a feature session that comes back with the same app id and another CLI id
- **WHEN** it edits a source file without its steps
- **THEN** the call is denied as before

### Requirement: SR23 A required skill that cannot be loaded is announced
A skill SHALL count as loadable when a session can start a skill or a command of that name, global or of the project. A
required name that is not loadable SHALL hold nobody and SHALL be announced with its reason when a work session starts
and by `supervisor-lock sessions`.

#### Scenario: Required and not loadable
- **GIVEN** `supervised_session_skills` names a skill that only a person can start, with no command of that name
- **WHEN** a work session starts and the supervisor lists the sessions
- **THEN** both outputs name the skill and the reason, and no tool is denied for it

#### Scenario: Installed as a command too
- **GIVEN** a skill only a person can start and a command of the same name without that restriction
- **WHEN** the required skills are read
- **THEN** it is required like the others

### Requirement: SR24 Who is outside
This control SHALL NOT hold the owner of a lock, the helper sessions, the usage role, a headless run, a project in
fallback mode, or a session whose files belong to no project with a lock file. The lock file SHALL count at any age.

#### Scenario: Never supervised
- **GIVEN** a project without a lock file
- **WHEN** a session creates a change and edits source files
- **THEN** nothing is denied or announced

#### Scenario: Helper sessions
- **WHEN** the questions, closing or reports session works
- **THEN** no role is asked of it

### Requirement: SR25 It can be turned off and never breaks a session
`session_roles: false` SHALL turn the control off; for one project, only in an override its owner approved. Emptying
`supervised_session_skills` SHALL NOT turn it off. Any error SHALL let the call through and be logged. A recognised
change to the folder of the records SHALL be denied to everybody. A call that changes nothing SHALL NOT load the
supervision library, except as SR14 needs, nor look up the files of a pattern. Without a supervisor no git SHALL run.

#### Scenario: Editing the record by hand
- **WHEN** a session writes a file of the record folder with Write or a redirection
- **THEN** the call is denied and the text names the `role` command

#### Scenario: Broken record store
- **WHEN** the record folder cannot be read or written
- **THEN** the call passes, the error is logged and the skills control still works

#### Scenario: Unapproved override
- **GIVEN** a project file that turns the control off without the owner's approval
- **WHEN** a session without a role edits a source file
- **THEN** the call is denied

#### Scenario: A pattern in a large folder
- **WHEN** a session of a project without a supervisor runs `ls **/*.md` in a folder with many repositories
- **THEN** no folder is read for it and the call passes

#### Scenario: A reading command
- **GIVEN** a session in a linked worktree
- **WHEN** it runs its second reading command of a turn
- **THEN** the supervision library is not loaded; the first one loaded it once, to note the state of the worktree

### Requirement: SR26 The texts send a feature told in words to the flow
The supervised-session reference SHALL describe both roles, how to declare them and the three steps. The brief template
SHALL carry the marker. The integration and closing references SHALL demand `supervisor-lock steps` of a feature session
before integrating or archiving it. `multiagente` SHALL send a feature told in words to the change flow, and
`openspec-propose` SHALL say that it is not that flow and does not leave a change ready to apply.

#### Scenario: The reader of each text
- **WHEN** the lint of the references and the catalogue tests run
- **THEN** they find the role command, the marker and the three steps in the texts named above

### Requirement: SR27 The flow writes what the control demands
prepara-tarea SHALL write `VERIFY.md`, with each requirement, the proof it needs and its state. repasa-spec SHALL write
it in its second phase when it is missing. run-spec SHALL skip prepara-tarea only when the change also has a
`VERIFY.md`. A denial for a missing step SHALL name the skill file of that step to read and follow, not only its
command.

#### Scenario: A change written by hand enters run-spec
- **GIVEN** a change with `proposal.md` and no `VERIFY.md`
- **WHEN** run-spec reads its first phase
- **THEN** its text sends it to prepara-tarea

#### Scenario: A command of the same name that is not the step
- **GIVEN** a machine whose repasa-spec command is a short review that writes no file
- **WHEN** a feature session is denied for that step
- **THEN** the text names the `SKILL.md` that writes `GAPS.md` and `READY-TO-APPLY.md`
