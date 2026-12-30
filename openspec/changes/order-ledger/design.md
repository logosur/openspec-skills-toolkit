# Design — order-ledger

## Facts

- F1 A typed message is a `user` record with `origin.kind` `human`, or a `queued_command` attachment when it is written in the
  middle of a turn. One spoken on a call has the same origin and two blocks: a system reminder that says «came from a voice
  call», and a line that begins «Spoken on a voice call, …:». `human_turns` already takes the three as his.
- F2 Another project learns of a change of the supervision texts because `lint` compares their digest with the one its lock
  keeps. The watcher, the reviving task and the reload message all ask there.
- F3 Pending work that no agent parks is raised through `backlog_state`. What is there refuses the guard of a supervisor and holds
  its turn. Every wait, on guard or not, also asks other modules for their lines (`actions.events`, `rc.events`,
  `askdue.askdue_events`), and `cloud.announce_once` keeps what was said and says it again after a period, also what was already
  true when the wait began. These lines hold nothing.
- F4 What is said on a call and not delivered is a `system` record, `subtype` `voice_call_talk`, whose text begins by saying that
  it is no input of the user; a second line begins «User (voice):» or «Claude (voice):», and `origin.saidAt` has the moment.
  `human_turns` ignores it. In one long working session, of 127 stretches of the caller 55 were word for word in a delivered
  message, all within some two minutes, 69 were in none (61 of them with eight words or more), 3 were too short to tell and
  none was in between. So the words are enough to know what was delivered.
- F5 A command, of the application or of a skill, begins with the same marks in the transcript. Its text goes in
  `<command-args>`; one of the application is followed by a record with its own output.

## Decisions

- D1 **The program fills the ledger, not the session.** An order that a session has to write down is an order it can forget.
- D2 **Every message counts as an order until somebody says otherwise.** To guess that a message is not an order would hide
  one. Two things are known without guessing: a message that only says to go on, and a command of the application. Closing one
  as a question costs a line with a reason, and several can be closed at once.
- D3 **The format is a file, with no words of his.** The readers need states and times. The words, the reasons and who closed
  an order stay in another private file beside it. `~/.claude/state/orders/<digest of the main checkout>.json`, folder 0700 and file 0600:

  | Field | Meaning |
  |-------|---------|
  | `format` | 1; another number is «unknown» for a reader |
  | `project`, `supervisors` | main checkout; list of `subproject` (null for the whole) and `session`, one for each live lock |
  | `filled_at`, `filled`, `unread` | when all of it was filled; for each session, when its own transcript was; how many could not be read |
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
  | `requests[].said_at`, `told_at` | when a session said that its text answers it; when a reader saw that it does; null when none, and both null again when a reader says no |
  | `requests[].waits_for`, `passed_over` | `acceptance`, `review`, `use`, `third` or null, each with its end in `orders[]` (`asked_at`, `checks`, `wait_until`); times another one went before |
  | `stopped` | moment and message of his that stopped everything, or null |
  | `orders[].reach`, `covers`, `carried_by` | `once` or `always`; `project` or `all`; paths of the rule or control; null until the acceptor says it |
  | `orders[].checks` | list of `id` and `due`, the review of an order closed as answered included |
  | `orders[].clauses` | `total` and `open` |
  | `orders[].accepted` | the moments it was accepted |
  | `orders[].results` | list of `at` and `text`: the acceptance, and the first 16 hex of the sha256 of the sentences that tell it |

  **The first** is the first row with neither `said_at` nor `told_at`: he has no answer to it. If it has a wait with its end, the
  next one can be told after one sentence that says what the first waits for. Asking for its acceptance is a wait, not an
  answer.

  `ready_at` is written by a fact: its piece says that it is finished, or, with nothing to build,
  the session records the text or the state it leaves as the result (`independent-acceptance`, IA14), and with that its acceptance
  is asked for, with its end. A message that only asks is closed as answered instead, which has a review with its end. `said_at`
  is taken only with a `ready_at`; a text that says how the work goes writes neither. A verdict of not met, a review that says
  no, a check that fails, and whatever opens the request again empty the three: it keeps its place and needs work and an answer
  again. What is only late empties nothing: it is raised (D6), and he still has his answer.

  A message whose parts are one complaint and one new thing is `open`, with a row for the new one, and the stretch of the
  complaint names its request in the private file; it is `joined` only when it has no row of its own.

  The digest of `results` is of the text in lower case (`casefold`), with each run of characters that are neither letters nor
  figures as one space, trimmed, without the word that announces it, in UTF-8. A reader ignores a field it does not know.

  The private file is `<same name>.words.json`, with the same permissions: the message or where its image is, the cut, his
  words when he takes something back, who closed an order, why and whether it was reviewed, the owner of a review, when each
  thing was told, the sentences of each result, the phrase that gave each place, and which transcripts could not be read. A
  session asks for them with `supervisor-lock orders show <id>`, and never opens the file.

  The digest in the name is the first 16 hex of the sha256 of the real path of the main checkout, in UTF-8, without a bar at the
  end: `/home/user/projects/example` is `a26241e8ad0e3ed6.json`. Every moment is a whole number of seconds since 1970. Every
  session is its command-line id, and only `session_app` has the other one. A row is closed when it is `accepted`, `joined` or
  `replaced`, and when it is `answered` or `withdrawn` with no open check: its review is one of them. A closed row alarms nobody.

