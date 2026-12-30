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

- D7 **What proves a step is the transcript of whoever wrote the files.** A load is a `Skill` call without error; the host
  adds a record with `sourceToolUseID` and the text of the skill with its arguments. The first word of the arguments is the
  change. A skill typed by a person as a command leaves its name and arguments too. Where the tool refuses, reading the
  whole skill file counts, by the lines the host says it returned.
- D8 The hook that sees each `Skill` call, also of a subagent, notes where to look (session, agent, call). The note is a
  pointer and proves nothing. Without it, the transcripts of the project changed since the folder of the change exists are
  searched, within a limit of time.
- D9 What was found is kept with the digest of the specification, because transcripts are cleaned. A kept fact stands when
  its transcript is gone; an edited one does not count.
- D10 The words compared are those of the vote of the piece, or of the message where he said the role. Spaces and quotation
  marks do not count; anything else does. Each clause has to be there, not the whole message in one block.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Who may change the product | domain | `work_role.py`, `work_gate.py` | extend |
| Steps of a change | domain | `work_steps.py` | reuse; add reading from a commit |
| Finding a loaded skill | domain | `transcripts.skill_loads_after`, `child_skills` (control: finds the loads of this very change) | extend: arguments, subagents |
| Digest, private file with a lock | common, a few lines | `util.write_json_atomic`, `hashlib` | reuse |

## Limits

- That a phase was carried out is seen by what it leaves (a review by another agent, a validation, files written later), not
  by its quality.
- A run without a conversation leaves no transcript here. It can write the code, not the steps: they are done before.

- A headless run is not held at the call. Its work is found at the integration.
- `integrate` is where a supervisor merges. A merge made around it is covered by `independent-acceptance` (IA8).
