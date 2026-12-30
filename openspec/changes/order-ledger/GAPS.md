# GAPS — order-ledger

Gaps pending (mejora + apply): 0

Reviewed by two agents that wrote none of it and only read. One made its own cases first and went over the text three times;
the other compared it with the orders. Their last findings are answered here and have not been read by them again.

## What was required and what covers it

| Required | Requirement | Scenarios |
|---|---|---|
| An order with no commit is still an order, and stays open until it is accepted | OL1 | An order without a commit; Said on a call; What is not his; An order closed as a question; Nobody took it |
| Half an order is not delivered | OL2 | One of two pieces; He takes a clause back |
| Saying that it is done without an acceptance is detected | OL3 | Told as finished; Installed and not yet seen; The supervisor tells it; A damaged ledger |
| A pending real-use check has a deadline and keeps the order open | OL4 | Delivered and not yet seen in use; A deadline is pushed away |
| The watcher raises it, also for the supervisor | OL5 | The deadline passes; Seen in use at last; The project is paused |
| Real test here before it is announced to other projects | OL6 | Another project while it is under observation; The test passes; The test fails; Nobody recorded a test |
| What happens when a level does not answer | OL7 | The acceptor does not answer |
| What is outside is told once, not hidden | OL8 | Told once |

## Where the specification was weaker

| # | Severity | What was missing | Closed in |
|---|---|---|---|
| 1 | high | Telling him «done» without an acceptance was out of the control | OL3, with `quiet-automatic-turns` |
| 2 | high | Nothing asked for the real test here before the other projects got the change | OL6 |
| 3 | high | An order that ends in no commit was watched by nobody | OL1 |
| 4 | high | What was left of a message was shown and stopped nothing | OL2 |
| 5 | medium | Projects without supervision, other machines and older work were not named | OL8 |
| 6 | low | A pending check needed no reason; a paused project had no case | OL4, OL5 |

## Still weaker than required

- A claim is found, not prevented, and only by the word the texts ask for.
- A message closed as a question by the session is trusted until somebody opens it; it is listed with its reason.
- Work from before the installation is listed as not watched. Nobody is ordered to review it.
- The watcher raises a late check when it is on guard and the project is not paused. The rest needs an edit of `watch.py`, that belongs to another piece of work.
- The announcement held is the one the program sends. A session that writes to another project by hand is stopped by the control of messages, not by this one.