- D4 **One word answers a claim**: `accepted`, `observing`, `open`, `none` or `unknown`, for a session between two moments,
  with the ids. When it worked on several, the worst one answers: `open` before `observing` before `accepted`.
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
- D6 **The ledger raises its own signals until the inventory does.** `orders.events(project)` has the shape of `actions.events`
  (F3): one line for each thing that is late, `ORDER_LATE <id> <what> <since>`, said once and again after its period, in every
  wait of the supervisor of its scope. On guard, a wait only lets through the signals named in `GUARD_EVENTS`, after they are
  noted as said, so `ORDER_LATE` is one of them. It wakes and never refuses: `backlog_state` is not used, because what enters there and
  cannot be parked refuses the guard. What ends each one:

  | Raised | Ends with |
  |--------|-----------|
  | nobody took it, left halfway | a fact of OL12, or a wait with its end |
  | check of real use, late | a verdict on that check |
  | request without a verdict | a verdict, a withdrawal, or another acceptor |
  | answer or withdrawal not reviewed | its review |
  | not read in its time (OL15) | the answer of a reader |

  `supervision-inventory` will read the orders in its second delivery. That day `acceptance.raised_by` goes from `ledger` to
  `inventory`, the field of the same name tells the readers, and `events` answers nothing: one place alarms, never none. A value
  it does not know is `ledger`. The call and the name are two lines in `watch.py`, that another piece of work owns: they are asked for (task 4d).

- D7 **The voters recognise a repetition** (`feature-or-fix-by-vote`, RV9): they read the new order and the open and recent
  ones side by side, and none of them did the work. Where there is no vote, because the order changes no product or he said
  the role, the acceptor gets the same list and answers.
- D9 **Time without progress** is counted from the last fact of the order: its message, its vote, a commit or a file of its
  checkout, a request, a verdict. That a session says that it goes on is no fact.
- D11 **Who fills it.** Three callers, and none is a session that has to remember: `orders.events`, in each wait of the supervisor,
  all the transcripts of the project; the gate of the orders (D22), when a message arrives, at most once a minute with a tool
  and when a turn ends: the transcript of that session, and in the session of a supervisor all those of its scope that changed,
  within 2 seconds, the rest at the next one; and each command, before it answers. Each transcript is read from where it was
  left; one that fails is counted in `unread`, named in the private file, and tried again. A reader that asks about one session
  looks at `filled` of that session, and one that asks about the project at `filled_at`. Each one is
  old only when a transcript of its scope changed after it, longer ago than the limit: a long turn or a quiet project is not a
  ledger that stopped. When nothing fills it and something changed, the answer is «unknown».
- D12 **Values**, in the piece `acceptance` of the configuration, with a maximum that the file cannot pass:

  | What | Default | Maximum |
  |------|---------|---------|
  | ledger without being filled before it is «unknown» | 15 min | 60 min |
  | nobody took it / no new fact / request without a verdict | 60, 120, 60 min | 4, 8, 4 h |
  | the same signal again | 6 h | 24 h |
  | end of a recorded wait | the one given | 72 h; another one needs a new fact |
  | review of an order closed as answered, or taken back | 24 h | 72 h |
  | reader of the place, before another one is asked for | 3 min | 10 min |
  | requests shown to a session with each message; words of each phrase | 5; 12 | 10; 20 |
  | deadline of a check of real use | 7 days | 30 days |
  | list of closed orders for the voters | 60 days, 40 orders | 180 days, 80 orders |
  | orders from before the installation: how far back, and deadline of their review | 30 days, 7 days | 90, 14 |

- D13 **A copy is not another order.** The key is the identifier the host gave the message; a fork keeps text and time, so the
  same text at the same moment is the same message, of the oldest session.
