# Design — order-ledger

## Facts

- F1 A typed message is a `user` record with `origin.kind` `human`, or a `queued_command` attachment when it is written in the
  middle of a turn. One spoken on a call has the same origin and two blocks: a system reminder that says «came from a voice
  call», and a line that begins «Spoken on a voice call, …:». `human_turns` already takes the three as his.
- F2 Another project learns of a change of the supervision texts because `lint` compares their digest with the one its lock
  keeps. The watcher, the reviving task and the reload message all ask there.
- F3 Pending work that no agent parks is raised through `backlog_state`. What is there refuses the guard of a supervisor and
  holds its turn. Every wait, on guard or not, also asks other modules for their lines (`actions.events`, `rc.events`,
  `askdue.askdue_events`), and `cloud.announce_once` keeps what was said and says it again after a period, also what was
  already true when the wait began. These lines hold nothing.
- F4 What is said on a call and not delivered is a `system` record, `subtype` `voice_call_talk`, whose text begins by saying
  that it is no input of the user; a second line begins «User (voice):» or «Claude (voice):», and `origin.saidAt` has the
  moment. `human_turns` ignores it. In one long working session, of 127 stretches of the caller 55 were word for word in a
  delivered message, all within some two minutes, 69 were in none (61 of them with eight words or more), 3 were too short to
  tell and none was in between. So the words are enough to know what was delivered.
- F5 A command, of the application or of a skill, begins with the same marks in the transcript. Its text goes in
  `<command-args>`; one of the application is followed by a record with its own output.
- F6 The host leaves two traces of an agent. Beside its transcript, `agent-<id>.meta.json` has `toolUseId`; and the
  transcript of who launched it has the call with that id, whose `prompt` is the first message of the agent. Read in 60
  agents of this machine: the two agree in the 60. An agent launched by another agent has `parentAgentId`.
- F7 The first code of this change was refuted (`GAPS.md`, «Eighth review»). Every fault named there was seen again in throwaway
  state before it was classified. What follows from D27 on, and the lines that name them above, are the answer.
- F8 A program can ask a small model by itself: `claude -p` with `--safe-mode`, `--tools ""`, `--strict-mcp-config`,
  `--no-session-persistence`, its own `--system-prompt`, `--model` and `--json-schema`. One made on 2026-12-30 with a
  synthetic message, three open requests and one text took 4 seconds, 1,900 tokens in and 690 out, and 0.0007 dollars at the
  list price; it gave the right place, withdrawal and answer. It is one case: it shows that it can be done and what it costs,
  not how often it is right. An agent launched by a session loads its whole instructions and tools besides, and the session
  writes its brief.
- F9 Measured in the branch of `message-triage` (its `evidence/`), not here: with `--tools ""` alone the call keeps the
  advisor of the server, and `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` takes it away; when the hook of a message runs, its input
  has no origin and the transcript does not have the message, that is there at the first call of a tool, at the end of the
  turn at the latest, with the same `prompt_id`; one sent in the middle of a turn arrives with the identifier of the one that
  opened it, and its record is a `queued_command` with its text and no identifier. That the application runs the hook for
  each typed or spoken message, and that a process started by it lives on and can make the call, is not observed there: task
  10l looks at it.
- F10 The host cancels a hook at the `timeout` of its entry and lets the tool go ahead. The entries that call the gate have
  10 seconds, and two more controls run in the same one.

## Decisions

- D1 **The program fills the ledger, not the session.** An order that a session has to write down is an order it can forget.
- D2 **Every message counts as an order until somebody says otherwise.** To guess that a message is not an order would hide
  one. What is known without guessing is a whole message that is one of the configured phrases, and nothing more: to go on
  (`go_on_phrases`), to give thanks (`thanks_phrases`), or a command that closes the session (`closing_commands`), with the
  values of D37; and a command of the application. The program joins those to the order before them, if there is one. The
  rest is said by readers (D27).
- D3 **The format is a file, with no words of his.** The readers need states and times. The words, the reasons and who closed
  an order stay in another private file beside it. `~/.claude/state/orders/<digest of the main checkout>.json`, folder 0700
  and file 0600:

  | Field | Meaning |
  |-------|---------|
  | `format` | 1; another number is «unknown» for a reader |
  | `project`, `supervisors` | main checkout; list of `subproject` (null for the whole) and `session`, one for each live lock |
  | `generation` | number of the writing, the same in the two files (D30) |
  | `filled_at`, `filled`, `unread` | when all of it was filled; for each session, when its own transcript was; how many could not be read: transcripts, folders and lines (D31) |
  | `missing` | what is not installed yet and this list needs: `acceptor`, `signals`, `turn_end`, `voters`, `claims` (D34) |
  | `questions[]` | each question shown to him: `session`, `at`, `state` (`open`, `answered`, `dismissed`), `request`, the one whose words it has, or null (D35) |
  | `raised_by` | `ledger` or `inventory`: who raises what is late (D6) |
  | `moved_at`, `unplaced`, `corrected` | last time his words moved a request, or a doubt was settled; how many are not read; how many times he corrected it |
  | `orders[].id`, `session`, `message`, `at`, `voice` | where and when he said it |
  | `orders[].state`, `since` | `open`, `observing`, `accepted`, `answered`, `withdrawn`, `replaced`, `joined` (it asks for nothing new and is a part of `part_of`); one it does not know is «unknown» for a reader |
  | `orders[].subproject`, `times`, `replaced_by` | null when there are none; how many times he said it; id |
  | `orders[].progress_at`, `held_by`, `asked_at`, `wait_until` | last fact, session that has it, request without a verdict, end of a wait; null when none |
  | `orders[].session_app` | id of the application for that session, or null |
  | `orders[].read_at`, `delivered`, `part_of` | when a reader placed it, or null; false for talk of a call; id of another order, or null |
  | `requests[]` | the list, in order: one row for each thing he asks that is not closed; `id`, `order`. The id is that of the order, a point and a number that is never used again: dividing keeps it for the first part and gives new ones to the rest |
  | `requests[].rule`, `placed_at`, `placed_message` | number of the rule (D17); when, and the message with the phrase |
  | `requests[].holds`, `begun_at`, `ready_at` | it holds the list; its first fact of work, or null; when it had its last result, or null (below) |
  | `requests[].said_at`, `told_at` | when a session said that its text answers it; when a reading saw that it does; null when none, and both null again when a reader says no |
  | `requests[].waits_for`, `passed_over` | `acceptance`, `review`, `use`, `third`, `him` or null, each with its end in `orders[]` (`asked_at`, `checks`, `wait_until`), and `him` only with a row of `questions` that names it (D35); times another one went before |
  | `requests[].proposed` | what a session, or one reading, said and no other has said yet: `answered`, `withdrawn` or `nothing`, and by how many readings (0 or 1); null when none |
  | `requests[].asks` | `work`, `told` or `nothing`, as the readings said; `work` as soon as one says it (D27) |
  | `calls` | how many readings were made, how many failed, and their cost |
  | `requests[].left_at` | when its session left it (D33); null when somebody has it |
  | `stopped` | moment and message of his that stopped everything, or null |
  | `orders[].reach`, `covers`, `carried_by` | `once` or `always`; `project` or `all`; paths of the rule or control; null until the acceptor says it |
  | `orders[].checks` | list of `id` and `due`: checks of real use, and the second reading of what one reader said (`proposed`) |
  | `orders[].clauses` | `total` and `open` |
  | `orders[].accepted` | the moments it was accepted |
  | `orders[].results` | list of `at` and `text`: the acceptance, and the first 16 hex of the sha256 of the sentences that tell it |

  **The first** is the first row with neither `said_at` nor `told_at`: he has no answer to it. If it has a wait with its end,
  the next one can be told after one sentence that says what the first waits for. Asking for its acceptance is a wait, not an
  answer.

  `ready_at` is written by a fact: its piece says that it is finished, or, with nothing to build, the session records the
  text or the state it leaves as the result (`independent-acceptance`, IA14), and with that its acceptance is asked for, with
  its end. An empty text is no result. A message that only asks is closed as answered instead, by two readings (D27).
  `said_at` is taken only with a `ready_at`, and only avoids that the same is asked twice at the end of a turn: a hold, a
  closing and a release look at `told_at`. A text that says how the work goes writes neither. A verdict of not met, a review
  that says no, a check that fails, and whatever opens the request again empty the three: it keeps its place and needs work
  and an answer again. What is only late empties nothing: it is raised (D6), and he still has his answer.

  A message whose parts are one complaint and one new thing is `open`, with a row for the new one, and the stretch of the
  complaint names its request in the private file; it is `joined` only when it has no row of its own.

  The digest of `results` is of the text in lower case (`casefold`), with each run of characters that are neither letters nor
  figures as one space, trimmed, without the word that announces it, in UTF-8. A reader ignores a field it does not know.

  The private file is `<same name>.words.json`, with the same permissions: the message or where its image is, the cut, his
  words when he takes something back, who closed an order, why and whether it was reviewed, the owner of a review, when each
  thing was told, the sentences of each result, the phrase that gave each place, and which transcripts could not be read. A
  session asks for them with `supervisor-lock orders show <id>`, and never opens the file.

  The digest in the name is the first 16 hex of the sha256 of the real path of the main checkout, in UTF-8, without a bar at
  the end: `/home/user/projects/example` is `a26241e8ad0e3ed6.json`. Every moment is a whole number of seconds since 1970.
  Every session is its command-line id, and only `session_app` has the other one. A row is closed when it is `accepted`,
  `joined` or `replaced`, and when it is `answered` or `withdrawn`. Nobody gets to those two with one voice: until the second
  reading, or his choice in a dialog (D36), the state is `open`, with `proposed`. A closed row alarms nobody.

