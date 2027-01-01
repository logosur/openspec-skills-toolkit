# Proposal — supervision-hierarchy-carriers (second delivery)

**State: written, not ready to code.** It starts when `supervision-hierarchy` has run for a week on a machine.

## Why

The first delivery denies the root what is certainly execution and only counts what is doubtful, because a rule written
without that count would have stopped some 72 harmless calls a day. It records who carries each mission, but a mission whose
process dies is found only by its deadline. And the reason of a question is checked by code, which cannot see that it was
answered a week ago. This delivery decides those three with what the first one has measured.

## What Changes

- The doubtful cases of the root are decided class by class with the counted data (H36).
- The death of a carrier is seen at once, and its work is taken up from disk (H12).
- Branches and worktrees without a mission are findings, with one owner for each row between this and the inventory (H40).
- After three carriers the mission is changed instead of handed over again, and an old one is checked against its source (H41).
- A reader who did not write a question checks it before he sees it, and a settled matter is not shown again (I12, I15).

## Impact

- Capabilities `supervision-hierarchy` and `interruption-control`, both created by the first delivery, which is archived first.
- Code: `root_gate.py`, `mission_watch.py`, `missions.py`, `interruptions.py`, `supervision-inventory` if it is merged by then.

## Out of scope

- Turns to integrate granted by the root. The mutual exclusion of `integrate` already serializes, and the order between two
  missions is a message. If the register of the first delivery shows two missions that collided in spite of it, the turn is
  written then, with that case as its scenario.
