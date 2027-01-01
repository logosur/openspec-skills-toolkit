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
In the root's session a call with no agent in it SHALL be denied when it certainly writes a file outside the supervision folder,
merges, pushes to the main branch, launches a workflow, releases, deploys, installs, runs a heavy job here, or launches an agent
without its mission. The denial SHALL give the command that opens a mission. An order typed there SHALL NOT lift it. Reading,
messages, supervision commands, its registry, the queue and other launches SHALL NOT be denied.

#### Scenario: Each certain case
- **GIVEN** `root_executes: deny`
- **WHEN** the root edits a source file, redirects a command into one, or runs `git merge x`, `git push origin HEAD:main`,
  `supervisor-lock integrate -- make merge`, `gh pr merge 7`, `gh api -X PUT …/pulls/7/merge`, `gh workflow run x.yml`,
  `gh release create v2`, `git push --tags` or the installer of the toolkit
- **THEN** each call is denied, and the text names `mission open`

#### Scenario: The installer, decided
- **GIVEN** a change that was just integrated
- **WHEN** the root runs the installer of the toolkit
- **THEN** it is denied, and the text says why: the developer's rule is that the root does not execute actions, and installing is one,
  so the carrier of the mission installs

#### Scenario: The same by another route
- **GIVEN** `root_executes: deny`
- **WHEN** the root merges with a request to the API of the repository (`curl -X PUT …/pulls/3/merge`), turns on the automatic
  merge of the app, gives `git push origin main` to `at`, or runs a `make` target whose recipe deploys or pushes to main
- **THEN** each is denied as the command it stands for; a `GET`, turning the automatic merge off and a harmless target pass

#### Scenario: Another agent without a mission
- **GIVEN** `root_executes: deny`
- **WHEN** the root starts `claude -p`, `claude --bg`, `codex exec`, `claude-fallback`, `fallback-mode run add`, a `Workflow` or
  a scheduled task whose text has no line `Mission: <id>` of an open mission nor `Mission: none`
- **THEN** it is denied and the text gives the line; with the line it passes, and a text that cannot be read is counted

#### Scenario: A file that is no product
- **WHEN** the root runs `git log > /tmp/d.txt`, writes a note in a folder of `root_write_dirs`, and writes one in a folder that
  the project did not name
- **THEN** the first two pass, and the third is denied with the key, the file it goes in and who approves it

#### Scenario: A heavy job of the root
- **GIVEN** one local slot, and sessions of the project that wait for it
- **WHEN** the root runs `heavy-job run -- npx playwright test`, `heavy-job hold -- x` or a complete suite without it,
  which the classifier of the machine calls heavy
- **THEN** each call is denied; `heavy-job status`, `log`, `jobs`, `memory` and `scan`, and `cloud-tests status`, `result`, `wait`
  and `request`, pass and are not counted; one light test is counted as `suite`

#### Scenario: A push without a branch
- **WHEN** the root runs `git push` with the main branch checked out, and then with a work branch checked out
- **THEN** the first is denied and the second is not

#### Scenario: The root deploys a project that declares nothing
- **GIVEN** a project without `deploy_commands`
- **WHEN** the root runs `make deploy-staging`, `./bin/deploy` or `npm publish`
- **THEN** each is denied by the built-in list

#### Scenario: The root audits
- **WHEN** the root runs `git fetch`, `git log`, `supervisor-lock sessions`, `gh run list`, `actions-launch --dry-run`, reads
  a file, or writes its registry, its session's temporary folder, its memory or a folder of `root_write_dirs`
- **THEN** nothing is denied

#### Scenario: The developer orders something in the root's session
- **GIVEN** the developer has just typed in it that a button must change
- **WHEN** the root edits the file of the button
- **THEN** the call is denied, and the same order is accepted as the source of a mission

### Requirement: H51 A root opens sessions only in its own project
A root SHALL NOT open a session in a folder or repository of another project (a certain case, class `launch`), and the text
SHALL name that project and its root. It SHALL pass when the brief has a line `Order: <words>` that the developer typed in that
same session, at any time, in a message that names the other project, or with which the developer answered a dialog whose
question or answer names it.

