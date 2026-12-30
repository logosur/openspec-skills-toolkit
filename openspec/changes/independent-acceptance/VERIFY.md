# VERIFY — independent-acceptance

State: `pending` until the proof exists. Tests are in `scripts/toolkit/tests/pieces/`.

| Requirement | Scenarios | Proof | State |
|-------------|-----------|-------|-------|
| IA1 Somebody else | author, launcher, invented, brief dressed up, coached, fork, stopped acceptor, author not found | `test_acceptance_record`, synthetic transcripts and a real repository | pending |
| IA2 Cases first | looks first, only the good path, a case disappears | same | pending |
| IA3 Every item | partial, not met, no real use, evidence that never happened, a right refusal, another version, an instruction | same | pending |
| IA4 One commit | later commit, ticks, task rewritten, rejected and redone, edited record, revert | `test_acceptance_gate` | pending |
| IA5 Red run | tests pass without the code, no changed test, same behaviour | `test_acceptance_strength` | pending |
| IA6 Three figures | unexplained survivor, below threshold, item without a test, another process | same, with reports written by hand, and one real run of the runner | pending |
| IA7 No tool | none declared, missing, crashing, late, unreadable report, own measure changed | same | pending |
| IA8 Where it closes | integrate, bare merge, push, archive, pull request, moved ref, unreadable script, published by others, supervisor's commit, clean merge, everyday work, paused, excluded, check that fails or is late, release, ticks | `test_acceptance_gate`, `test_acceptance_hook` | pending |
| IA9 Exemption | code, cut in pieces, too many | `test_acceptance_gate` | pending |
| IA10 Pending check | archive and release refused, deadline too long | same | pending |
| IA11 His words | words never written, half an order, an order turned into a task | `test_acceptance_record` | pending |
| IA12 Chain | nobody asked, rejected commit offered again | `test_acceptance_gate` | pending |
| IA13 Unproven | a sample | `test_acceptance_strength` | pending |
| IA14 Elsewhere | cloud result, another commit | same | pending |
| IA15 Silence | no answer in time | `test_acceptance_gate` | pending |
| IA16 No cheating | text-only test, no assertions, hidden lines, small sample | `test_acceptance_strength` | pending |
| IA17 Late check | raised twice, seen at last, paused | `test_acceptance_gate` | pending |

## Combinations to run

Rejection then redo by another agent; accepted then one more commit; accepted with a pending check in a paused project;
exempt and accepted commits in one push; two branches merged by the supervisor and pushed together; strength not measured
with an item not proven.

## Real use

| What | How | State |
|------|-----|-------|
| This change | another agent accepts it with the real command, on its own commit | pending |
| A delivery is refused and then passes | supervised session, with the control installed | pending, after installation |
| A late check is raised | the watcher of that session prints it | pending, after installation |
