# Proposal — skill-every-session

> **Status:** PROPOSED, 2026-12-30. Documentation only; nothing is implemented.
> **Extends:** `supervised-session-skills` (installed). **Permanent:** it has nothing to do with the switch of `message-triage`.

## Why

The owner has ordered, more than once and to last, that in a project with the skill active every session uses it. The control
installed today does it for a list of tools and only while a supervision lock exists. Two ways remain to work without the skill:

- through a tool that is not in the list: a browser, publishing a page, archiving a session, a scheduled task, a connector;
- in a project where a session works under the skill and there is no lock, or a lock that no longer supervises.

It was first written inside `message-triage`, which is an experiment that can be turned off. A guarantee cannot hang from that, so
it is a change of its own, in the piece that already does the rest.

## What Changes

- `supervised-skills-gate` holds every tool that acts, not a list of them. What it never holds is written instead.
- A project counts as under the skill also when one of its sessions loaded it in the last 24 hours, without a lock. The 24 hours are our value, not his.
- One key, `skill_without_lock`, in the `supervision` piece, on as shipped, for the second part.

## What does not change

Who is exempt, the texts and moments of the present control, the proof in the transcript, the mark `SINSKILL`, and that an error
lets the call pass. The owner of the lock already has its own control (`beat --skill-seen`): nothing is missing there.

## Out of scope

The kind of a message, its hydration and the vote: `message-triage`, `feature-or-fix-by-vote`.

## Impact

`global/scripts/lib/supervisor/child_skills.py`, the matcher in `global/settings/hooks.supervision.json`, the `supervision`
configuration, the contract, the registered behaviours and the tests of that piece.

## Risks

| Risk | What limits it |
|------|----------------|
| The hook runs for more tools | The reading tools of the CLI stay out of the matcher; a session that passed costs one small file |
| A session without a lock starts to supervise because it loads the skill | The text says to take no lock and no pending work, for its own order only |
| A session at work is cut | A project that starts to count holds a session only from its next message |
| `order-ledger` also changes that hook | It adds its own call and this one does not touch the order of the controls; whoever lands second rebases |
