# Design — unattended-never-blocks

## D1. The canonical place is the rule about unattended work

It is loaded in every session, so a session that supervises nothing reads it too. The deployment rule keeps what it owns
(the list of hard limits, what an authorization is, how batches are grouped); the supervision references keep mechanics.

## D2. A test in order, not adjectives

"Serious", "important" and "urgent" are named only to say that they are not criteria. The first yes decides: something not
allowed (not done, noted), one of the three early questions (asked now), anything else (decided). Hard limits go first so
that no later question can turn them into a decision. The one exception, an order he gave in this session while he is here, is
written inside that first question: placed later, a reader who stops at the first yes never sees it.

A hard limit needs a sign that can be named and that puts the action in a category of the list. "If it cannot be ruled out"
let a fearful reader stop on anything.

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

## D5. The retry after a denied cross-project send needs his yes to that send

The gate took any dialog answered after the denial. It now reads the newest answered dialog that names the recipient (its
project, its id or its title): a yes opens the send; anything else does not. An answer that cannot be read is not a yes. An
answer that is not a yes is logged `deny-after-no`, not `deny-dialog`, because the ask gate reads `deny-dialog` as leave to
open another dialog. The denial names the word the question must carry and asks for options that start with «Sí» and «No»: a
refusal in unusual words is not recognised.

The name is compared as a whole word, ignoring capitals, accents, hyphens, underscores and spaces; a removed worktree is named
by its project. A short or translated name does not count, and the denial says so and gives the exact name. This wider reading
needs a question that offers a «No», so a dialog that only mentions the project does not count, and it is only for a dialog
opened after the denial: the prior-approval path keeps the strict one, where it would be a loosening.

Read one by one, of the 113 past retries in the local decision log with a dialog after the denial, 91 had a yes that the strict
reading already took. Of the other 22, ten had a dialog about something else, one answer asked for another text, and eleven
were a real yes that did not carry the exact name. The wider reading takes five of those eleven: three seen in the replay, and two
sent to removed worktrees, which the log cannot replay because it keeps only the folder name. The other six used a short name
or a description, and there the session has to ask again with the name.

## D6. Presence is written as the gate implements it

One definition, in the canonical rule. The gate differs in two ways that the rule states: between 3 and 20 minutes it only
recognises a request to be asked or a cross-project send just denied; and a session without a supervisor may open a dialog for
10 minutes after such a denial without any presence check. Neither is changed here.

## D7. Rejected

- Letting an order replace the confirmation of a cross-project send: it relaxes a safety control.
- Denying every dialog while the project has open tasks: a hook cannot tell which ones the answer affects.
- Checking `wrap_up` too: it comes when the turn is already ending, and handing work back there is judged by another guard.

## Limits

A hook does not know whether pending work depends on the answer, whether the reason given is true, or whether what was
launched is what mattered. It does not see a question asked in prose or by voice, the box at the end of a turn or the
permission prompts of the app. For those there is only the rule.
The cross-project gate checks that a question names the recipient, not that it shows the text that is sent.