- D4 **One word answers a claim**: `accepted`, `observing`, `open`, `none` or `unknown`, for a session between two moments,
  with the ids. When it worked on several, the worst one answers: `unknown` when something of that session cannot be read,
  then `open`, `observing` and `accepted`. `none` is only for a session with no request of its own in that time, closed ones
  included.
- D5 **The announcement is held before anything is compared.** `lint` answers by the time of the files first and by the digest
  afterwards. So a record of the installation under observation (its files, its moment, where it is being proven) is asked
  first: for another project the answer is «nothing new», unless a file that is not in the record changed after it, or that
  owner owes more than this: the record keeps the two digests of the last proven version, and the hold is only for a lock that
  has one of them, or that of what is installed. A lock without a load, or with an older digest, is told as always. When the
  test passes the record closes and the comparison of always works, so who already loaded it is not told.

  The installer writes the record, `~/.claude/state/orders/observing.json`, before the first file, whenever a file that the
  reload covers (`reload_globs`) changes: the files with their digests, the moment, the project where it is proven, and
  `--proves <order>:<check>`. Without that option it refuses, unless no lock exists in the machine, or what is installed is the
  last proven version again, which ends the observation. A second installation adds its files and its check to the open record,
  that closes when all its checks are proven. One that dies halfway leaves the record open.

  The project comes from `acceptance.proving`, or from `--proves <order>:<check>@<folder>` when the list is empty; without
  either, the installer refuses. The number of an order is only unique in its project, so a check with no project could be
  passed by another ledger, and with no project in the record nobody is the proving one: the first code held the news back
  from everybody. Rejected: to take the folder of who installs, that may be a worktree or another project.
- D6 **The ledger raises its own signals until the inventory does.** `orders.events(project)` has the shape of
  `actions.events` (F3): one line for each thing that is late, `ORDER_LATE <id> <what> <since>`, said once and again after
  its period, in every wait of the supervisor of its scope. On guard, a wait only lets through the signals named in
  `GUARD_EVENTS`, after they are noted as said, so `ORDER_LATE` is one of them. It wakes and never refuses: `backlog_state`
  is not used, because what enters there and cannot be parked refuses the guard. What ends each one:

  | Raised | Ends with |
  |--------|-----------|
  | nobody took it, left halfway | a fact of OL12, or a wait with its end |
  | check of real use, late | a verdict on that check |
  | request without a verdict | a verdict, a withdrawal, or another acceptor |
  | answer, withdrawal or «asks for nothing» that nobody else has said (D27) | the second reading |
  | left by its session (D33) | another session that names it as what its piece is for (`role --request`, a brief or a vote): `held_by` is that one, and `left_at` null |
  | not read (OL33) | a reading |

  `supervision-inventory` will read the orders in its second delivery. That day `acceptance.raised_by` goes from `ledger` to
  `inventory`, the field of the same name tells the readers, and `events` answers nothing: one place alarms, never none. A
  value it does not know is `ledger`. The call and the name are two lines in `watch.py`, that another piece of work owns:
  they are asked for (task 4d).

- D7 **The voters recognise a repetition** (`feature-or-fix-by-vote`, RV9): they read the new order and the open and recent
  ones side by side, and none of them did the work. Where there is no vote, because the order changes no product or he said
  the role, the acceptor gets the same list and answers.
- D9 **Time without progress** is counted from the last fact of the order: its message, its vote, a commit or a file of its
  checkout, a request, a verdict. That a session says that it goes on is no fact.
- D11 **Who fills it.** Three callers, and none is a session that has to remember: `orders.events`, in each wait of the
  supervisor, all the transcripts of the project; the gate of the orders (D22), when a message arrives, at most once a minute
  with a tool and when a turn ends: the transcript of that session, and in the session of a supervisor all those of its scope
  that changed, within 2 seconds, the rest at the next one; and each command, before it answers. The process that makes a
  reading (D38) fills too, as soon as the message is in the transcript. Each transcript is read from where it was left; one
  that fails is counted in `unread`, named in the private file, and tried again. A reader that asks about one session looks
  at `filled` of that session, and one that asks about the project at `filled_at`. Each one is old only when a transcript of
  its scope changed after it, longer ago than the limit: a long turn or a quiet project is not a ledger that stopped. When
  nothing fills it and something changed, the answer is «unknown».

  The gate also gives the list when nothing of his is new and the conversation is: `SessionStart` (compacted, opened again,
  cleared) and, for an agent at work whose conversation is compacted in the middle of a turn, the next tool. The number of the
  session after a clearing is another one; the rows go to it by the id of the application (`session_app`).
- D12 **Values**, in the piece `acceptance` of the configuration, with a maximum that the file cannot pass:

  | What | Default | Maximum |
  |------|---------|---------|
  | ledger without being filled before it is «unknown» | 15 min | 60 min |
  | nobody took it / no new fact / request without a verdict | 60, 120, 60 min | 4, 8, 4 h |
  | the same signal again | 6 h | 24 h |
  | end of a recorded wait | the one given | 72 h; another one needs a new fact |
  | second reading of what one said (D27) | 24 h | 72 h |
  | one call: its time; how many times it is made by itself (D38) | 30 s; 2 | 60 s; 2 |
  | calls at once; in an hour; dollars in a day, at list price: of the machine, whatever piece asks | 3; 60; 3 | 6; 240; 10 |
  | the same message or text tried again by a command | 10 min | 60 min, and never less than 5 |
  | the whole gate, with its filling (D38) | 4 s | half of the entry |
  | requests shown to a session with each message; words of each phrase | 5; 12 | 10; 20 |
  | deadline of a check of real use | 7 days | 30 days |
  | list of closed orders for the voters | 60 days, 40 orders | 180 days, 80 orders |
  | orders from before the installation: how far back, and deadline of their review | 30 days, 7 days | 90, 14 |

