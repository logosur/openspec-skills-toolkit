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
- The line is removed before two questions are compared, or the same line would make different questions look alike. A long
  one wraps, so it goes on while its sentence does: the line before ends in a comma, or without closing punctuation and the
  next begins in lower case. Anything else glued under it is the context of the question and counts. That is a guess, so two
  questions that both carry the line must also look alike without the whole paragraph, up to a blank line or a question.
  When in doubt the question is not a duplicate: asking twice costs less than a question that cannot be asked.

## D5. The retry after a denied cross-project send needs one exact option

The gate took any dialog answered after the denial. A first version read the answer: a question that named the project and an
answer that was not a refusal. A review broke it both ways: refusals in other words passed («Nunca», «Enviar más tarde»), and
so did a yes to another question that mentioned the project («¿Borro la rama vieja de …?»). Reading free text cannot be made
safe by adding words to a list.

So a yes is one thing: the developer chose the option labelled exactly «Sí, enviar a <name>», offered by that question. The
denial prints it, so the session writes the dialog right the first time. The name is the project (that of a removed worktree
too), or «la sesión <recipient>» when it is unknown, because a session title such as «Tests» names nothing. When another recipient of
the session already waits under that name, the literal recipient is added: one label, one recipient. The prior-approval path
uses the same option.

On that path a send must never be easier than before this change. The name in the option is wider than the names the old check
accepted, so the old check stays as a second condition: a question has to name the folder or the id, and each one that does has to
have a yes. And reading only recognised refusals let an old yes outlive a newer «Ni hablar», so the newest answer to a question
that names the recipient decides, whatever its words. An answer about something else that names the project closes the prior yes
too; the cost is one more dialog. The other dialogs opened after a denial are set aside when one opens the send: before, they were
spent with it.

A dialog that opened a send is spent, whatever the options are set to, and opens no other. Recognised refusals remain only to
keep a send closed: a «No» in a dialog without the option is logged `deny-after-no`, not `deny-dialog`, because the ask gate
reads `deny-dialog` as leave to open another dialog.

Cost: no dialog of the past carried this option, so none of the 113 old retries in the local decision log would pass today.
From now on the denial gives the label; a session that opens the dialog before trying the send takes it from the rule.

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
The cross-project gate checks the recipient, not the text: the session that writes the message also writes the question, so
tying the yes to the text would only prove that both agree, and a corrected typo would need another dialog.
