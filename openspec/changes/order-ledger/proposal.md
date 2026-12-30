# Proposal — order-ledger

## Why

An order that ends in a commit can be stopped at the integration. An audit, an explanation, half a message or an order that
nobody took cannot: nothing knows that it exists. A piece was told as finished with its real test pending, and the line that
said so stayed in a register for days. Changes of the toolkit reach the other projects before they are seen working in this
one.

## What Changes

- A ledger of the developer's orders, typed or spoken, filled by the program from the transcripts. An order stays open until
  another agent accepted all its clauses.
- Three states that are not «done»: open, half delivered, and installed under observation. Each has its limit in time and is
  raised.
- Telling him that something is finished without an acceptance is found, together with `quiet-automatic-turns`.
- A change of the toolkit is announced to other projects only when its real test here is recorded as passed.
- What is outside the control is listed and told once. The orders delivered before the installation are reviewed once, by an
  agent from outside.
- An order that was started and left alarms by the time without progress.
- An order he has to give again is a failure that the program shows: the earlier one opens again.
- When two orders disagree the last one stands, and the earlier one is marked in the ledger.
- The new controls act first in one project, chosen by the owner of the machine, and in the others only after they were seen
  working there.

## Impact

- Affected code: a core library `order_ledger.py`, the command `acceptance orders`, `supervisor/backlog.py`,
  `supervisor/lint.py` (what counts as a supervision text to load again), `supervisor/lock.py` (release).
- The format of the ledger is an interface: `quiet-automatic-turns` reads it.
- It uses the acceptance of `independent-acceptance`.

## Current and expected behaviour

| | Today | Expected |
|---|---|---|
| Where an order is kept | nowhere by program (FACT: searched `global/scripts/lib/supervisor`; the backlog is written by the agent) | in the ledger, with its state |
| An order given twice | nothing relates the two (FACT, same search) | the first one opens again, and needs the strictest check |
| A change of the toolkit | installing it acts in every project at once (FACT: hooks and scripts are installed for the user) | the new controls act where they are being proven |

## Scope

- In: his orders in supervised projects of this machine; who may say «done»; where a new control starts.
- Out: judging whether an order was understood (the acceptor), and turning old notes into orders.

## Risks

- A message that is no order stays open and makes noise. It is closed in one line, and several at once.
- A repetition of an order closed long ago may be missed.
