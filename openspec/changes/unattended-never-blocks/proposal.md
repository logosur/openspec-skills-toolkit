# Proposal — unattended-never-blocks

## Why

A session with the developer present was ordered to do one thing that a control wanted confirmed. The denial told it to
open a dialog, the dialog stopped the turn, and with it a whole spec that did not depend on the answer and had not been
launched. Two causes:

- "Unattended" and "when is he interrupted" were worded in six places, not the same way: one limited unattended work to
  supervised sessions, two said that two things go before the final batch and three said three, and "blocking" had no test.
- Nothing checked, before a dialog opened, that the work it does not touch was already running.

## What Changes

- **One definition.** `global/rules/desatencion-sin-preguntas.md` defines unattended work, a test of three questions in
  order, what "blocks" means, the case in which he is typing or talking in the session, and what autonomy does not grant.
  The other rules, the skills and the hook texts point to it.
- **A control.** The ask gate denies a dialog whose text does not say what goes on while it waits (`Mientras tanto: …`). A
  line that claims work goes on is compared once with what the session launched.
- **Texts.** The cross-project gate says that only the send stops, that independent work goes first and that the dialog
  carries the line. The queue hook no longer puts its questions before what he has just asked for.

## What does not change

- `cross-project-message-gate` allows and denies exactly what it did. Whether an order alone should let a send through is
  the owner's decision.
- Hard limits, authorizations and every other gate.

## Impact

`global/scripts/lib/supervisor/` (new `meanwhile.py`; `ask_gate`, `answered`, `deny`, `hook`), `global/hooks/`
(`cross-project-message-gate`, `ask-queue-prompt`: text only), five rules, `global/CLAUDE.md`, the supervision skill
(smaller core) and the panel skill. An installation with its own version of a rule has to change that version by hand.