- D14 **One list for each control, by its name** (OL11): `acceptance.proving` says control and projects. `rollout.acts(name,
  folder)` is the only function that answers. Where it acts, the gate that closes work refuses when it fails; where it does
  not, it does nothing. The state of each control is in a file of the program, `~/.claude/state/orders/controls.json`: `proving`,
  `proven` or `failed`, the order and the check that prove it, and the projects where it last acted. The verdict on that check
  writes it, nobody else. `proven` answers yes everywhere and does not look at the list. `proving` and `failed` answer yes in the
  projects of the list. A control that is not in the file is `proving` with no project. If the file cannot be read, the copy
  before it is used; without one, only the list answers, and the listing says so.
- D15 **How an order is cut.** No rule of punctuation cuts a dictated message well, so an agent cuts and a program checks. The
  reader of the place (D17), or the reader of the order (`steps-whoever-launches`, D14) when nobody read it before, gives the
  stretches as his words, copied, in their order, each one marked
  `asks`, `how to work` or `context`. The program finds each one in the message, after the last one, with spaces and quotation
  marks aside, and refuses while a word is in none. In an answer to a dialog the question is context and what he chose is a
  clause. An image is one clause, and the acceptor says in words what it asks. Without a feature the acceptor cuts, before
  its cases.
- D16 **A refusal has a name, or it does not act.** What denies a tool, holds a turn or refuses a command goes out as
  `refusal(control, text)`. The exits of the gates (`work_gate._deny`, `child_skills._deny`, `with_reason`, and that of the
  commands of this change) let through only that, with a name that is in `controls`, in the contract of its piece
  (`global/contracts`), with `starts_in_one_project: true` or why it cannot. Contracts are not installed, so the installer writes the
  names it read in them in `~/.claude/toolkit/declared-controls.json`, before the gates, and keeps the one before. A plain text,
  or a name that is not in that file, holds nobody: it is written in the log and in the listing, and a test of each exit fails
  with it. When neither file can be read, every refusal with a name acts, as today, and the listing says so: a damaged file never
  turns off a gate that was working. So a new reason inside an old gate
  cannot act in silence. The refusals those files have today get their name in this change, as already proven.
  Other files that refuse and are not changed to this yet are in a list in the repository, that can only get shorter. When one
  of them changes, its contract says `refuses: unchanged` or the new names, with the digest of the file; without that the
  installer refuses. The acceptor of that change is asked whether «unchanged» is true.
  A test, and the installer, look in every file of `global` for the forms that the host accepts as a refusal
  (`permissionDecision` with `deny` or `ask`, `decision` with `block`, the exit 2 of a hook). Only the module of `refusal` may have
  one. Another file that has one and is not in the list is refused by its name, also when it uses `refusal` besides.
- D10 **The acceptance is an interface here** (`independent-acceptance`, D21), so this change is written first and tested
  with recorded verdicts.
- D8 **A new control asks whether it acts here.** One list of projects in the configuration of the machine, for the pieces of
  these five changes. A project outside it is judged as before. The list only speaks of what is not proven: once the real test
  of a control is recorded as passed, it acts everywhere and its line in the list means nothing (D14).
- D17 **Who gives the place, and with what rules.** The program puts each new message last, as one request, so there is always a
  list. A reader cuts it and moves what has to be moved: an agent with no part in the pieces, checked in its transcript as in
  D15, launched by the session that got the message. A message of fewer than twelve words is not read when nothing is open,
  nothing was closed within the limits of D12 and there is no talk to read, or when it only says to go on (D2). One that is not
  going to be read is not «not read»: it makes nobody wait. The reader gets the message; the open requests with their ids and
  phrases; the closed ones of D12, with theirs; every text he got in that session since his message before, with what the session said that each
  one answered; and these rules.

  It answers with the stretches (the first cut of D15, that later can only be divided more), the new list, the rule and the phrase of each one it moves, which closed ones it
  opens, whether the message is a part of another or a direct question, and whether each of those texts answered what it said:

  1. «First this» puts it above the whole list. «First this, then that»: both on top, in that order.
  2. «Before anything else» is rule 1, and besides nothing else begins until he has the answer.
  3. What the first one needs goes before it, although he does not say first.
  4. Without a word about its place, it goes last. It replaces nothing.
  5. Only his words take one away or lower it.
  6. A complaint or a repetition opens the request it speaks of and puts it on top. It makes no other.
  7. A direct question is answered at once and moves nothing. To find out why is a request.
  8. «Stop» stops what is being told, not the work, unless he stops everything or names what to leave.

  «Order» is three things: what begins, what is answered and what is told. Work side by side is allowed when it does not delay
  the first one nor is told before it. That the second of «first this, then that» also goes before the older ones, and that
  «stop» does not stop the work, are readings of ours, not words of his: the line of OL19 shows them to him, and a correction
  changes the rule here.
