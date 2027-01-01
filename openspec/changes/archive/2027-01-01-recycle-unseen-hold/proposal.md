# Proposal — recycle-unseen-hold

## Why

Recycling a supervisor clears the conversation the developer reads. The gate on undelivered work let a session clear
itself on purpose, so a supervisor could erase its results before anybody had looked at them.

## What Changes

- Two blockers after B1-B13, for the supervisor only: B14, the project has deliverables nobody showed the developer; B15,
  its conversation holds text addressed to him with no sign that he saw it.
- They hold in `recycle` and `--apply`, and in the PreToolUse hook of the app's clear. The report says how to resolve them.
- B15 ends by itself `recycle.unread_hold_min` minutes (480; 0: no wait) after the oldest text. `--apply` writes the texts to
  a private file and the new conversation shows them first, checked at the end of its turns.

## The read signal

The app keeps `lastFocusedAt` in its session record: when the session's view last came on screen. A later stamp says a text
was on screen, not that it was read; no stamp does not say it was not. The app's own unread mark is in its window's browser
storage, which cannot be read reliably from outside. So the stamp only shortens the wait, and the texts are always kept.

## Impact

`global/scripts/lib/supervisor/` (new `recycle_unseen.py`; `recycle`, `recycle_apply`, `recycle_hook`, `hook`, `unshown`,
`settings`), the `supervision` config piece and the supervision skill. Nothing changes with `recycle.enabled` off, for the
questions and closing sessions, or when the developer clears a session in the app.
