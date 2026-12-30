# Proposal — feature-or-fix-by-vote

## Why

The three steps (prepare, review, run) are for new features and new specifications. A small one-off change is done
directly. Who says which of the two a piece of work is decides how much control it gets, and today the interested party
says it: a session declares itself support with a sentence, and a supervisor turns a feature into support with another
(`sesion-supervisada.md`, `f6-f9.md`). Nothing compares the sentence with the order, and nothing looks again when the work
grows.

## What Changes

- Before the product changes, three, four or five agents read the order and vote feature or small fix. The majority decides.
- The program collects the order, writes the brief of the voters and counts the votes in their transcripts. A sentence of
  the session does not count.
- The same for the supervisor, for the work it gives to its helpers and for the sessions it opens.
- A small fix that grows past a measured limit is a question again, by the program.
- What the developer types about the role still wins.
- A small fix goes direct: no steps, no figures, and nothing holds its commit or its integration. Somebody else checks it
  afterwards, and until then it cannot be told as done (`independent-acceptance`).

## Impact

- Replaces the routes of `supervised-session-roles` by which a session or a supervisor gives support by itself (SR6 to SR8,
  SR9, SR12, SR18), and changes the marker of a brief: it carries the vote.
- Affected code: `supervisor/work_role.py`, `work_role_cmd.py`, `work_gate.py`, a new `role_vote.py`; configuration piece
  `role-vote`; the texts of the supervision skill that let one alone decide; `panel-de-decision`, which gets a pointer.
- Cost: three short read-only agents for each order that changes a product. None for reading, testing or coordinating.
