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

- **`dialog_presence_min`** (minutes or `no-limit`, default 0 = off). When above 0, a dialog (`AskUserQuestion`) of the session that
  the developer answered less than that many minutes ago counts as presence, like a typed message newer than the fresh
  window. «Answered» is a tool_result that is not an error, so a dialog a hook denied or the developer dismissed does
  not count. It applies to supervised sessions, to the supervisor itself (including the branch that lets a session ask
  for an order given here) and to free sessions, and to the Stop-hook helper `developer_present`. A scan over budget or
  an unreadable transcript counts as away. Env override `ASK_GATE_DIALOG_PRESENCE_MIN`. The deny texts name the dialog
  window only while it is on.
- **`prior_approval_min`** (minutes or `no-limit`, default 0 = off). When above 0, the cross-project gate also accepts, before
  denying, a PRIOR yes: an answered dialog of the session, less than that many minutes old, whose text names the
  recipient's project (a whole token of at least 3 characters) or the recipient itself, and whose answer does not start
  with «no». The newest dialog that names the recipient decides. One dialog authorises one recipient once: its id is
  kept in the session state for a day (longer when the window is longer). Log action `allow-prior-dialog`.
- **`free_message_projects`** (list of strings, default empty). A sender whose project is the same project as one of
  the listed directories may write to any session without a dialog. An entry counts only as an absolute path after `~`
  expansion; a relative entry is ignored and never resolved against the working directory. The check sits after the
  marker exceptions, so their refusals of stale or repeated markers keep working. Log action `allow-free-project`.
  This is about sending only: what a received message may authorise does not change.
- **Documentation.** The gate's docstring and contract, two rules, and a dated entry in the supervisor skill's reload
  reference.

## Follow-up: no time limit

After the first version, the developer rejected a fixed window: a dialog should stay waiting until he is back
and answers it. Asked to choose between two readings, he picked "no time limit": once he has answered a dialog in a
session, that session may open more dialogs whenever it needs, and they stay open waiting for him until he comes back,
even hours later; and his yes to one specific send stays valid until it is used (once).

So both minutes options take, besides a number, the word **`no-limit`**:

- **Representation.** The string `no-limit`, exact and lower case. `0` stays «off» and a number stays minutes, so every
  value that meant something before means the same now. Any other value (another spelling or case, `inf`, a negative
  number, a boolean, `null`, a list, a numeric string, a non-finite number) is **off**: a misspelled value never widens a
  permission. The same word works in the environment override `ASK_GATE_DIALOG_PRESENCE_MIN`.
- **Validation.** `toolkit_config.minutes_option` and `load_minutes` read the raw value (the checked loader drops a
  string where the default is a number) and map it to minutes, `math.inf` without a limit and 0 for off. The supervisor
  settings and the cross-project gate both read it there.
- **`dialog_presence_min: "no-limit"`.** A dialog the developer answered in a session counts as presence for that session
  however long ago it was answered. It still needs a tool_result that is not an error, and it is still per session: a
  session where he never answered a dialog gets nothing. A scan over its time budget still counts as away, so a very
  long transcript with no answered dialog near its end fails safe.
- **`prior_approval_min: "no-limit"`.** A yes to a dialog that names the recipient never expires, and the first send that
  uses it spends it: the second send needs a new yes. Spent ids are therefore remembered as long as the yes could be
  taken again (for ever without a limit; for a number of minutes, the longer of a day and that window), because
  forgetting a spent id after a day would let an old yes pass twice.
- **Deny texts** say «ni ha contestado ningún diálogo en esta sesión» instead of a number of minutes.

## Capabilities

### New Capabilities

- `message-gate-dialog-presence`: the three optional relaxations above and their defaults.

### Modified Capabilities

None: the existing gate requirements are untouched while the options are off.
