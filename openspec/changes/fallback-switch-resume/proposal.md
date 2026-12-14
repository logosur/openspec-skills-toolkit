# Proposal: a fallback episode never holds the resume after an account switch

## Why

Changing account is how the owner leaves an episode: the other account has usage. On the last real switch, with an
episode active, the app's resume task started 13 seconds after the switch and the fallback gate held its prompt, 46
seconds before the mode ended. Nobody claimed the event until 23 minutes later. The held-prompts journal and the event
file show it. Two causes:

- The machine holds every prompt that starts with `<scheduled-task` (`held_prompt_prefixes`), the resume task included.
  The revive task, which rescues an event nobody claims, is held for the same reason.
- Even with the prompt through, the gate refuses the task's `send_message` calls. It lets the message into the stopped
  session, but not out of the task. If the new account is also over the threshold, the mode does not end and nothing is
  resumed.

## What changes

- The gate lets through the two app tasks of an account switch and the messages they send.

## Out of scope

- Every other automated prompt and message stays held. The turns the resumed sessions run follow the episode's rules.
