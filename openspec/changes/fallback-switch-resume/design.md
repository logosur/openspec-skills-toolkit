# Design: a fallback episode never holds the resume after an account switch

## D1. Which prompt is the switch's

The app opens a scheduled task's prompt with `<scheduled-task name="ID"`. `account-switch` owns both ids (`TASK_ID`,
`REVIVE_TASK_ID`) and says whether a rescue is due (`rescue_due`), so the gate asks it through the loader the module
already has (`reader.load_account_switch`) instead of keeping a copy. It is loaded only for a scheduled task's prompt
inside an episode.

- The resume task always passes: the app starts it only after a switch.
- The revive task runs every 15 minutes, so it passes only while `rescue_due()` gives something: an event that is not
  done, not stale and that nobody holds. In any other pass it is held, as today.
- Without `account-switch`, or if it fails, the prompt is held and the failure goes to the gate's error log.

The check goes before `held_prompt_prefixes`: no configuration of a machine can stop a switch by accident.

## D2. The turn of those tasks

One resume takes a few commands and one message per session, and more as Remote Control comes back, so the hand-off
budget (40 calls) does not fit it. The session's record gets `switch: true` and the budget is not counted until another
prompt opens a turn there. It gets no notice in the middle. What the episode refuses to everybody (subagents, sessions,
the advisor, other messages) is refused to it too.

## D3. The message

A `send_message` whose text starts with the account-switch marker passes from any session, before the notice and
without spending budget. Its receiver already lets it in. Whether that text may go out at all is not this gate's
business: `cross-project-message-gate` refuses it outside the switch's own flow.
