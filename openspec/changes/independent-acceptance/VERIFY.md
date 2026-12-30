# VERIFY — independent-acceptance

State: `pending` until the proof exists. Tests are in `scripts/toolkit/tests/pieces/`.

| Requirement | Scenarios | Proof | State |
|-------------|-----------|-------|-------|
| IA1 Somebody else | author, launcher, invented, brief dressed up, coached, fork, stopped, author not found | `test_acceptance_record`, synthetic transcripts and a real repository | pending |
| IA2 Cases first | looks first, only the good path, a case disappears, the author leaves one out | same | pending |
| IA3 Every item | partial, not met, no real use, evidence that never happened, a right refusal, another version, an instruction, documentation | same | pending |
| IA4 One commit | later commit, ticks, task rewritten, rejected and redone, edited record, revert recorded and not recorded, same files integrated and never accepted | `test_acceptance_gate` | pending |
| IA5 Critics | one finds a fault, one only agrees, one that saw the verdict first, one missing, a small fix that came back | `test_acceptance_record` | pending |
| IA6 Changed once | second change, no reason, first verdict kept, new set of three, the supervisor accepts by itself | same | pending |
| IA7 Small fix | integrated and open, asked for by itself, late, called feature by the vote and integrated, rejected afterwards, no failing test, a feature called small | `test_acceptance_gate` | pending |
| IA8 Where it closes | integrate, bare merge, push, archive, pull request, moved ref, unreadable script, published by others, supervisor's commit, clean merge, everyday work, paused, excluded, check that fails or is late, release, ticks | `test_acceptance_gate`, `test_acceptance_hook` | pending |
| IA9 Exemption | code, cut in pieces, too many | `test_acceptance_gate` | pending |
| IA10 His words | never written, half an order, spoken, another session, turned into a task, with a vote and without | `test_acceptance_record` | pending |
| IA11 Chain | nobody asked, rejected commit offered again | `test_acceptance_gate` | pending |
| IA13 Discussion | withdrawn, kept against two, two against one, not answered, a message outside the program | `test_acceptance_record` | pending |
| IA14 No commit | audit, explanation, cleaning, changed afterwards, evidence missing | `test_acceptance_record` | pending |
| IA12 Unproven | a sample, nothing tried | `test_acceptance_strength` | pending |

## Combinations to run

Rejection, then redone and accepted by three; accepted then one more commit; accepted with a pending check in a paused
project; a small fix and a feature in one push; two branches merged by the supervisor and pushed together; strength not
measured with an item not proven; a critic that disagrees after the acceptor was replaced; an order with a part that is a
commit and a part that is an explanation; a hung critic during the discussion.

## Real use

| What | How | State |
|------|-----|-------|
| These five changes | an acceptor and two critics, with the real command, on their own commit | pending |
| Planted faults | five deliveries that look complete and are not, made by somebody else; the acceptors do not know | pending |
| Five real orders | followed from his words to the accepted commit | pending, after installation |
| A delivery is refused and then passes | supervised session, with the control installed | pending, after installation |
