# Design — steps-whoever-launches

## Facts

- F1 `work_role.Session.outside` is true for the owner of a lock, a helper session, the usage role and a run without a
  conversation. `concerns()` is false for all of them, so `_Change` drops their files before `judge` sees them.
- F2 A payload of a subagent carries the id of its session and an `agent_id`. The session decides; `judge(subagent=True)`
  only lets one at work go on when a new order waits.
- F3 The record holds one change (`slug`, `home`). A supervisor has several pieces at once, so one record cannot hold them.
- F4 `judge` reads the signals of the checkout (feature branch, new change), so a record of the checkout is enough.

## Decisions

- D1 `Session` tells `outside` apart in two: `coordinates` (owner or helper session) and the rest (usage role, headless
  run). The first are concerned by the control; the second stay out.
- D2 For who coordinates, `ids` for a place are one id made from the path of the checkout. Everything below (`read`,
  `change`, `settle`) stays the same.
- D3 `role support` and `role feature` typed by who coordinates act on the checkout of the current folder. The refusal
  `_by_itself` applies as it is.
- D4 The check of the integration is one function that reads the files of the arriving commit with git, without a checkout.
  `integrate` calls it today and the acceptance gate reuses it.
- D5 The end-of-turn comparison is not extended to who coordinates: it compares the worktrees of one session's own turn, and
  the helpers of a supervisor outlive it. What a program writes there is found at the integration.

- D6 **The review of the steps is read, not believed.** The program writes the brief of the review and finds in the
  transcripts the agent that got it, that it changed no file of the change, and the digest of the specification it was given.
  A requirement that appears later and that no finding asked for makes the review old.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Who may change the product | domain | `work_role.py`, `work_gate.py` | extend |
| Steps of a change | domain | `work_steps.py` | reuse; add reading from a commit |

## Limits

- A headless run is not held at the call. Its work is found at the integration.
- `integrate` is where a supervisor merges. A merge made around it is covered by `independent-acceptance` (IA8).