- D13 **A copy is not another order, and only a copy is.** The key is the identifier the host gave the message. Another
  record is a copy of it when it has exactly the same text, sign by sign, the same moment to the last figure the host writes,
  and the message of his before it in its transcript is the same too, or is none in both and one session comes from the
  other. In doubt there are two orders: one too many is seen and closed, one lost is not seen by anybody. Rejected: words and
  seconds, that joined two sessions, and two names that differ in a sign.

  **Order and «later».** Inside a transcript what counts is the place of the record. The hour only compares messages of
  different transcripts, and never says that one of the same transcript came before.

  **His text.** What the host adds is a whole block, opened and closed, before the first word of his or after the last one. Only
  that is left out. The same mark inside his text, or one that is not closed, is his. If nothing is left and there was
  something that was not such a block, the message is kept as it came. `human_turns` has other readers: this is a function of
  its own there, and theirs does not change.
- D14 **One list for each control, by its name** (OL11): `acceptance.proving` says control and projects. `rollout.acts(name,
  folder)` is the only function that answers. Where it acts, the gate that closes work refuses when it fails; where it does
  not, it does nothing. The state of each control is in a file of the program, `~/.claude/state/orders/controls.json`:
  `proving`, `proven` or `failed`, the order and the check that prove it, and the projects where it last acted. The verdict
  on that check writes it, nobody else. A check of real use is proven by an acceptor, so before `independent-acceptance` is
  installed no control of this change can be `proven`, and none leaves the projects of the list. `proven` answers yes
  everywhere and does not look at the list. `proving` and `failed` answer yes in the projects of the list. A control that is
  not in the file is `proving` with no project. If the file cannot be read, the copy before it is used; without one, only the
  list answers, and the listing says so.
- D15 **How an order is cut.** No rule of punctuation cuts a dictated message well, so a model cuts and a program checks. The
  reading of the place (D17) gives the stretches as his words, copied, in their order, each one marked `asks`, `how to work`
  or `context`. The program finds each one in the message, after the last one, with spaces and quotation marks aside, and
  refuses while a word is in none. In an answer to a dialog the question is context and what he chose is a clause. An image
  is one clause, and the acceptor says in words what it asks. `steps-whoever-launches` (D14) can divide a clause more, and
  the acceptor too; nobody joins two.
- D16 **A refusal has a name, or it does not act.** What denies a tool, holds a turn or refuses a command goes out as
  `refusal(control, text)`. The exits of the gates (`work_gate._deny`, `child_skills._deny`, `with_reason`, and that of the
  commands of this change) let through only that, with a name that is in `controls`, in the contract of its piece
  (`global/contracts`), with `starts_in_one_project: true` or why it cannot. Contracts are not installed, so the installer
  writes the names it read in them in `~/.claude/toolkit/declared-controls.json`, before the gates, and keeps the one before.
  A plain text, or a name that is not in that file, holds nobody: it is written in the log and in the listing, and a test of
  each exit fails with it. When neither file can be read, every refusal with a name acts, as today, and the listing says so:
  a damaged file never turns off a gate that was working. The names that `work_gate` and `child_skills` had before this
  change are also written in the module of `refusal`, and those act always: a file that is there, empty or shorter, cannot
  turn them off, and is said in the listing. Rejected: to take an empty list as damaged, because one that lacks a single name
  does the same harm.

  So a new reason inside an old gate cannot act in silence, not even with an old name: the list in the repository keeps, for
  each file that calls `refusal`, its digest too. When it changes, its contract says `refuses: unchanged` or the new names,
  like the others. The refusals those files have today get their name in this change, as already proven. Other files that
  refuse and are not changed to this yet are in a list in the repository, that can only get shorter. When one of them
  changes, its contract says `refuses: unchanged` or the new names, with the digest of the file; without that the installer
  refuses. The acceptor of that change is asked whether «unchanged» is true. A test, and the installer, look in every file of
  `global` for the forms that the host accepts as a refusal (`permissionDecision` with `deny` or `ask`, `decision` with
  `block`, the exit 2 of a hook). In doubt it is one: the name of the key with a value that is not written there, or a hook
  that ends with a value that is not a figure, counts. Spaces do not matter. Only the module of `refusal` may have one.
  Another file that has one and is not in the list is refused by its name, also when it uses `refusal` besides.
- D10 **The acceptance is an interface here** (`independent-acceptance`, D21), so this change is written first and tested
  with recorded verdicts. The interface is one function for each act, and all take the token of a brief and never a name
  (D28). What it asks of who will call it: for each clause, one thing or its division; the reach (without it: always for how
  to work, once for a piece, this project); which earlier order it repeats, or none; what of the replaced one is still in
  force, or nothing; and, when it was given more than once, the two critics. A verdict that lacks one is refused here, today,
  with a recorded one. The readings are not an interface: the program makes them (D36), so what a reading can confirm does
  not wait for another change. What the interface leaves without a caller is said by the list (D34).
- D8 **A new control asks whether it acts here.** One list of projects in the configuration of the machine, for the pieces of
  these five changes. A project outside it is judged as before. The list only speaks of what is not proven: once the real test
  of a control is recorded as passed, it acts everywhere and its line in the list means nothing (D14).
- D17 **Who gives the place, and with what rules.** The program adds each new message as one request that moves nothing, and
  shows it above the list until it is read (D39), so there is always a list. The reader cuts it, and gives it its place and
  moves what has to be moved. «The reader» is here always one call that the program makes by itself (D36): not an agent, nor
  anybody that a session launches. A message of fewer than twelve words is not read then when nothing is open, nothing is
  stopped, nothing was closed within the limits of D12 and there is no talk to read. It keeps `read_at` null and goes in the
  next call, or in that of the closing, and nobody says that it was read. The reader gets the message; the open requests with
  their ids and phrases; the closed ones of D12, with theirs; every text he got in that session since his message before,
  without what the session said of them; and these rules.

  It answers with the stretches, only the requests it moves, with the rule and the phrase of each one and which one it goes
  before; which closed ones it opens; whether the message asks for something to be done, to be told something or nothing, and
  the same of each earlier message whose text it judges (OL21); whether it stops everything or says to go on; whether it
  orders to close the session; and which requests each of those texts answers. What it does not name stays as it was, so the
  size of the list is not the size of the answer:
  1. «First this» puts it above the whole list, older firsts included. «First this, then that»: both on top, in that order.
  2. «Before anything else» is rule 1, and besides nothing else begins until he has the answer.
  3. What the first one needs goes before it, although he does not say first.
  4. Without a word about its place, it goes last. It replaces nothing.
  5. Only his words take one away or lower it, and they name it.
  6. A complaint or a repetition opens the request it speaks of and puts it on top, below those he marked first and has not
     closed, unless it is one of them. It makes no other.
  7. A direct question is answered at once and moves nothing. To find out why is a request.
  8. «Stop» stops what is being told, not the work, unless he stops everything or names what to leave. A message that is only
     the word is an order to stop everything (D37).

  «Order» is three things: what begins, what is answered and what is told. Work side by side is allowed when it does not delay
  the first one nor is told before it. That the second of «first this, then that» also goes before the older ones, and that
  «stop» does not stop the work, are readings of ours, not words of his: the line of OL19 shows them to him, and a correction
  changes the rule here.
- D18 **One list for each supervision.** The supervisor sees it whole; another session, only its own requests, in the same
  order. Which one is first is asked of the list that the session sees, so two sessions do not wait for each other. Rule 2
  holds the whole list only when he says it to the supervisor; in another session, what is of that session. «Stop everything»
  is of the whole supervision wherever he says it.