#### Scenario: Another project
- **GIVEN** the root of project A, and project B with its own root
- **WHEN** it opens a session in a folder of B, or through a symbolic link to it, without an order of his
- **THEN** the call is denied and names the root of B

#### Scenario: Its own project
- **WHEN** it opens one without `cwd`, in its checkout, or in a worktree of the same repository
- **THEN** it passes and is not counted

#### Scenario: A folder with several repositories
- **WHEN** the folder is in no repository and holds those of other projects
- **THEN** it is denied; when the folder is the one the root itself supervises, its repositories are its project

#### Scenario: An order from before the last compaction
- **GIVEN** he typed it five days ago and the conversation was compacted since
- **WHEN** the brief quotes it
- **THEN** it passes; words that are only in the summary of the compaction do not

#### Scenario: An answer of his in a dialog
- **GIVEN** the developer answered a dialog that names B by choosing or writing what to do there
- **WHEN** the brief quotes that answer
- **THEN** it passes; the question and the options not chosen are not the words of the developer

#### Scenario: A place that says nothing of its project
- **WHEN** it opens one in a saved environment, on another machine, or in a folder with no repository and no root
- **THEN** it passes and is counted

#### Scenario: What others say that he said
- **WHEN** the quoted words are only in a brief or in a message of another session
- **THEN** it is denied

### Requirement: H37 What is doubtful is counted, not denied
An inline program, a program run from a file, a command that cannot be parsed, a commit, a push of another branch, a light test
and a copy to another machine SHALL pass in the root's session and be recorded with the time, the class, the first word and
the sign that was seen, never the whole command. `supervisor-lock root-gate --report` SHALL print, by class, how many were
counted and denied in a period. Which classes are denied later SHALL be decided with that report.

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

### Requirement: H43 A command is judged by what it runs, not by what it mentions
What is typed and a shell file SHALL be read with the same reader, without comments or quoted text, and after taking off a
wrapper that only waits or limits. Another program, or a script that cannot be read, SHALL be counted as `script` with its
sign. A command installed in the scripts folder of the machine SHALL be judged by its name and arguments. Whatever moves the
main branch SHALL be a certain case; on another branch, or a pull from its own upstream, it SHALL be counted.

#### Scenario: A shell script
- **GIVEN** `root_executes: deny`, a script that runs `git push origin main` and another that only has it in a comment
- **WHEN** the root runs `bash` with each
- **THEN** the first is denied for the push, and the second passes and is counted as `script`

#### Scenario: A program that mentions a command
- **GIVEN** `root_executes: deny`
- **WHEN** the root runs `python3 global/scripts/cloud-tests status` and `python3 global/scripts/routines list`, whose texts
  have `git push` in their own tests and in a list of permissions
- **THEN** both pass and are counted as `script`, with the sign «push»

#### Scenario: An installed command
- **WHEN** the root runs the installed `actions-launch --dry-run`, and then the same command without `--dry-run`, with `--check` or not
- **THEN** the first passes without being counted, and the second is a certain case

#### Scenario: Behind a wrapper
- **GIVEN** `root_executes: deny`
- **WHEN** the root runs `git push origin main` behind `heavy-job run --`, `flock <file>` or `timeout 60`
- **THEN** each is denied for the push

#### Scenario: Other ways to move a branch
- **GIVEN** `root_executes: deny`
- **WHEN** the root runs `git pull origin x`, `git revert`, `git am`, `git reset --hard` or `git branch -f`, on the main branch
  and on a work branch
- **THEN** the first ones are denied and the second ones are counted

#### Scenario: Bringing what is already published
- **WHEN** the root runs `git pull --ff-only` on the main branch, from its own upstream
- **THEN** it passes and is counted

