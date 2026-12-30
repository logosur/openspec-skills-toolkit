# Proposal — message-triage

> **Created by:** `/prepara-tarea message-triage`, 2026-12-30
> **Status:** reviewed, no gap pending; see `READY-TO-APPLY.md`. Documentation only; nothing is implemented.
> **Kind:** experimental, off by default, made to be removed when the desktop app no longer needs it.
> **Related:** `order-ledger` and `feature-or-fix-by-vote` (both in review, not merged), `supervised-session-roles`, and
> `skill-every-session`, that takes out of this experiment the permanent guarantee that every session uses the skill.

## Problem

The owner talks to the sessions, often by voice. One message can hold a thought, a question, a fix and a new feature. Today
the active session alone decides what it was, and it fails in three ways:

- it works on something that was only talk, or answers with words something that was an order;
- it takes a new feature as a small fix, or the reverse;
- it starts from the raw words of a dictation, and builds something near to what was asked.

## Current behaviour

- With `session_roles` on, any message that is not one of a closed list of "go on" words counts as a new order
  (`work_gate.py:352`). Nothing tells talk from an order.
- Nothing writes down what the session understood before it acts, so nobody can compare it with the words.

## Expected behaviour

- Each message of the owner in a project under the skill gets a kind from a low-cost model that did not write the answer:
  conversation, direct order, feature, or doubtful. A doubt goes up to a stronger model. What stays in doubt is an order.
- What he answers in a dialog and what he writes behind a skill command count the same. Scheduled tasks, notices and other
  sessions never do.
- An order is worked from a hydrated version: requirements, how to see each one met, what is not asked, doubts. It is as long
  as the order deserves. The literal words stay beside it and win. A model that did not write it compares the two.
- Small fix or feature is still decided by three to five agents. The cheap model only proposes, and the two are compared.
- Where the vote piece does not act, a program reads in the transcripts that the agents were launched and what they voted.
- No file is changed for an order until its version exists, or a reason that the session writes and he sees. The end of the
  turn asks once. Neither needs a model. Nothing here can stop a session for good, nor touch a merge, a push or a deploy.
- One key turns all of it off, and only he turns it: in his terminal, or with a typed sentence that asks for it. Leaving out one module takes it out of the machine.

## In scope

One module, `message-triage`: a hook, a command, a library, a settings fragment, a configuration piece, a contract and tests.

## Out of scope

- The order of the requests, when each is finished, and what was said on a call and never delivered: `order-ledger`.
- That every session loads the skill: `skill-every-session`. Turning this off does not change it.
- The vote itself, where its own piece acts: `feature-or-fix-by-vote`.
- The steps of a feature before the product is touched: `supervised-session-roles`, already installed.
- Any edit in the files of those pieces, in the supervision library or in the skill.
- Rewriting or replacing his message. The session always gets his words.

## Impact

- A message waits up to 6 seconds for its kind, and then goes on without it. The pilot took 2.6 s in the median.
- About one thousandth of a dollar at list price for each message, and up to about two hundredths when the stronger model is
  asked. It is paid with the usage of the plan. There is a daily bound.
- The first change of an order waits until the session has written what it understood, or why not.

## Risks

| Risk | What limits it |
|------|----------------|
| An order is taken as talk | Two models have to agree on "conversation"; the end of the turn is held once; the bar is zero in the labelled set |
| Talk is taken as an order | It costs tokens, not work: a one-line reason opens it |
| A session gives reasons by habit to skip the version | Each one is said to him and listed beside his words; the real use counts them (U6) |
| A machine text is taken as his order | Known openings are dropped; the rest holds only with a human origin in the transcript |
| The judge is slow, down or out of usage | The message goes on, marked "not judged", and counts as an order |
| Hydration changes the meaning | A comparison by another model; the literal words win |
| It is hard to take out later | No edit in other pieces; the removal is a test |
| Holds annoy more than they help | `mode: observe` measures without speaking or holding; `message-triage report` counts |