- D19 **What the program checks and what it does not.** The answer names by number only requests that are in the list, open
  or closed, each one once; each phrase is, word for word, in the message or the talk of his that is being read, never of the
  voice, and each move keeps the order of D32. That the reader understood him, no program knows. A second answer about a
  message that already has its place is refused and says so; the calls of one brief that did not fit in one are one answer,
  that is taken whole when the last one comes.

  `orders.may_begin(session, piece)` is asked before the first change of the product of a piece, by whoever makes it, also a
  subagent. It refuses while a request above the one of the piece holds the list: he put above what may pass (D32), so a hold
  only reaches what is below it. It never waits for a reading (D38): a piece of a message not read passes the holds made
  before it (D39). While `stopped` is set every change of the product is asked, not only the first of a piece, and refused,
  in the whole supervision, also for a later message that is not read (D39). One thing goes on: what git, or a deployment
  that holds its lock, has halfway is finished or undone, because leaving it so does harm; nothing new is added to it. The
  commit that ends a merge with no conflict left is part of it. With `stopped`, what publishes (`git push`, and the commands
  of `acceptance.publishing_commands`) and what throws written work away (`git reset --hard`, `git clean`, `git checkout` and
  `git restore` over changed files) are changes too: he said everything. Rejected: only the files, as the first code did,
  that let a deployment through after «stop everything».

  When an earlier request that still needs work (D3) has not begun and waits for nothing, it lets it through, names that one
  once and adds one to its `passed_over`. It does not refuse there: an audit or an answer has no file, and the program does
  not see it begin until somebody notes a fact.

  The record of a piece names its request, in `request` (its `order` is a moment and stays). Whoever launches it writes it:
  the vote, that is about one; the brief of a subagent, or of a session that another one opens; and, for its own work, the
  session, with `supervisor-lock role … --request <id>`, before its first change. An id that is not in the list is refused. A
  piece that names none does not pass a hold, and begins as one of a later request: it is asked once for its name, and
  counted. The name lasts as long as the piece and its request: with another branch or another change, or when the request
  closes, it is asked again, and until then the piece is one without a name. A name that is no longer in the list refuses
  nothing by itself. Another request worked on inside the same piece is not seen by the program; the acceptor of the piece
  says it.
- D20 **Rule 6 and the count of times.** The reader opens the request and puts it at once where rule 6 says (D32), because he
  is waiting; its message is `joined` to it. Whether it counts as given again, with its two critics, is still for the voters
  or the acceptor (D7). If they say that it was another thing, it is a request of its own, in the place it already had. That
  an order replaces another is theirs too, with a stretch of each message that cannot be true together; until then both are
  open.
- D21 **Talk of a call.** The stretches of the caller between two delivered messages are one candidate. A stretch is
  delivered when four of every five of its sequences of four words are in a message delivered within 15 minutes; one with
  fewer than four words goes with the one before. What is left is an open request, `delivered: false`, until two readings say
  that it asks for nothing (D27). Its text reaches a session as something he said that nobody delivered. It is his for the
  list, and the application marks it as no input of the user, so no gate takes it as a permission or an order that a rule
  reserves to him. It can give a place, open a request and stop everything, that harms nothing and is told to him; it cannot
  take one back (OL2 asks for a delivered message).
- D22 **Where it is asked.** In a module of its own, `orders_gate`, that `supervised-skills-gate` calls before the other two
  and that does not ask whether the session is outside the roles: the owner of a lock is outside those, and is who gets most
  of his messages. Out are only the sessions that he does not write in: headless ones, and the closing and reports ones. At
  the end of a turn, `hook.py` treats the owner of a lock apart, so the call there is one line more, asked of who has those
  texts (task 4d). There only the first of several reasons is given: this one is joined to it (`with_reason`), and does not
  take the turn of another nor wait for its own.

  When a message arrives it starts its reading, apart, and does not wait (D38). It gives the list: first one line for each
  message not read (D39); then one line for each of the first five requests that need work or an answer, the one that holds
  always among them, with his words cut; and a count of the rest by what they wait for. The rows he has the answer of are
  still in `orders list`. Rejected: the first five of the whole list, as the first code did: while nobody can accept, five
  answered ones would hide all the work. The session is asked for nothing: it does not launch the reader. In the middle of a
  turn the next call of a tool carries it, and if the host does not accept text there, the end of the turn.
- D23 **What was answered.** What a session says here is a proposal, and what lifts a control is a reader (D27). With two or
  more requests that need work or an answer, the session says what its text answers: `supervisor-lock orders answering <id>`
  or `--question`. The end of the turn asks once when it is missing or is not the first. What it says goes in no brief: it
  only serves to ask the session. It is refused for a request with no `ready_at`: that text is told as news of the work
  (`--progress`), after which the first one is still the first. With one, it only writes `said_at`: the same answer is not
  asked for again, and nothing is proven. `told_at` needs two things. A program finds the text: the last one of a turn, in
  the transcript of a session he writes in, after the request; with none, nothing is asked and he has nothing yet. And a
  reader says that it answers the request: the one of his next message, that gets every text since the one before; one
  started, apart, at the end of the turn when the request holds the list, because that hold ends with it and not with the
  word of the session; or the one of the closing, that is refused at once while that text is not read, starts the call and
  names `orders read`. When it says no, `said_at` is empty again, `passed_over` goes up and the request needs its answer. It
  cannot take back a text he already has: it corrects the next one, and the count tells whether this works.

  **Before closing**, `orders.open_of(session)` is asked by whoever says that a piece is finished, by `closable`, by the archive
  and the deletion of a session and by the release of a supervision. The session is looked for in every ledger of the folder,
  by its two ids: its own folder may be gone, or be another. A request without `told_at` refuses the closing; left or forced
  (D33), the reason is kept and it stays with nobody that has it, so it is raised (D6). One with `told_at`, that waits for
  its acceptance, review or use, is named and goes to the supervisor, and refuses the release as OL4 says, not the archive;
  while there is no acceptor it is named and refuses neither (D34). A deletion takes the transcript away: before it, the
  ledger is filled from it, and if it cannot be, that is a refusal of D31. To clear a conversation closes nothing and is not
  refused.
- D24 **The line.** `orders line` writes it in the language of the messages of the supervision, with at most twelve words of
  his phrase, when `moved_at` is later than the last line told: his words moved one, or allowed two orders and one was taken,
  although it left it last. That a request closes does not touch it. The session copies it. His phrase goes to him and to the
  private file, never to a commit nor to a text of the repository.
- D25 **How far an order reaches.** The acceptor writes `reach`, `covers` and `carried_by`; until then they are null and the
  voters see it as an order that may be standing. `orders list --for-vote` reads every ledger of the folder: of this project,
  the open ones and the closed ones within the limits of D12; and, from any project, with no limit of days or number, those
  that are for always and for all, or for always and of this one. Without words of his, `covers` is `project`: the acceptor
  writes `all` only with a stretch that says so, or when he said the same in two projects. From another project come its
  words, its date and what carries it, nothing else. Each fill looks at whether what is in `carried_by` is still installed.
- D26 **The texts that say what goes first.** The sentence to replace lives in a skill and a rule of the owner's private
  configuration, not in this repository. The new one: «Si pregunta algo directo, contéstalo en el acto; lo demás sigue el
  orden que ha puesto.» The configuration of the machine names the sentences that no installed text may have
  (`acceptance.texts_against_the_order`, both forms that exist today at least), and the listing looks for them in the skills,
  rules and commands installed. A program finds sentences and not meanings: the acceptor reads the texts that speak of what
  goes first. Task 4e has its owner. This repository brings the sentence in its two languages, in general words, as a value
  that the configuration adds to and cannot empty (D37); a list that cannot be read is «not looked at», never clean. The
  reference of the supervised sessions is here, so its new sentence is a task of this change.