### Requirement: H53 What the root did is known by its effect
The hook SHALL write down what moved the main branch, put a tag or changed a tracked file during a call of the root that can write. It
SHALL count against the root only when nobody else was at work there or the gate reads the merge, push or tag where a command is run;
otherwise it names who was there. Each round SHALL give, once and without an author, every commit and new tag that reached the
main branch, here or in the remote, and no mission explains. It SHALL deny nothing.

#### Scenario: A route nobody thought of
- **GIVEN** `root_executes: deny`
- **WHEN** the root runs a program that the control does not know and it pushes to the main branch, or changes a file with
  `patch`, `git checkout <branch> -- <file>`, `git stash pop` or `curl -o`
- **THEN** the root is told in that turn to pass the work to a carrier, and the watcher gives `ROOT executed` with the command and hour

#### Scenario: What nobody sees at the moment
- **WHEN** a commit reaches the main branch from the background, a terminal, another machine, a click in a browser or a push to the
  address of the remote, and no mission has it
- **THEN** the next round gives `MAIN moved without a mission: <sha> <subject>` once, and no reference of the repository moves

#### Scenario: What a mission explains
- **WHEN** the commits of its branch arrive by a merge, a squash, a cherry-pick or a rebase that keeps its author
- **THEN** the round gives no line of them

#### Scenario: The root joins the work of a mission
- **GIVEN** nobody else at work in the project
- **WHEN** the main branch moves during a call of the root to commits that a mission has
- **THEN** it is `ROOT executed`, like any other move

#### Scenario: Somebody else was there
- **GIVEN** a carrier that is not gone, a subagent of the root at work, or another live session of the project
- **WHEN** the main branch moves then, also with a version or a change log that the carrier commits while it integrates
- **THEN** the round and the report say what moved, what the root was running and who was there, and neither the root nor its
  watcher is told at that moment

#### Scenario: The word is not the act
- **GIVEN** somebody else at work in the project
- **WHEN** the command of the root has «merge», «push» or «tag» in a text, in the name of a file or as an argument of another program
- **THEN** it is a fact with who was there; `git` or `gh` doing it, also under `bash -c`, `env` or `timeout`, or a task whose name
  says it (`npm run merge`, `make release`), counts against the root

#### Scenario: More facts than the line holds
- **WHEN** there are more than five
- **THEN** the round says how many it leaves out and that `root-gate --report` has them, and a changed file is among the ones it gives

#### Scenario: Nothing of the root
- **WHEN** the root waits, reads or brings what was published, or it
  changes branch with no other change
- **THEN** the root is accused of none of them

#### Scenario: The remote does not answer, or the repository is big
- **WHEN** the remote cannot be read, or the files are more than the limit of the look
- **THEN** the line of the round says it, and the commits are matched in the next round that can

#### Scenario: Who pays for it
- **WHEN** a call of any other session, or of a tool that cannot write, ends
- **THEN** no Python starts for it

#### Scenario: The look fails
- **WHEN** a file it needs is damaged
- **THEN** the error is logged and the call goes on

#### Scenario: Only recorded
- **GIVEN** `root_executes: count`
- **WHEN** the root changes a tracked file, or a commit without a mission reaches the main branch
- **THEN** the finding is in `root-gate --report` and in the line of the round, and neither the root nor the watcher is told

### Requirement: H38 The denial is switched on first in one project
`root_executes` SHALL be `count` or `deny`, with `count` as the value shipped: the certain cases pass and are recorded as
denials that would have been. A project SHALL be able to declare `deny` in its own override without any approval, because
it restricts. In both modes the round of the root SHALL say the mode and the count since the last one.
During an episode of the reserve mode `deny` SHALL read as `count` in a project subject to it.

#### Scenario: Counting
- **GIVEN** a project without the key
- **WHEN** the root runs `git merge x`
- **THEN** it passes and the report has it as `would-deny merge`

#### Scenario: Switched on in one project
- **GIVEN** two projects, one with `root_executes: deny` in its override
- **WHEN** both roots run `git merge x`
- **THEN** only the one of that project is denied

