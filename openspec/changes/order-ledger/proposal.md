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
- What is outside the control is listed and told once.

## Impact

- Affected code: a core library `order_ledger.py`, the command `acceptance orders`, `supervisor/backlog.py`,
  `supervisor/lint.py` (what counts as a supervision text to load again), `supervisor/lock.py` (release).
- The format of the ledger is an interface: `quiet-automatic-turns` reads it.
- It uses the acceptance of `independent-acceptance`.
