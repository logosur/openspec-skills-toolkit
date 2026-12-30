# Proposal — quiet-automatic-turns

## Problem

Whoever orders the work wants to hear only what matters, and wants what he hears to be true. Today a session tells him each
step, on its own and aloud during a call; the same news comes again by three other ways (the periodic report, the report of
the hour, desktop notices); and the word that says «finished» is written by the same session that did the work.

## Current behaviour

- `contar-lo-justo.md` tells every session to say little, and nothing checks it. Its only test looks for the file name in
  `core.yaml`. In one night two sessions wrote 62 and 27 visible texts in turns nobody had opened by hand.
- A rule loaded once does not reach the session at the start of each automatic turn, nor after a compaction inside one.
- Several texts of ours ask for a line about what is being done. The hook of the first version of this change did too: it
  asked for «one word at most», and a session reads that as a word it owes.
- The report reaches the chat by two Stop blocks and the desktop by a third path, also where the reports session is off.
- Every sender shows its own desktop notices. Several say that nothing has to be done, and a new one can cover an old one.
- `Terminado:` is accepted with no proof.

## Expected behaviour

- A turn that he did not open ends in silence, unless one of five declared matters is true. Each is told once, in two sentences.
- A turn that he opens gets a full answer. Hours of work after that answer are as quiet as an automatic turn.
- `Terminado:` needs an acceptance recorded by somebody else, with the words of that record. Without a way to know, it is shown
  as unproven until a written date, and is a breach from it.
- A result that was accepted and nobody told is asked for: silence does not make him ask.
- A desktop notice is a result, a problem or a decision. A problem or a decision stays until he acknowledges it or it ends.
- Who breaks it hears it, and a record that any process can read keeps it, the supervisor's too.

## What changes

- **`quiet-turns` hook**: `UserPromptSubmit` and `SessionStart` after a compaction, the order of each turn; `Stop`, the record.
- **`quiet-turns count`**, read only: texts, exceptions, breaches, unproven claims and notices, per session and period.
- **Follow-up**: its own count at its next automatic turn; its supervisor from the second notice in a day; `breaches.jsonl`.
- **`quiet-turns` configuration**: the projects where it acts and the desktop notices. It ships still.
- **Our own texts** stop asking for a visible line in an automatic turn.
- **`desktop_notices`**: one way out for the desktop notices of the toolkit, with their kind.
- **`status_report_to_disk`**: an option, off by default, that leaves the periodic report on disk.

## Out of scope

- Who accepts an order, and the ledger where it is recorded: `independent-acceptance` and `order-ledger`. Here it is only read.
- What a separate process does with the breach records: `supervision-inventory`.
- The dialogs and the question gate; no text here becomes a question.
- The reminder the app adds after a silence. It has no documented switch; the order answers it.
- The modules another change is editing: `reviews`, `stalls`, `waits`, `watch`, `machine_queue`, `fairness`, `settings`.
- `orders[].results` in the ledger: asked of `order-ledger`, that owns the format.
- Any gate or permission. No Stop is blocked to have a message rewritten.

## Acceptance

Each scenario of the spec, with the proof and the state that `VERIFY.md` gives it. Real use is accepted apart, by somebody other
than the author: seven days in a row, three projects at once or more, nights and a restart included.