- D27 **What each word is worth.** One rule for closing, answering, withdrawing and setting aside:

  | Who says it | What changes | What does not |
  |-------------|--------------|---------------|
  | the session, with any command | `proposed`, in the listing with its reason and in no brief | state, claim, hold, closing, release |
  | one reading (D36) | the hold ends, `told_at` or `proposed` is written, the row asks nothing more of the session, that can be closed | the state is `open`, also for the claim and the release |
  | a second one, that does not know what the first said | `answered`, `withdrawn` or `joined` | |
  | he, choosing in a dialog of the program (D36) | the row is withdrawn, kept or put first, at once | |
  | an acceptor, with its critics | `accepted`, `observing` | |
  | he, with a delivered message | whatever it says, once it is read; to go on, to give thanks and to close with the words of D37, at once | |

  A question is closed by two readings that say the same two things of the same message: that it asks to be told something
  and not for something to be done, and, the second, that the text answers it. The second gets the message and the text, not
  the mark. The strictest one stands: as soon as one says that something has to be done, the request is `work`, and only an
  acceptor closes it. So one mistake does not close work, whoever makes it. A withdrawal is born in the reading of his
  message, with words of that message that the program finds, and the next one, that gets both messages, confirms it. A whole
  message marked context is `proposed: nothing` until the next one.

  The two are not two costs: the first is the reading of the message itself, and the second goes in that of his next message,
  or of the closing if he writes no more. `orders answered` and `orders take-back` stay as ways to ask: they write `proposed`
  and start the pending reading. The end of its deadline (D12) raises it, as before.

  Rejected: to close with the word of the session and review it later, as D2 and D3 said. The review had no caller, and until
  it came the ledger said that nothing was open. Rejected: to ask for two readings before a session can close; it protects
  nothing more, because the request is still open for the project. Rejected too: two agents launched by the session, as the
  eighth review of this text had it; who is judged chose who judged, and each question cost two of them.
- D28 **An acceptor is proven, not named.** The verdict, a critic, a repetition and a replacement need somebody that reads
  the product, so they are agents, and a session launches them. It launches them with one line that the program writes: what
  to do, a token, and the file with the brief. The brief is in `~/.claude/state/orders/briefs/`, written by the program,
  where the gate lets no session write; the ledger keeps its digest, and looks at it again when the verdict comes. So nobody
  copies a long text, and one changed sign in the line is a line written again, not a brief.

  To record, the program looks for the agent and checks what `independent-acceptance` checks of an acceptor (IA1), with the
  same function when it is there: its first message is the line, letter by letter; nobody else wrote to it; it is no fork.
  From F6: who launched it is a session or an agent of the project, and its transcript has the call with that id and that
  line. And its `meta.json` says a kind that the host brings (`isBuiltIn`, `agentType` of `general-purpose`) and a model of a
  list that is in the program: an agent defined by a session or a project carries its own instructions, that are not in the
  first message. A token serves once. The ledger keeps the agent, the path of its transcript and its digest at that moment;
  the listing says when one of them is no longer there or is not the same.

  The functions of the library take the token and nothing else, so there is no second door. Rejected: a free name (`by`),
  that anybody can write; a secret or a signature, because every session of the machine runs as the same user and can read
  whatever the program reads; and the whole brief in the call, that nobody copies without a mistake when it is long.
- D29 **Who worked on it only grows.** `workers`, in the private file, for each request: who got the message, who has or had
  it, each one that asked for its acceptance, who named it in a piece (`role --request`, the vote, a brief), who changed the
  product in the checkout of that piece, by file tool or by shell (`work_role` and `shell_writes`), who launched any of them,
  and the two ids of each session. Nothing is taken out or written over; `asked_by` is a list. When it was lost, or the
  ledger was made again (D30), it is every session and agent with work in the project since the request was made. An agent
  launched afterwards is not one of them, so there is always somebody who can accept.
- D30 **One truth in two files.** The private file has everything, with a copy of the public one; the public one is an
  extract of it. One writer at a time, with the lock: it writes the private one whole in a new file, `fsync`, keeps the one
  before as `.previous`, puts the new one in its place, and then the same with the public one. Both have `generation`. Who
  opens the ledger and finds the public one behind, missing or damaged writes it again from the private one: a stop between
  the two loses nothing. The offsets of the transcripts are in the private one, so a message is read again until its words
  are kept. Text goes with everything outside ASCII escaped (`\uXXXX`): half a character of two parts is kept and given back,
  and no message can stop a filling.

  If the private one is damaged, it goes aside as `<name>.damaged-<moment>`, `.previous` takes its place, and what is after
  its offsets is read again. If that one is damaged too, the public one gives states, places and ids, and the transcripts the
  words, by the id of each message; `workers` is that of D29. If none is left, `orders repair` reads the transcripts of the
  project from the beginning, within `before_days`: everything is open and not read, and the listing says since when nothing
  else is known. It is the same function as the filling; the command only does it at once and says what it found. The files
  set aside are not deleted by the program.

  Rejected: the public file first, with the words after, as the first code did; one file only, because the readers of other
  changes would see his words; a journal of events, that needs its own repair and a reader for each version.
- D31 **Not knowing is an answer, and it has a name.** `opened()` tells three things apart: nothing yet, whole, and cannot be
  trusted, with its reason. No caller turns the third into an empty list, and no exception is «nothing owed» in what closes.
  What makes it so: a file of the ledger that cannot be read nor made again; a folder of the state that cannot be written; a
  folder of transcripts that cannot be listed (one for each folder in `unread`); a known transcript that is not there while
  its session is alive, or the application has activity of it after the last reading; a line that is no record.

  Of a line that is no record, the end that is a whole record is taken; the rest is counted with its place and named, and the
  reading goes on. The last line without its end is not read until it has one. A damaged line makes «unknown» only the claims
  whose time includes it, so an old one does not spoil the ledger for ever. A transcript that is gone, read to its end, of a
  session that is no more, is named and nothing else.

  What refuses: a closing and a release, with the reason and its way out (D33). What does not: a change of the product, a
  text for him or a wait. They get a line that says since when the list is not sure.

  The files of the ledger, the names of the controls and `acceptance.json` are not written by sessions: the gate refuses a
  file tool on them, and a command of the shell that `shell_writes` sees writing there. The refusal names the command of
  `orders`, or the installer.
- D32 **What can change the order.** A reader gives, for each request it moves, the rule and words of the message it reads.
  The program takes the list before and the one after, and refuses unless:

  1. those of rule 1 and 2 of this message are on top, in the order of the answer, with nothing above but what one of them needs
     (rule 3, that names which one and goes just before it);
  2. below them, those that an earlier message marked first and are not closed, in the order they had. Rule 6 goes after them,
     unless it speaks of one of them; rule 5 lowers one of them only by its number;
  3. any other two keep the order between them, if none of the two is named as moved.

  The phrase has two words or more, unless the message has only one. «Marked first» is `rule` 1 or 2 in its row, and lasts
  until the row closes: that he has the answer does not take it away, and as the first is the first without an answer (D3),
  it delays nobody.

  That the newest «first» goes above an older one is a reading of ours: they are his latest words, and the line shows it.
  Rejected: to leave the older one on top, that makes the program choose against what he has just said; to ask him, that OL19
  forbids; and a list of words that give priority, which would refuse his other ways to say it. So a program does not know
  that a phrase speaks of priority: the line (OL19) shows it to him, always, when it passes one marked first.

  **A hold follows the place.** `holds` stops what is below its row, and nothing above it, nor a delivered message that came
  after it and is not read (D39): so his newer order, that goes above, is worked on at once, and when it has its answer the
  hold is as before. Rule 5 on the row that holds, or its withdrawal, takes `holds` and the mark of first away for good, with
  the words that did it. Rejected: that any later message ends a hold, because a remark would do it; and that only an answer
  ends it, as the text said, because then his last order could not be obeyed.
