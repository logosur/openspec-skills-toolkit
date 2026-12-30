# Design — order-ledger

## Facts

- F1 A typed message is a `user` record with `origin.kind` `human`, or a `queued_command` attachment when it is written in the
  middle of a turn. One spoken on a call has the same origin and two blocks: a system reminder that says «came from a voice
  call», and a line that begins «Spoken on a voice call, …:». `human_turns` already takes the three as his.
- F2 Another project learns of a change of the supervision texts because `lint` compares their digest with the one its lock
  keeps. The watcher, the reviving task and the reload message all ask there.
- F3 Pending work that no agent parks is raised through `backlog_state`. The watcher announces it when it is on guard and the
  project is not paused.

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
  | `project`, `supervisor` | main checkout; CLI id of the owner of the lock, or null |
  | `filled_at`, `unread` | when it was filled; how many transcripts could not be read |
  | `orders[].id`, `session`, `message`, `at`, `voice` | where and when he said it |
  | `orders[].state`, `since` | `open`, `observing`, `accepted`, `answered`, `withdrawn`, `replaced`; one it does not know is «unknown» for a reader |
  | `orders[].subproject`, `times`, `replaced_by` | null when there are none; how many times he said it; id |
  | `orders[].progress_at`, `held_by`, `asked_at`, `wait_until` | last fact, session that has it, request without a verdict, end of a wait; null when none |
  | `orders[].checks` | list of `id` and `due`, the review of an order closed as answered included |
  | `orders[].clauses` | `total` and `open` |
  | `orders[].accepted` | the moments it was accepted |
  | `orders[].results` | list of `at` and `text`: the acceptance, and the first 16 hex of the sha256 of the sentences that tell it |

  The digest of `results` is of the text in lower case (`casefold`), with each run of characters that are neither letters nor
  figures as one space, trimmed, without the word that announces it, in UTF-8. A reader ignores a field it does not know.

  The private file is `<same name>.words.json`, with the same permissions: the message or where its image is, the cut, his
  words when he takes something back, who closed an order, why and whether it was reviewed, the owner of a review, when each
  thing was told, and the sentences of each result. A session asks for them with `supervisor-lock orders show <id>`, and
  never opens the file.

- D4 **One word answers a claim**: `accepted`, `observing`, `open`, `none` or `unknown`, for a session between two moments,
  with the ids. When it worked on several, the worst one answers: `open` before `observing` before `accepted`.
- D5 **The announcement is held before anything is compared.** `lint` answers by the time of the files first and by the digest
  afterwards. So a record of the installation under observation (its files, its moment, where it is being proven) is asked
  first: for another project the answer is «nothing new», unless a file that is not in the record changed after it. When the
  test passes the record closes and the comparison of always works, so who already loaded it is not told.
- D6 **This change raises nothing.** The alarms of late, silent and forgotten orders are rows of `supervision-inventory`, that
  reads this file. `backlog_state` is not used: what enters there and cannot be parked refuses the wait of a supervisor.

- D7 **The voters recognise a repetition** (`feature-or-fix-by-vote`, RV9): they read the new order and the open and recent
  ones side by side, and none of them did the work. Where there is no vote, because the order changes no product or he said
  the role, the acceptor gets the same list and answers.
- D9 **Time without progress** is counted from the last fact of the order: its message, its vote, a commit or a file of its
  checkout, a request, a verdict. That a session says that it goes on is no fact.
- D11 **Who fills it.** The pass of the inventory, that runs outside the sessions every few minutes, and each command that
  reads it. Each transcript is read from where it was left; one that fails is counted in `unread` and tried again.
- D12 **Values**, in the piece `acceptance` of the configuration, with a maximum that the file cannot pass:

  | What | Default | Maximum |
  |------|---------|---------|
  | ledger without being filled before it is «unknown» | 15 min | 60 min |
  | nobody took it / no new fact / request without a verdict | those of the inventory (60, 120, 60 min) | its own |
  | review of an order closed as answered | 24 h | 72 h |
  | deadline of a check of real use | 7 days | 30 days |
  | list of closed orders for the voters | 60 days, 40 orders | 180 days, 80 orders |
  | orders from before the installation: how far back, and deadline of their review | 30 days, 7 days | 90, 14 |

- D13 **A copy is not another order.** The key is the identifier the host gave the message; a fork keeps text and time, so the
  same text at the same moment is the same message, of the oldest session.
- D14 **One list for each control, by its name** (OL11): `acceptance.proving` says control and projects. `rollout.acts(name,
  folder)` is the only function that answers. Where it acts, the gate that closes work refuses when it fails; where it does
  not, it does nothing.
- D15 **How an order is cut.** No rule of punctuation cuts a dictated message well, so an agent cuts and a program checks. The
  reader of the order (`steps-whoever-launches`, D14) gives the stretches as his words, copied, in their order, each one marked
  `asks`, `how to work` or `context`. The program finds each one in the message, after the last one, with spaces and quotation
  marks aside, and refuses while a word is in none. In an answer to a dialog the question is context and what he chose is a
  clause. An image is one clause, and the acceptor says in words what it asks. Without a feature the acceptor cuts, before
  its cases.
- D16 **The installer asks.** A module that adds a control that refuses or holds work declares in its contract
  `starts_in_one_project: true`, or why it cannot. Without it, the installation of that module is refused.
- D10 **The acceptance is an interface here** (`independent-acceptance`, D21), so this change is written first and tested
  with recorded verdicts.
- D8 **A new control asks whether it acts here.** One list of projects in the configuration of the machine, for the pieces of
  these five changes. A project outside it is judged as before. The list goes away when their real test is recorded as passed.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Which message is his | domain | `human_turns` | reuse, with a test with the shape of a call |
| Pending work, digests of the texts | domain | `lint`; `supervision-inventory` for every alarm | extend `lint`; the inventory reads this file |
| Private store with a lock and whole writes | common | here: `util.write_json_atomic` and the `flock` of `work_role`; platform: `fcntl`, `os.replace` | reuse both |
| Reading long files from where they were left | common, a few lines | `human_turns.iter_lines_reverse`, offsets of `usage-watch` | reuse |
| Task lists of the host | common | the session's own task list: per session, written by the agent | not enough (D1) |

## Limits

- An order closed long before the list of the voters begins, and given again, is not recognised by them.
- Hooks and scripts are installed for the whole user. Where a piece can ask in which project it is, it starts in one
  (D8); a text of a skill or a rule cannot, and acts everywhere from the installation. The listing says which are which.

- Projects without supervision, sessions of the cloud and other machines are not watched. They are listed and told once.
- A claim is found by the word the texts ask for. One made with other words may escape.
- Without `supervision-inventory` the ledger is right and nobody raises it. That change goes in before this one, or in the
  same installation.
- The part of OL3 that counts the fault is written in `quiet-automatic-turns`. Until it is integrated, OL3 is not ticked.
- Hooks receive the project and can ask (D14). A supervisor of another project that starts during an observation reads the new
  text: it is not told, but it has it.
- A call whose shape changes with a version of the application may not be recognised. Messages with an unknown shape are
  counted in the listing.
- The program proves that no word was left out of the cut, not that a stretch marked as context asks for nothing. The acceptor
  and the critics see the whole message with its marks.