#### Scenario: A project in reserve mode
- **GIVEN** a project with `deny` that is subject to an episode of the reserve mode
- **WHEN** the root runs `git merge x` during the episode, and after it
- **THEN** the first passes and is counted, and the second is denied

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
A new commit counts only when it leaves a file changed, and a state already seen is not progress again. A wait SHALL last
24 hours at most; a second one with no progress between them SHALL be a finding; a third party SHALL be one that the root
has already confirmed in a mission of the project.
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
A session, the lock of a scope, or an active change with open tasks, that belong to the project
and to no mission, SHALL be a `NOMISSION` finding. When an order, a specification or the written goal of the project backs
it, the root SHALL give it a mission; otherwise it SHALL ask that session once and, without a written reason, stop it with
everything kept and tell the developer. What reached the main branch without a mission SHALL be one line of H53 for each move, and no finding of this kind.
Each round SHALL have one free line: what the root saw that fits no list, or «nothing».

#### Scenario: A session nobody gave a mission
- **GIVEN** an idle session of the project without a mission
- **WHEN** the watcher of the root looks
- **THEN** it ends with `NOMISSION session <id>`

#### Scenario: Commits that no mission explains
- **GIVEN** two commits on the main branch since the last round that no mission recorded as its integration
- **WHEN** the watcher looks
- **THEN** each one is a `MAIN moved` line (H53), once, and there is no `NOMISSION` for it

#### Scenario: An open change that nobody carries
- **GIVEN** a small mission at work, and three active changes with open tasks, one of them parked, without a mission
- **WHEN** the watcher looks twice in the same round
- **THEN** it gives one `NOMISSION changes <slug>, <slug>` with the two that are not parked, and not again until that list
  changes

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

#### Scenario: Integration by a subagent
- **GIVEN** a mission carried by a subagent, whose commands run with the identifier of the root
- **WHEN** it runs `integrate` in the worktree of its mission, and in another folder
- **THEN** the first runs, because the carrier is hosted by that session, and the second is refused

#### Scenario: Two at once
- **WHEN** two carriers of one repository integrate at the same time
- **THEN** the second waits for the first, as today, and runs when its turn comes: what was accepted before the wait is
  accepted after it

#### Scenario: Nothing written authorizes the deployment
- **WHEN** a mission ends its integration in a project whose deployment nobody authorized
- **THEN** its finish does not include the deployment, and the operation waits in the question queue

### Requirement: H11 A mission does not wait for the developer to come back
Outside a turn of the developer, when no session can be started, the root SHALL launch a subagent of its own as carrier.
Every launch by the root SHALL have a line `Mission: <id>` or `Mission: none`. One without it, or for a mission without a
worktree unless its kind is `answer`, SHALL be refused in `deny`, and in `count` SHALL pass, be recorded and be told once by
`watch`. The control SHALL record the launch (H42), also the one of a mission without a worktree that `count` let through, so
that each launch of one message has its carrier. That subagent SHALL NOT write a product file of another worktree directly.

#### Scenario: The developer is away
- **GIVEN** an open mission with its brief, worktree and branch on disk, and a turn opened by a signal
- **WHEN** the root launches a subagent with the line of that mission
- **THEN** the first call of that subagent is already judged by its mission, and no proposal waits for a click

#### Scenario: A launch without the line
- **WHEN** the root launches a subagent whose text has no such line, or names a mission that is closed or has a live carrier
- **THEN** with `deny` it is refused, and the text gives the line to add or the carrier that exists; with `count` it goes ahead, and
  the watcher gives `ROOT launched without a mission` once

#### Scenario: A mission without a worktree
- **GIVEN** `root_executes: deny`
- **WHEN** the root launches a subagent for a mission of support that has no worktree, and for one of kind `answer`
- **THEN** the first is refused with the options that `mission step` lacks, and the second passes

#### Scenario: A panel or an auditor
- **GIVEN** a subagent launched with `Mission: none`
- **WHEN** it runs one of the certain cases of H2
- **THEN** it passes, because only the root itself is stopped, and it is counted as `unknown`

