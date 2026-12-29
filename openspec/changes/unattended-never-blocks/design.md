# Design — unattended-never-blocks

## D1. The canonical place is the rule about unattended work

It is loaded in every session, so a session that supervises nothing reads it too. The deployment rule keeps what it owns
(the list of hard limits, what an authorization is, how batches are grouped); the supervision references keep mechanics.

## D2. A test in order, not adjectives

"Serious", "important" and "urgent" are named only to say that they are not criteria. The first yes decides: something not
allowed (not done, noted), one of the three early questions (asked now), anything else (decided). Hard limits go first so
that no later question can turn them into a decision.

## D3. Being present is not a reason to ask

With him in the session the test is the same. A dialog there is for what he asked to choose, or for something he ordered
there that needs his yes. An ambiguous order is executed in its most likely reading, said in one line.

## D4. The control asks for a declaration and checks what it can

The gate runs before the dialog opens, the only moment at which work can still be launched. It cannot decide dependence, so
it demands the line, which makes the session look for independent work and tells him what is running.

- Where: after every other check, on each path that lets a non-questions session ask, the supervisor included.
- `nada` needs a reason. A false reason passes.
- A claim of running work is compared with the transcript of the last two hours: agents, background commands, monitors,
  other sessions, detached or cloud jobs, without a final notice. Nothing found: denied once per ten minutes, so work this
  check cannot see never traps the session. The supervisor is exempt: its work runs in its child sessions.
- The questions session is exempt: asking is its only work.
- Failures, a scan over budget and a missing transcript let the question through.
- The line is removed before two questions are compared, or the same line would make different questions look alike.

## D5. Rejected

- Letting an order replace the confirmation of a cross-project send: it relaxes a safety control.
- Denying every dialog while the project has open tasks: a hook cannot tell which ones the answer affects.
- Checking `wrap_up` too: it comes when the turn is already ending, and handing work back there is judged by another guard.

## Limits

A hook does not know whether pending work depends on the answer, whether the reason given is true, or whether what was
launched is what mattered. It does not see a question asked in prose or by voice, the box at the end of a turn or the
permission prompts of the app. For those there is only the rule.
