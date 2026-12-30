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
- D3 **The format is a file, with no words of his.** The readers need states and times. The words stay in another private
  file. `~/.claude/state/orders/<digest of the main checkout>.json`, folder 0700 and file 0600:

  | Field | Meaning |
  |-------|---------|
  | `format` | 1; another number is «unknown» for a reader |
  | `project`, `supervisor` | main checkout; CLI id of the owner of the lock, or null |
  | `orders[].id`, `session`, `message`, `at`, `voice` | where and when he said it |
  | `orders[].state`, `since` | `open`, `observing`, `accepted`, `answered`, `withdrawn` |
  | `orders[].clauses` | `total` and `open` |
  | `orders[].accepted` | the moments it was accepted |

- D4 **One word answers a claim**: `accepted`, `observing`, `open`, `none` or `unknown`, for a session between two moments.
- D5 **The announcement is held where the digest is compared** (F2): for another project, the digest that counts is that of the
  last version proven here. So no notice has to be stopped one by one, and it goes out by itself afterwards.
- D6 **A late check is raised through F3**, that nobody can park.

- D7 **The voters recognise a repetition** (`feature-or-fix-by-vote`, RV9): they read the new order and the open and recent
  ones side by side, and none of them did the work. Where there is no vote, because the order changes no product or he said
  the role, the acceptor gets the same list and answers.
- D9 **Time without progress** is counted from the last fact of the order: its message, its vote, a commit or a file of its
  checkout, a request, a verdict. That a session says that it goes on is no fact.
- D10 **The acceptance is an interface here** (`independent-acceptance`, D21), so this change is written first and tested
  with recorded verdicts.
- D8 **A new control asks whether it acts here.** One list of projects in the configuration of the machine, for the pieces of
  these five changes. A project outside it is judged as before. The list goes away when their real test is recorded as passed.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Which message is his | domain | `human_turns` | reuse, with a test with the shape of a call |
| Pending work, digests of the texts | domain | `backlog`, `lint` | extend |
| Task lists of the host | common | the session's own task list: per session, written by the agent | not enough (D1) |

## Limits

- An order closed long before the list of the voters begins, and given again, is not recognised by them.
- Hooks and scripts are installed for the whole user. Where a piece can ask in which project it is, it starts in one
  (D8); a text of a skill or a rule cannot, and acts everywhere from the installation. The listing says which are which.

- Projects without supervision, sessions of the cloud and other machines are not watched. They are listed and told once.
- A claim is found by the word the texts ask for. One made with other words may escape.
- In a paused project, and in the waits of the watcher that are not the guard, a late check waits to be raised. Changing that
  needs an edit of `watch.py`, that belongs to another piece of work.
- That a clause was split well is judged by the acceptor, who sees the whole message.