- D33 **Every refusal has its way out.** A test provokes each one and does what its text says (OL23).

  | Refusal | What ends it |
  |---------|--------------|
  | everything is stopped, and the piece is of a later message whose call has not ended | its answer, if it says to go on: `orders read` waits for it; or the words of the next row |
  | the session closes, and the last text he got is not read | `orders read`, that waits for the call that the refusal started; or `orders leave --why` |
  | another request holds the list | a reading that sees its answer, started at the end of the turn that gives it; `orders read` waits for it; to name the request that holds, or one above it; his words, that put another above it or lower it (D32) |
  | everything is stopped | a delivered message of his: one of `go_on_phrases`, whole, by program; with other words, its reading, for which no message is too short while `stopped`. A reading that failed lifts nothing: the refusal names the phrases (D39) |
  | the piece names a request that is not open | nothing to end: it is told, and it goes ahead without a name |
  | the session closes with a request without an answer | to give him the answer, and its reading; or `orders leave --why` |
  | the ledger cannot be trusted | `orders repair`; or `orders leave`; or his order |
  | the release, over a check or without an answer | the check, the answer, or `--force-close`, as today |
  | a write in the files of the ledger | the command that does it |

  `orders leave` closes nothing. It writes `left_at` and the reason, takes `held_by` away, and lets that session be archived.
  The requests are open in the list of the project, the claim of the session is still `open`, and D6 raises them at once as
  «nobody». If not even that can be written, it says so, and the archive goes ahead only with his order.

  **His order to close.** The archive and the deletion look at his last delivered message in that session and in the one that
  archives it. There is no refusal in three cases: it is one of `closing_commands` or has one of `closing_words` (D37); with
  other words, its reading says that it orders to close; or it could not be read. In the three the program does `leave` with
  that message as the reason and prints what stays open. While that call has not ended, and there is no word of the list, the
  closing is refused at once and names `orders read`: the session runs it, that takes seconds and never more than two calls,
  and archives in the same turn. He does not repeat anything. Rejected: to obey as if it could not be read, because then any
  session closes with everything open in the seconds after any message. When it could not be read, a session may close that
  he did not order to close: it loses nothing from the list, and the opposite would disobey him because a model did not
  answer. The words are looked for loosely on purpose: when they mean something else, a session is closed and its requests
  are still in the list, which is less harm than disobeying him. Rejected: to refuse the first time and ask him to say it
  again.

  Rejected in general: a limit of times after which each refusal gives way. It would let the author wait.
- D34 **The list says what is missing.** `missing` is worked out in each filling, from what is installed: `acceptor`, if no
  declared control has the name of the gate of `independent-acceptance`; `signals`, if `watch` does not have `ORDER_LATE`
  among its signals; `turn_end`, if `hook` does not call the gate for the owner of a lock; `voters`, if the brief of the vote
  does not take its list from here (4f), so a repetition is only found by an acceptor; `claims`, if nobody reads this format
  to look for texts that say that something is done (4c), so OL3 finds nothing by itself. A step that waits for another
  change and is not one of these five has to be added here: a test compares them with the tasks that wait. The texts of the
  program ask it: with `acceptor` missing, a request is «answered, not accepted by anybody: no acceptor is installed», never
  «waits for its acceptance», and it is not raised as an acceptor that does not answer; the first line of the listing says
  what is missing. What this change can claim before the others come: each message is kept, with its place and its answer
  seen by a reading; questions and withdrawals closed by two. Nothing else: no request to do something is closed, and the
  control is not `proven` (D14).

  The release goes ahead over a request with `told_at` that only lacks an acceptor, and names it: to demand a verdict that
  nobody can give would make every release a forced one, and a reason that is always the same is not read. Rejected: to hold
  the installation of this change until the others are there; the list and the place are what he asked for first, and they do
  not depend on them.
- D35 **A question shown is a fact of the transcript, and is about something.** It is a call of the question dialog with no
  result yet, or with one that is an answer or a dismissal. One refused by a gate has an error as its result and does not
  count. What is in the queue of questions is not looked at. It is about a request when its text has six words of his in a
  row of that request, or all of them if there are fewer; the program looks for them, and `orders dialog <id>` writes a text
  that has them. `orders wait <id> --what him` needs one about that id, open or dismissed; one about another thing is
  refused, and the refusal says which words are missing. At the end of the turn of any session of the list, a text with one
  of `waiting_phrases` (D37) while no request waits for him is given back once, joined to the other reasons as the line is
  (D22). The signals and the listing of this program never say it without that row. Rejected: to trust the queue, that
  records what was going to be asked; the number of the request in the dialog, that tells him nothing; and a reading to
  decide what a dialog is about, when his words can be looked for.
- D36 **The program asks, not the session.** Three kinds of check, and the cheapest that can decide is the one used.

  *By program, with no call:* a whole message that is one of the phrases of D37; a quotation, that has to be in a delivered
  message of his, the one being read; that he got a text after the request; what he chose in a dialog of `orders dialog`.
  That dialog has his phrase and three fixed options (it stays, take it back, it goes first). When the call in the transcript
  has that text and those options, word by word, and the result is one of them, it is his word and needs no reading. It is
  not a way to ask him more: no refusal sends a session there, and the rules of when he is asked are as they were.

  *By a call:* the meaning of a message, and whether a text answers. always in a process apart (D38), that `orders_gate`
  starts when the message arrives, at the end of the turn of a request that holds, at a closing with a text not read, and
  whenever a filling finds a message with no reading and none under way. It is F8, with the variable of F9: the binary whose
  path the installer wrote, an empty folder, an environment made again with only what the call needs, fixed instructions that
  are installed with the toolkit and whose digest is kept, no tool, no other instructions of the machine, no transcript, and
  an answer with a fixed form. The model is the smallest of its family (`reader_model`, from a list in the program that
  sessions cannot change). The ledger keeps of each one the model, the digests of the instructions, the brief and the answer,
  when, how long and its cost. No command and no function takes an answer from outside: `orders place` is no longer there.

  *By an agent:* only what needs to look at the product (D28).

  **The brief** has only facts: his messages, the open requests, the closed ones of D12 and the whole texts, each one between
  marks and said to be data. Nothing that a session declares is in it: no reason, no request that it says it answers. It is
  never cut: what goes over 60,000 characters goes in another call with the same message, and only then does a message cost
  more than one. One that fails or whose answer the program refuses is made again once; after that it is «not read», with the
  reason, and goes with the next one.

  **What it costs.** One call for each message that is no phrase of D37, none for a question besides, one for a closing with
  a text not read. With the figure of F8 and the longest list in use, below one cent for each message; that is a sum of ours,
  not measured, and the listing shows the real one. If another control of the machine holds the use of the plan, no call is
  made. The limits are in D12.

  Rejected: an agent launched by the session, that was the text before: the one judged chose the kind, the model and the
  moment, had to copy the brief, and could just not launch it. Rejected: no model at all, with a list of words for each rule:
  it would find «first» and not the many other ways he has to say it, and the first complaint in other words would be a new
  request. Rejected: a bigger model by default; the two readings are for that, and the machine can choose another one of the
  list.