- D18 **One list for each supervision.** The supervisor sees it whole; another session, only its own requests, in the same order.
  Which one is first is asked of the list that the session sees, so two sessions do not wait for each other. Rule 2 holds the
  whole list only when he says it to the supervisor; in another session, what is of that session. «Stop everything» is of the
  whole supervision wherever he says it.
- D19 **What the program checks and what it does not.** The answer of the reader has each open request once, those it divides in
  its parts, and besides only closed ones it names by number; each phrase is, word for word, in a message of his or in talk of
  his, never of the voice. That the reader understood him, no program knows.

  `orders.may_begin(session, piece)` is asked before the first change of the product of a piece, by whoever makes it, also a
  subagent. It refuses while another request holds the list, and, within the time of the reader, while a message is not read.
  While `stopped` is set every change of the product is asked, not only the first of a piece, and refused, in the whole
  supervision. One thing goes on: what git, or a deployment that holds its lock, has halfway is finished or undone, because
  leaving it so does harm; nothing new is added to it.

  When an earlier request that still needs work (D3) has not begun and waits for nothing, it lets it through, names that one once and adds one to its `passed_over`. It does not refuse there: an audit or an answer has no file, and the program does not see
  it begin until somebody notes a fact.

  The record of a piece names its request, in `request` (its `order` is a moment and stays). Whoever launches it writes it: the
  vote, that is about one; the brief of a subagent, or of a session that another one opens; and, for its own work, the session,
  with `supervisor-lock role … --request <id>`, before its first change. An id that is not in the list is refused. A piece that
  names none does not pass a hold, and begins as one of a later request: it is asked once for its name, and counted. The name
  lasts as long as the piece: with another branch or another change it is asked again. Another request worked on inside the same
  piece is not seen by the program; the acceptor of the piece says it.
- D20 **Rule 6 and the count of times.** The reader opens the request and puts it on top at once, because he is waiting; its message
  is `joined` to it. Whether it counts as given again, with its two critics, is still for the voters or the acceptor (D7). If
  they say that it was another thing, it is a request of its own, in the place it already had. That an order replaces another
  is theirs too, with a stretch of each message that cannot be true together; until then both are open.
- D21 **Talk of a call.** The stretches of the caller between two delivered messages are one candidate. A stretch is delivered when
  four of every five of its sequences of four words are in a message delivered within 15 minutes; one with fewer than four words
  goes with the one before. What is left is an open request, `delivered: false`, until a reader says that it asks for nothing.
  Its text reaches a session as something he said that nobody delivered. It is his for the list, and the application marks it as
  no input of the user, so no gate takes it as a permission or an order that a rule reserves to him.
  It can give a place, open a request and stop everything, that harms nothing and is told to him; it cannot take one back (OL2
  asks for a delivered message).
- D22 **Where it is asked.** In a module of its own, `orders_gate`, that `supervised-skills-gate` calls before the other two and that
  does not ask whether the session is outside the roles: the owner of a lock is outside those, and is who gets most of his
  messages. Out are only the sessions that he does not write in: headless ones, and the closing and reports ones. At the end of
  a turn, `hook.py` treats the owner of a lock apart, so the call there is one line more, asked of who has those texts (task 4d). There only the first of
  several reasons is given: this one is joined to it (`with_reason`), and does not take the turn of another nor wait for its own.

  With each message it gives the list: one line for each request, his words cut, what each one waits for, and the total; and,
  when one is not read, the order to launch its reader before anything else but a direct question. In the middle of a turn the
  next call of a tool carries it, and if the host does not accept text there, the end of the turn.