#### Scenario: Outside its worktree
- **GIVEN** `root_executes: deny`
- **WHEN** the subagent of a mission edits a product file of another worktree, or of the main checkout
- **THEN** the call is denied

#### Scenario: What its mission orders outside its worktree
- **GIVEN** `root_executes: deny`
- **WHEN** that subagent runs `integrate`, whose command changes the main checkout, runs the installer, or writes in its
  temporary folder or in one of `root_write_dirs`
- **THEN** nothing is denied

#### Scenario: A subagent of the carrier
- **WHEN** the carrier launches another subagent without the line, and that one changes a file of the worktree of the mission
- **THEN** both calls pass: it is found by the chain of its parents

### Requirement: H39 The control knows who calls, the command does not
The hook, and no command, SHALL decide who calls: who may run `integrate`, a deployment and `mission done` (the carrier of
that mission), and `mission open`, `step`, `close`, `reopen` and `audit` (the root, or the mission supervisor for those that
hang from its own). It SHALL find the mission of a subagent from the identifier of the call that launched it. When it
cannot, the call is not the root's: it SHALL pass, be counted and be a finding of the round.

#### Scenario: A subagent that carries a mission
- **GIVEN** a subagent of the root recorded as the carrier of a mission
- **WHEN** it runs `integrate -- make merge` in the worktree of the mission, and the root runs the same
- **THEN** the first passes and the second is a certain case of H2

#### Scenario: A subagent closes its own mission
- **WHEN** that subagent runs `mission close`
- **THEN** it is denied, and the text says `mission done`; `mission reopen` and `mission audit` are denied to it too

#### Scenario: Its metadata cannot be read
- **GIVEN** `root_executes: deny`, and a subagent of the root whose metadata is missing or has other names of fields
- **WHEN** it edits a file, runs `integrate` or pushes to the main branch
- **THEN** it passes and is counted as `unknown`, the next round of the root says how many there were, and what reached the main
  branch without a mission is said too (H53)

### Requirement: H42 A launch is a carrier only once it started
The control SHALL write a launch as pending, with the identifier and the time of the call. It SHALL become the carrier when
the metadata of a subagent names that call. Before a second launch is judged, that metadata SHALL be looked for and the
first one promoted. Only a launch of more than 60 seconds without it SHALL count as none: a new launch SHALL be accepted and
the mission SHALL be `due:replace`. Otherwise a second launch SHALL be refused while the first is pending or its carrier is
alive.

#### Scenario: Another control refuses the launch
- **GIVEN** a launch written as pending that another control refused, so that no subagent exists
- **WHEN** 61 seconds have passed
- **THEN** the mission is `due:replace` with no carrier, and the next launch for it is accepted

#### Scenario: Its first call comes before the promotion
- **GIVEN** a pending launch of five seconds ago
- **WHEN** the subagent of that call edits a file of the worktree of the mission
- **THEN** it is found by the pending launch and the call passes

#### Scenario: Two launches in a row
- **WHEN** the root launches twice for one mission within ten seconds
- **THEN** the second is refused, and the text names the first

#### Scenario: It started and has only read
- **GIVEN** a launch of five minutes ago, still pending because its subagent made no call that the hook receives
- **WHEN** the root launches again for that mission
- **THEN** the metadata is found, the first is promoted to carrier, and the second is refused

### Requirement: H44 Not knowing whether a carrier lives does not block its mission
A carrier without a mark of its end SHALL NOT be alive for that alone: its state is «unknown» unless something else proves
it. An unknown carrier whose transcript is silent for `progress_min`, or whose host runs in another process than the one
that launched it, SHALL be gone: its mission is `due:replace`, without an order before. Any other unknown carrier SHALL
count as alive.