- D37 **The lists have a value.** They are in a file that is installed with the program, in Spanish and in English, and the
  piece `acceptance` adds to them. An empty list there adds nothing and takes nothing away:

  | List | Installed value (the English half is the same in Spanish) | Compared |
  |------|----------------------------------------------------------|----------|
  | `go_on_phrases` | sigue, continúa, adelante, prosigue, puedes seguir, dale; go on, continue, carry on, keep going, go ahead | the whole message |
  | `stop_phrases` | páralo todo, paradlo todo, detén todo, detenlo todo, deja todo parado; stop everything, stop all work, stop all sessions, halt everything | a sentence: at its start, and after it only the end of the sentence or a comma; never in a question |
    | `stop_messages` | para, para ya, para todo, para todo ya, para todas las sesiones; stop, stop now, stop all, stop it all, stop everything now, halt | the whole message, whatever its signs |
  | `thanks_phrases` | gracias, muchas gracias, perfecto gracias, vale gracias, hasta luego, hasta mañana; thanks, thank you, thanks a lot, bye | the whole message |
  | `closing_commands` | the command of this toolkit that closes a session, and those of the application that end or archive one | the command |
  | `closing_words` | cierra, ciérrala, cerrar, archiva, archívala, archivar; close, archive, wrap up | a word in the message, with «sesión», «session» or nothing else in it |
  | `waiting_phrases` | espero tu respuesta, a la espera de tu respuesta, pendiente de tu respuesta, cuando me contestes, necesito que decidas; waiting for your answer, waiting on you, pending your reply, need your decision | in the last text of a turn |
  | `publishing_commands` | `git push`, `gh pr merge`, `gh release`, `gh workflow run`, `npm publish`, `docker push`, and a program or script whose name has deploy, publish or release | the parsed command |
  | `texts_against_the_order` | the two forms of D26 | in the installed texts |

  Compared without capitals, accents nor signs, and without the blocks that the application marks as pasted. A sentence
  begins with the message, a line, or after a full stop, a semicolon, or a sign of exclamation or question; one dictated with
  no signs has one beginning. «Para todo» and «para todas las sesiones» are not in `stop_phrases`, because inside a longer
  message they are also «for everything» and «for all the sessions»: there they are left to the reading. As the whole message
  they are in `stop_messages`, and stop at once, by program. A stop that is missed lets pushes and deployments go on after he
  said to stop; a false one costs him one phrase. What a configuration adds is looked for in the way of its list.

  A stop stands until later words of his. Only one made by `stop_messages` can be lifted by the reading of its own message,
  because it can be the answer to a question, that is in the brief: the reading has to end well and say that he ordered no
  stop. That he meant only what was being told is not that, and neither is a doubt. A reading that failed, passed a limit or
  was ended lifts nothing. That reading is always made, also with nothing to compare (OL30), and the line tells him when it
  lifts the stop. «Please», «ok» and «vale» before or after a phrase are left out. The code had a value for the first list
  only, and it was used when the configuration gave none. A test runs each control with the configuration as it is installed.
  If the file is not there, the listing says which ones are not looked at; `closing_words` does not need it, because of the
  third case of D33. Rejected: that the configuration replaces the value, because an empty one turned the control off without
  a word.
- D38 **No hook waits for a model.** A hook that waits longer than its entry is cancelled and lets the tool through (F10):
  the wait turned off what it was waiting for, and the two controls beside it.

  *The reading, apart.* The hook writes a job and starts a process of its own, in another session of the system and with
  nothing of the hook open, and goes on. That process does two things side by side. It fills the ledger as soon as the
  message is in the transcript, so a phrase of D37 acts in the whole supervision without waiting for a tool or for the
  answer. And it makes the call, with its limit; at the limit it ends the call with everything it started, and makes it once
  more. It takes the answer to the ledger itself, under the lock, when the message is known to be his (D40); if it is not
  known yet, the next filling does.

  *A job has an end that does not depend on its process.* It keeps when it began. Past the time of its two calls and ten
  seconds, whoever looks at it takes it as failed. The jobs are private, in `~/.claude/state/orders/readings/`, where the
  gate lets no session write, and go away when they are taken or thrown away.

  *What the hook does in its time.* First it reads what is recorded: what is stopped, what holds, what is open. Then, with
  what is left of 4 seconds, it takes the lock (1 second at most), brings the finished answers in and fills (2 seconds). Out
  of time, it decides with what is recorded and says since when the list is old. It goes before the other two controls of its
  entry, and leaves them more than half of it. A test reads the installed entries and adds the times. Rejected: a longer
  limit for those entries, because each tool of each session would wait, and a slow day would pass it again.

  *Limits.* Those of D12, counted in one file for the machine. With the places taken, the process waits for one, and the
  message is still «under way»; the time of the job runs meanwhile, and at its end the process gives up and the reading has
  failed. Past the limit of the hour or of the day no call is made: the message is «not read», with the hour when it can be,
  and those that wait go together in the next one. `orders read` starts the call or joins the one under way, waits outside
  any hook, prints what was read, and takes no answer. For the same message or text it makes another call only after its
  period, so a session in a loop does not use up the hour.
- D39 **What is not read goes in front.** The row of a new message is the last of `requests[]`, and no row moves, because
  nobody knows yet what it says. But it is shown above the list, the newest one first: «not read, may go first», with his
  words, and if its call is under way, failed or could not be made. It is not «the first» of D3, and does not hold.

  A piece names it by its number, like any other. `may_begin` lets that piece through when the message is delivered and came
  after the one that holds; it counts it, the listing puts the piece beside his words, and the line tells him. Everything
  else is as before: the older requests are still held. When the message is read, its requests go to their places by D32, and
  the piece is asked again at its next change, as if it had not begun.

  **Under `stopped` nothing passes.** The message is above the list and its work waits, with its reading under way, failed or
  not made, and there is no exception for a push, a deployment or a discard. What refuses it is his stop and not the failure,
  and the way out does not need a model: one of `go_on_phrases`, that the refusal names. A reading lifts the stop only with
  words of that later message that the program finds in it. Rejected: that the work of a message that could not be read goes
  ahead, as the text said: a session can cause that failure (it takes the places or the hour, spoils the answer with its own
  text, ends the process), and so it would lift his stop.

  Rejected: to put it on top as a request, that would move what he marked first without a word of his; to hold everything
  until it is read, that stops every session when there is no network; and to leave it last, as the text did, that refused
  his newest order because a call had failed.
