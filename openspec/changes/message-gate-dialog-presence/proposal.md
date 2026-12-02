# Proposal — message-gate-dialog-presence

## Why

Two controls of the supervision decide whether a session may bother the developer and whether it may write to a session
of another project. In practice they got in the way of a legitimate cross-project notice the developer had approved
twice in dialogs: the ask gate treated the developer as absent a few minutes after he had answered a dialog, and the
cross-project gate only accepted a yes given AFTER its denial, so a yes that arrived first was lost.

The developer agreed to relax three things, each only for a machine that asks for it:

1. answering a dialog in a session counts as being in front of that session for a few minutes;
2. a yes to a concrete send counts even when it arrived before the gate's denial;
3. one declared project may write to any session.

## What Changes

All three are **off by default**. With the shipped defaults nothing changes for anybody; the real values live in the
machine's private override, never in this repository.

- **`dialog_presence_min`** (number, default 0 = off). When above 0, a dialog (`AskUserQuestion`) of the session that
  the developer answered less than that many minutes ago counts as presence, like a typed message newer than the fresh
  window. «Answered» is a tool_result that is not an error, so a dialog a hook denied or the developer dismissed does
  not count. It applies to supervised sessions, to the supervisor itself (including the branch that lets a session ask
  for an order given here) and to free sessions, and to the Stop-hook helper `developer_present`. A scan over budget or
  an unreadable transcript counts as away. Env override `ASK_GATE_DIALOG_PRESENCE_MIN`. The deny texts name the dialog
  window only while it is on.
- **`prior_approval_min`** (number, default 0 = off). When above 0, the cross-project gate also accepts, before
  denying, a PRIOR yes: an answered dialog of the session, less than that many minutes old, whose text names the
  recipient's project (a whole token of at least 3 characters) or the recipient itself, and whose answer does not start
  with «no». The newest dialog that names the recipient decides. One dialog authorises one recipient once: its id is
  kept in the session state for a day. Log action `allow-prior-dialog`.
- **`free_message_projects`** (list of strings, default empty). A sender whose project is the same project as one of
  the listed directories may write to any session without a dialog. An entry counts only as an absolute path after `~`
  expansion; a relative entry is ignored and never resolved against the working directory. The check sits after the
  marker exceptions, so their refusals of stale or repeated markers keep working. Log action `allow-free-project`.
  This is about sending only: what a received message may authorise does not change.
- **Documentation.** The gate's docstring and contract, two rules, and a dated entry in the supervisor skill's reload
  reference.

## Capabilities

### New Capabilities

- `message-gate-dialog-presence`: the three optional relaxations above and their defaults.

### Modified Capabilities

None: the existing gate requirements are untouched while the options are off.