#### Scenario: Silent for two days
- **GIVEN** a carrier without a mark of its end, whose host is alive and whose transcript stopped two days ago
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:replace`, and a new launch for it is accepted

#### Scenario: The host started again
- **GIVEN** a carrier without a mark of its end that wrote two minutes ago, and its host now running in another process
- **WHEN** the watcher looks
- **THEN** it gives `MISSION <id> due:replace`

#### Scenario: It wrote a moment ago
- **GIVEN** a carrier without a mark of its end that wrote two minutes ago, in the same process of its host
- **WHEN** a second launch for its mission is judged
- **THEN** it is refused

### Requirement: H13 A mission ends by proof and hands over
Own work is what the branch holds that the main branch had not reached when the mission was opened, however it came. The
final content of the branch SHALL be in the main branch, not every draft: an own commit that is not there SHALL be listed,
and `done --discarded "<why>"` accepts all of them in one line, which the root reads with their titles and may reject. A
branch whose whole own work was discarded, and one of which nothing reached the main branch, is not done. An explicit
revert in the main branch, by its text or by the exact inverse patch, takes the work out at `done` and at `close`; a later
rewrite does not. A branch merged and deleted before any look is proved with `done --commit <sha>`, a commit of the main
branch that it did not have at `open`. A change of mode is a change. A `file:` result is proved when its content differs
from what it was at `open`, never by its date. A feature SHALL have own work outside `openspec/changes`, unless opened as
only documents, and its `proofs` and `deployment` SHALL be signed by an agent that is not its carrier (`mission sign`, the
identity of I19); a deployment with no folder of a change is that signature. While a launch is pending and not yet linked,
the session that it started is the carrier: a signature SHALL be refused to a session whose first message names the mission
and, with the reason and who signs, to one whose first message cannot be read; the session that launched it, and the one that
holds the supervision, keep signing. Every park SHALL have an hour, 24 hours at
most, unless his words or a hard limit of the queue hold it, and a finding when it passes. Two missions that wait for each
other SHALL be a finding at once. One session SHALL carry one open mission at a time. A record closed without
`mission close` and without proof SHALL be a finding.
`mission done` SHALL exit 6 and list what is missing while a part of the finish is not proved on disk. When all that is left
is a third party, a hard limit or the work of another open mission, `mission done --remaining <what> <who>` SHALL be accepted:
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

#### Scenario: It leaves the rest to the root
- **GIVEN** three missions that end before one publication
- **WHEN** one of them runs `mission done --remaining "publication" root`, with and without the identifier of the open mission
  that publishes
- **THEN** the first is accepted, and the second exits 6 and says to open that mission

#### Scenario: Something of its own is left
- **WHEN** it runs it naming as remaining a task of its own, or a hard limit that is not in the question queue
- **THEN** it exits 6 and nothing passes to the root

#### Scenario: The day comes
- **GIVEN** a wait of the root with its day
- **WHEN** that day comes and the store has not answered
- **THEN** the watcher gives `MISSION <id> rest` once, and the root writes the next day or opens a mission

#### Scenario: The day is put off again
- **GIVEN** a wait of the root whose day was already put off once
- **WHEN** it writes another day with and without what the third party answered and where it was looked up
- **THEN** the first is accepted, and the second is refused and names what is missing

#### Scenario: Questions of a scope
- **GIVEN** a supervisor of `marketing` with two open questions in the queue, one parked change and a session at work
- **WHEN** it releases with `--handover`
- **THEN** all of it is listed for `main`, and the session keeps working with its mission

### Requirement: H14 The root closes and archives what ended
A mission that is `done`, or whose finish is proved and its carrier is silent, SHALL be checked on disk and closed by the
root, and its session archived in that round. A session SHALL NOT be archived with unsaved work, live background work, an
unanswered question, a message of the developer without an outcome, something he has not been shown, or while he drives
it. Where archiving is not authorized in writing, it SHALL be queued once and stop being a finding. A question SHALL hold the
session where it was shown while its dialog is before him, and without a dialog that can be seen until its clock passes; once
the dialog or the process is gone it SHALL NOT hold it, and the question goes on by its own clock. A dialog without a result
after which the session went on working is gone once that clock passed. A session whose conversation cannot be read SHALL be
left out and named, and SHALL NOT stop what is said of the others.

#### Scenario: The dialog of a question is no longer there
- **GIVEN** an idle session where a question was shown, its dialog dismissed or its process dead, and no answer
- **WHEN** the watcher of the root looks
- **THEN** the session is a candidate to archive, and with the dialog still open it is not, even after the clock of the question

#### Scenario: A dialog that a change of account cut
- **GIVEN** an idle session whose dialog, of three days ago, never got a result, and that worked after it
- **WHEN** the watcher of the root looks
- **THEN** the session is a candidate to archive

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
- **THEN** one notice names the project and what the root failed to do, such as «did not replace the carrier of <goal>», and
  there is no second notice for that set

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
The ladder, the findings, the closing and the audit SHALL leave out other projects, sessions asleep by the developer's order,
paused projects, projects subject to an episode of the reserve mode, and a session in which he typed within `presence_min`. What is left out by order SHALL be one line, without its
missions, and SHALL hold no turn. Waking a session that is expensive to resume SHALL keep its approval, and its mission
SHALL be `due:replace` with no order. A hard limit or an approval of the developer SHALL NOT be taken by the root or by a
mission.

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
- **THEN** the mission is `due:replace` without an order before: its carrier is replaced from disk, with no request to wake it

#### Scenario: Its work cannot be read from disk
- **GIVEN** that mission, and work that only the conversation of its session has
- **WHEN** the root writes that reason
- **THEN** its resume is requested as today, and the mission is shown as waiting for the developer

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

### Requirement: H45 An open order moves, or the round says why not
Each open mission SHALL have a clock read from disk: the time it worked and the time it waited, each wait with what it was
on (a cloud run, the local queue, a usage limit, an approval of the developer, another mission, a third party or nobody).
Time with nobody, and time after what was waited for ended, SHALL count as lost from its first minute. The clock SHALL be
built from what is already measured and SHALL NOT add a store.
The watcher of the root SHALL give a `CLOCK` line, with its cause and the one action that removes it, when nothing has run
for an open mission for `progress_min`; when the share of its time not working passes `wait_share_max_pct`; when a job or a
cloud run has waited longer than the work it waits to do, or a job waits with a slot free; when at the measured pace a usage
window would be used up before it resets while missions are open, naming who spends most and what to cut; and, from the
first minute, when an approval only the developer can give blocks a mission and was not asked. A reading of the window that
is missing or old SHALL be said and SHALL hold no turn. A line SHALL stop only when what it says changes: seeing it, or a
turn held for it, does not close it. The report to the developer SHALL carry, for each mission, its worked and its lost
minutes with the cause.

#### Scenario: Two gaps at the usage limit
- **GIVEN** a mission opened 14 hours ago whose session was cut by a usage limit twice, for 285 and 253 minutes
- **WHEN** the clock is read
- **THEN** 538 minutes are waiting on the usage limit, and the round says the share and the cause

#### Scenario: Nobody resumes after the reset
- **GIVEN** a limit that reset 100 minutes ago and no turn since
- **THEN** those 100 minutes are lost and the line says to send the carrier on

#### Scenario: A short test behind a long one
- **GIVEN** a job of two minutes queued for ten behind one that holds its slot for an hour
- **THEN** one line names both and what to run or stop

#### Scenario: A free slot with jobs waiting
- **GIVEN** a job that waits twelve minutes with a slot free
- **THEN** one line says so, with why the queue holds it

#### Scenario: Seen and not moved
- **GIVEN** a stalled line that was printed and held a turn of the root
- **WHEN** the next round comes and nothing ran
- **THEN** the line is still there

### Requirement: H46 An order of the developer is never set aside in silence
A mission or a change whose source is an order of the developer SHALL be parked only with his words, or with a hard limit
already in the question queue. Any other pause SHALL be recorded with its reason and the hour at which it is taken up
again, at most a day away, SHALL be named in the next message to him, and SHALL be a finding when that hour passes.
Closing it with its finish not proved SHALL take his words or such a limit. His words SHALL be checked against a message
he typed. A limit in the queue SHALL count only when its item is admitted, and signed if it needs it (I19): an item that no dialog may
show sets no order aside, and the refusal SHALL name what it lacks. The hour printed SHALL be his local one. A question of the queue SHALL be written in the record as `ask:<id>` and in no other form, so that the queue
sees the work that waits for it. An order with no progress on disk for `order_idle_min` SHALL be a finding, whatever state was written for it.
One with nothing dated on disk SHALL be told as «unknown since when», and no minutes SHALL be given for it.

#### Scenario: The supervisor puts it behind other work
- **GIVEN** an open mission whose source is a message of his
- **WHEN** the root runs `mission park` with only a reason of its own
- **THEN** it is refused, and the text asks for his words or for an hour

#### Scenario: Parked before this rule
- **GIVEN** a parked mission of an order of his with no words, limit or hour in its record
- **WHEN** the missions are listed
- **THEN** it is shown as set aside, to be told to him

#### Scenario: The written state says that it is going on
- **GIVEN** an order recorded as open, whose branch has had no commit for longer than `order_idle_min`
- **WHEN** the watcher of the root looks
- **THEN** it gives `ORDER <id> idle` with the last commit and its hour

### Requirement: H47 Each order of the developer has one row kept by a program
Each order SHALL have a row with his literal words, its date, what carries it and its last progress. The state SHALL be
computed from disk (`installed`, `in a branch`, `specified`, `nobody`) and SHALL NOT be typed; when what it depends on
cannot be read it SHALL be `not known`. Only an agent that did not write the work SHALL mark a row as accepted.
An order SHALL have its row whatever its length, when it is a whole message of his, and also when he typed it inside a
dialog. Given again, in the same words or with `mission order-add --again <row>`, it SHALL keep one row with every hour and the count, SHALL
stop being accepted, and the watcher SHALL say it before anything else as `ORDER <row> repeated <n>` until something carries it.

#### Scenario: He has to repeat it
- **GIVEN** an order with its row, accepted or not
- **WHEN** he gives it again and it is recorded
- **THEN** the row has both hours, is not accepted, and the next round of the root begins with `ORDER <row> repeated 2`

#### Scenario: A short one, and one inside a dialog
- **WHEN** his whole message is «upload it», or he writes an order as the answer of a dialog
- **THEN** each one has its row

#### Scenario: Merged is not installed
- **GIVEN** an order whose code is in the main branch and not in the installed files
- **WHEN** the list is printed
- **THEN** its state is not `installed`

#### Scenario: The author accepts its own work
- **WHEN** the session that wrote the code marks the row as accepted
- **THEN** it is refused

### Requirement: H48 Two missions that change the same are told
`mission open` SHALL record the paths it will change and SHALL name any open mission that shares one. Paths said later,
with `mission step`, SHALL be checked the same way.

#### Scenario: The same file
- **GIVEN** a mission on `a.py`
- **WHEN** another names `a.py`
- **THEN** the first is named before it opens

### Requirement: H49 A third delivery is seen by him before more changes
After two deliveries he rejected, a third SHALL be shown to him before more changes. A rejection SHALL be recorded with
words he typed, once for each message, and SHALL follow the change into a new mission of it. Until what he was shown is
recorded, `mission done`, `mission close` and a new mission of that change SHALL be refused.

#### Scenario: Two rejections
- **GIVEN** two rejections
- **WHEN** a third version is ready
- **THEN** no new change starts until it was presented

### Requirement: H50 The size of the process is voted, not chosen by the session
A mission of kind `feature` SHALL record the vote of three or five agents that says whether it follows the three steps or
goes direct. Without it, `mission open` SHALL exit 2.

#### Scenario: A session decides alone
- **WHEN** a feature mission is opened without a recorded vote
- **THEN** it exits 2 and names the vote as missing