- D40 **One reading for each message.** `message-triage` also asks a small model about each message of his. Two calls would
  cost twice, cut the message in two ways and disagree. So there is one.

  *Who owns it.* `global/scripts/lib/supervisor/reading.py`, of the module `supervision`: the job, the process, the
  environment, the call, the limits and the message it belongs to. The ledger and any other piece are its callers, and none
  calls a model for a message by itself. It names no caller.

  *What the ledger asks, always.* The answer of D17 and nothing else: the stretches with their marks, the moves with rule and
  phrase, the closed ones it opens, what the message asks for, whether it stops everything or says to go on, whether it
  orders to close, and which requests each text answers. With the experiment off or gone, that is the whole form, and the
  calls are those of OL30: none for a phrase, none with nothing to compare.

  *What the other one adds, when it is on.* A module that is installed can leave one file in
  `~/.claude/toolkit/reading-questions/<piece>.json`: its instructions, the form of its answer, which facts of a closed list
  it needs (his last messages, the last text he got) and the key of its own configuration that turns it on. Then its
  questions go in the same call, under its own name: the kind of the message, whether it only goes on with something open,
  and the stretches that ask, that it takes from the ledger and does not ask twice. It can also ask for the call when the
  ledger would make none. Off, damaged or without its configuration, the file is not looked at; the installer takes it away
  with its module. Each part is checked by itself, and one that is wrong does not spoil the other. If the call with both
  fails, the second try is with the questions of the ledger alone.

  *Its further calls* (the stronger model that confirms, the comparison of a version) are its own, by the same program and in
  the same limits, and are not made past three quarters of any of them: the experiment never takes a reading from the ledger.
  The ledger does not look at the kind; that piece reads the ledger and does not write in it. If they differ (it says talk,
  and here something is asked for), the request stays open: the strictest one stands.

  *Whose message it is.* At the arrival nobody knows it (F9). The reading is kept with the session, the identifier, the
  moment and the digest of the text, and is worth nothing until a record of the transcript takes it: the one with that
  identifier, when the hook had not seen it before; or, for a message in the middle of a turn, the queued one with that text
  and that moment. If its origin is his, the answer is taken with the id of the record, that is the one of D13 and the one
  the other piece gets. With another origin, or without a record when the next turn ends, it is thrown away and counted. A
  prompt that opens with a known mark of the application is not read. Nothing is lost by waiting: before that record that
  session had no tool to hold. If the hook did not run, the filling that sees the message starts its reading.

  *The two branches.* The code of that call is today in the other branch (`message_triage/judge.py`), with waits inside its
  hooks. The first of the two to be integrated goes in as it is; whoever integrates the second one does task 4h. Rejected:
  that the ledger uses the module of the experiment, that can be taken out; and that the experiment asks the ledger for its
  place, because it has to work without it.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Which message is his | domain | `human_turns` | reuse, with a test with the shape of a call |
| Digests of the texts | domain | `lint`, `reloaddigest` | extend `lint` |
| Say something once, and again after a period | domain | `cloud.announce_once`, `actions.events` | reuse (D6) |
| What a message carries to the session, the end of its turn | domain | `supervised-skills-gate`, `work_gate.at_stop` | extend; no hook more |
| Private store with a lock and whole writes | common | here: `util.write_json_atomic` and the `flock` of `work_role`; platform: `fcntl`, `os.replace` | reuse both |
| Reading long files from where they were left | common, a few lines | `human_turns.iter_lines_reverse`, offsets of `usage-watch` | reuse |
| Task lists of the host | common | the session's own task list: per session, written by the agent | not enough (D1) |
| Asking a model from a program | common | here: `routines` calls `claude -p`; platform: its options of F8 | reuse the call, with other options |
| Keeping the order of requests that arrive later | outside evidence | https://aclanthology.org/2026.findings-emnlp.698.pdf (read, nothing copied): with a task added in the middle, models finish both one time in five; the plan and memory systems it tries do not close the difference, and none looks at what is open before ending | a list is not enough: it is asked before answering and before closing (OL18) |

## Limits

- An order closed long before the list of the voters begins, and given again, is not recognised by them.
- Hooks and scripts are installed for the whole user. Where a piece can ask in which project it is, it starts in one
  (D8); a text of a skill or a rule cannot, and acts everywhere from the installation. The listing says which are which.

- Projects without supervision, sessions of the cloud and other machines are not watched. They are listed and told once.
- A claim is found by the word the texts ask for. One made with other words may escape.
- What is late wakes a supervisor that waits. In a project where none is alive it is only said in the texts of OL5 («Nobody
  waits»); another piece brings a dead supervisor back.
- A refusal with a name that becomes stricter, and one in a file not changed to D16 that says «unchanged» falsely, are not
  found by a program. The acceptor of that change will have the question in its brief when there is one (4g); until then the
  word of its author stands.
- **What a session can still forge.** Every session of the machine runs as the same user. One that writes by hand the
  transcript of an agent, its `meta.json` and the call in the transcript of who launched it, or that changes the files of the
  ledger with a program that the gate does not see (code of its own, a name built in pieces), or that changes the installed
  program or its instructions, can invent a reading or an acceptor, or empty the list. No check inside this machine closes
  that. It has to forge three files that agree, or write where the gate forbids it; the digest of each transcript is kept and
  compared in the listing, and the words of his can be read again from the transcripts. The control stops a shortcut and
  leaves a trace of a deceit; it does not stop who wants to deceive.
- **What a session can still steer.** Not who reads, with what, nor what is asked. Yes, the text that he gets, that is the
  thing being judged: it can say that it answers better than it does, or speak to the reader. He reads the same text; it
  cannot move, withdraw nor accept anything, because that needs his words; and it can only end a hold, let that session
  close, or help to close a question. It can also ask him in a dialog in a way that favours one answer: what counts with no
  reading is only the text of the program. And it launches the acceptor, so it can launch another when the first says no:
  each one is counted, and the listing shows them.
- With no network or no use left nobody cuts his messages nor knows which one goes first: each one is above the list, as it
  came, and its work passes the holds of before, not a stop. The session chooses among them. What a message says of the
  others (leave that, it is still not right) is not done until it is read.
- To stop everything in words that no list has acts when it is read, some seconds later as a rule; if it cannot be read, it
  does not act, and the list shows his words above everything. «Para todo» inside a longer message is one of them. The
  opposite, a sentence of the list that meant something else, stops until one phrase of his. A whole message such as «para
  todo» can be lifted by its own reading, and a session wrote the question that it answers: it could word it so that the
  reading errs. The line tells him. And a later order of his in other words, that cannot be read, waits under the stop for
  that phrase.
- A session can name a message not read for another work, and pass a hold with it while calls fail. It is counted and shown
  beside his words, and ends when it is read.
- `message-triage` is an experiment. While it is on, its questions share the call, and could make the answers of the ledger
  worse: 18e measures the form with them and without them, and with worse answers it makes its own call or stays out.
- `orders leave` lets a session close with nothing read. It needs no permission: it leaves the request open, held by nobody
  and raised at once.
- Until `independent-acceptance` is installed nothing that he asks to be done can be closed. The list grows, and says why (D34).
- The two readings are of the same model and can make the same mistake. What they can close with it is a question, a
  withdrawal with his words or a message that asks for nothing, never work that one of them sees as such.
- How often the small model is right has not been measured: the planted sequences are read by the real one, once, before the
  installation (18e), and the share of right answers is written there.
- A sentence that says that something waits for him, in words that nobody listed, is not found (D35). Neither is a request
  that the first reader and the second both misread.
- What a filling had not read yet when its transcript was deleted by hand is lost; it is known that something is missing only
  if the session was alive or the application had its activity.
- That the reader orders well is not proven by a program. The tests plant sequences with recorded answers and prove what the
  program does with them; an independent judge orders the same sequences, without seeing what is expected, at the acceptance.
- Whether a text answered the first request is known when a reader reads it, usually with his next message: later than the
  text. The judge reads a whole call.
- A piece can begin in the seconds between his message and its reading, although that message puts another one first. It is
  told so once; the order acts from the reading on.
- A right order does not make a good answer: a «why» badly explained is for the acceptor.
- The assistant of the call decides what it delivers and what it says by itself. The ledger finds what it left out; it does not
  change what it says.
- Reading or searching for another request while the list is held is not refused, only changes of the product.
- Almost every message costs a call, because while nobody can accept there is always something open. It is a small one (F8,
  D36), and what all of them cost is in the listing.
- He may be away for hours. Until he writes, what was said to answer a request is not checked; the listing shows it as «said».
- The part of OL3 that counts the fault is written in `quiet-automatic-turns`. Until it is integrated, OL3 is not ticked.
- Hooks receive the project and can ask (D14). A supervisor of another project that starts during an observation reads the new
  text: it is not told, but it has it.
- A call whose shape changes with a version of the application may not be recognised. Messages with an unknown shape are
  counted in the listing.
- The program proves that no word was left out of the cut, not that a stretch marked as context asks for nothing. The acceptor
  and the critics see the whole message with its marks.