- D23 **What was answered.** With two or more requests that need work or an answer, the session says what its text answers:
  `supervisor-lock orders answering <id>` or `--question`. The end of the turn asks once when it is missing or is not the first.
  It is refused for a request with no `ready_at`: that text is told as news of the work (`--progress`), after which the first one
  is still the first. With one, it only writes `said_at`: the same answer is not asked for again, and nothing is proven. `told_at` is written when a reader that did no work has read the text and says that it answers the
  request: the reader of his next message, that gets every text since the one before, or one launched at once when the request holds the list, because that hold ends with
  it and not with the word of the session. When it says no, `said_at` is empty again, `passed_over` goes up and the request needs its answer. It
  cannot take back a text he already has: it corrects the next one, and the count tells whether this works.

  **Before closing**, `orders.open_of(session)` is asked by whoever says that a piece is finished, by `closable`, by the archive
  of a session and by the release of a supervision. A request without an answer refuses the closing; forced, the
  reason is kept and it stays with nobody that has it, so it is raised (D6). One that he has the answer of, and that waits
  for its acceptance, review or use, is named and goes to the supervisor, and refuses the release as OL4 says, not the archive.
- D24 **The line.** `orders line` writes it in the language of the messages of the supervision, with at most twelve words of his
  phrase, when `moved_at` is later than the last line told: his words moved one, or allowed
  two orders and one was taken, although it left it last. That a request closes does not touch it. The session copies it. His phrase goes to him and to the
  private file, never to a commit nor to a text of the repository.
- D25 **How far an order reaches.** The acceptor writes `reach`, `covers` and `carried_by`; until then they are null and the voters
  see it as an order that may be standing. `orders list --for-vote` reads every ledger of the folder: of this project, the open
  ones and the closed ones within the limits of D12; and, from any project, with no limit of days or number, those that are for
  always and for all, or for always and of this one. Without words of his, `covers` is `project`: the acceptor writes `all` only
  with a stretch that says so, or when he said the same in two projects. From another project come its words, its date and what carries it, nothing
  else. Each fill looks at whether what is in `carried_by` is still installed.
- D26 **The texts that say what goes first.** The sentence to replace lives in a skill and a rule of the owner's private
  configuration, not in this repository. The new one: «Si pregunta algo directo, contéstalo en el acto; lo demás sigue el orden
  que ha puesto.» The configuration of the machine names the sentences that no installed text may have
  (`acceptance.texts_against_the_order`, both forms that exist today at least), and the listing looks for them in the skills,
  rules and commands installed. A program finds sentences and not meanings: the acceptor reads the texts that speak of what goes
  first. Task 4e has its owner.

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
| Keeping the order of requests that arrive later | outside evidence | https://aclanthology.org/2026.findings-emnlp.698.pdf (read, nothing copied): with a task added in the middle, models finish both one time in five; the plan and memory systems it tries do not close the difference, and none looks at what is open before ending | a list is not enough: it is asked before answering and before closing (OL18) |

## Limits

- An order closed long before the list of the voters begins, and given again, is not recognised by them.
- Hooks and scripts are installed for the whole user. Where a piece can ask in which project it is, it starts in one
  (D8); a text of a skill or a rule cannot, and acts everywhere from the installation. The listing says which are which.

- Projects without supervision, sessions of the cloud and other machines are not watched. They are listed and told once.
- A claim is found by the word the texts ask for. One made with other words may escape.
- What is late wakes a supervisor that waits. In a project where none is alive it is only said in the texts of OL5 («Nobody
  waits»); another piece brings a dead supervisor back.
- A refusal with a name that becomes stricter, and one in a file not changed to D16 that says «unchanged» falsely, are not found by
  a program. The acceptor of that change has the question in its brief.
- That the reader orders well is not proven by a program. The tests plant sequences with recorded answers and prove what the
  program does with them; an independent judge orders the same sequences, without seeing what is expected, at the acceptance.
- Whether a text answered the first request is known when a reader reads it, usually with his next message: later than the text. The
  reader shares the model with the session and can share its mistake; the judge reads a whole call.
- A piece may wait up to the time of the reader after each message. A piece already begun does not, unless he
  stops everything.
- A right order does not make a good answer: a «why» badly explained is for the acceptor.
- The assistant of the call decides what it delivers and what it says by itself. The ledger finds what it left out; it does not
  change what it says.
- Reading or searching for another request while the list is held is not refused, only changes of the product.
- The use of the plan by the reader has not been measured: one short reading for almost every message that is not only to go on.
- He may be away for hours. Until he writes, what was said to answer a request is not checked; the listing shows it as «said».
- The part of OL3 that counts the fault is written in `quiet-automatic-turns`. Until it is integrated, OL3 is not ticked.
- Hooks receive the project and can ask (D14). A supervisor of another project that starts during an observation reads the new
  text: it is not told, but it has it.
- A call whose shape changes with a version of the application may not be recognised. Messages with an unknown shape are
  counted in the listing.
- The program proves that no word was left out of the cut, not that a stretch marked as context asks for nothing. The acceptor
  and the critics see the whole message with its marks.
