# GAPS — independent-acceptance

Gaps pending (mejora + apply): 0

Reviewed by two agents that wrote none of it and only read. One made its own cases first and went over the text three times;
the other compared it with the orders. Their last findings are answered here and have not been read by them again.

## What was required and what covers it

| Required | Requirement | Scenarios |
|---|---|---|
| An acceptor that is neither the author nor who launched it, gets the order and the result, and can reject | IA1 | The author accepts its own work; The agent that launched the author accepts; An invented agent; The brief was dressed up; The acceptor was coached; A fork accepts; An acceptor is stopped and another launched; Nobody can be found as the author |
| Cases from the order before the tests are seen; failure and combined cases are not left out by the author alone | IA2 | The acceptor looks first; Only the good path; A case disappears; The author leaves out a combined case |
| One line per item: met, not met, not proven, with evidence of real use | IA3 | Partial acceptance; One item is not met; Met without real use; Evidence that never happened; A refusal is the right result; Evidence from another version; An instruction for agents; Documentation for people |
| A record bound to the exact commit; a later commit invalidates it | IA4 | A later commit; Ticks after the acceptance; A task is rewritten under cover of a tick; Rejected, repaired and accepted; A record edited by hand; A revert in an incident |
| Two critics that try to refute, for features and orders that came back; the three agree | IA5 | A critic finds a fault; A critic that only agrees; One critic is missing; A small fix that came back |
| The acceptor changed once, with a reason, and the first verdict in sight | IA6 | A second change; Replaced without a reason |
| A small fix goes direct, with a short outside check before «done» | IA7 | A small fix is integrated; The short check rejects it; A feature called small |
| Nothing closes without the record, the work of the supervisor included | IA8 | A branch without acceptance; The supervisor's own commit; A clean merge commit; Everyday work; A paused project; An excluded project; Other ways to move the branch; A script that merges; Bringing what others published; The check fails; Letting the supervision go; Ticks close nothing; Published to avoid the check |
| A narrow exemption, declared and counted | IA9 | Code declared trivial; One change cut in pieces; Too many |
| The literal order, typed or spoken | IA10 | Words he never wrote; Half an order; An order turned into a task; The order that was voted; He says it on a call; The order was given in another session; The developer said what it is |
| An owner at every level | IA11 | An order nobody asked to accept; A rejected commit is offered to another acceptor |
| Say what is proven and what is not | IA12 | A sample of faults |

## Where the specification was weaker

| # | Severity | What was missing | Closed in |
|---|---|---|---|
| 1 | high | One checker alone, with no debate | IA5 |
| 2 | high | A failure or combined case could be left out with a reason of its author | IA2 |
| 3 | high | The checker could be changed before it rejected, without limit | IA6 |
| 4 | high | A small fix waited for its acceptance to be integrated | IA7 |
| 5 | high | Evidence from a refused command was invalid, although error cases are demanded | IA3 |
| 6 | high | A revert and documentation for people could never be accepted | IA4, IA3 |
| 7 | high | Pull requests, moved refs, pushes of another branch and releasing the supervision closed work | IA8 |
| 8 | high | The order could be narrowed with a quote, avoided by calling it a task, or arrive rewritten from another session | IA10, D16 |
| 9 | high | Pulling what others published was refused | IA8 |
| 10 | medium | Only typed words were named; most orders are spoken | IA10 |
| 11 | medium | Evidence could come from the installed version, or from printing the text | IA3 |
| 12 | medium | An acceptor that was stopped left no trace | IA1 |
| 13 | medium | Publishing with an unreadable program made commits look like those of others | IA8, D12 |
| 14 | medium | A check that fails or is late let the command pass | IA8, D13 |
| 15 | medium | The state column of `VERIFY.md` invalidated the record | IA4 |

## Still weaker than required

- A commit from elsewhere stays «author not found»; only the independence of the acceptor is proven.
- Commits published from another machine are listed, not stopped (D12). That the reflog always tells the machines apart is assumed, not proven.
- A program that cannot be read is found after it moved the branch, not before.
- Whoever can write the transcripts of the machine can forge an acceptor.
- A bad small fix can be on the integration branch until its check (D18).
- Three agents can miss the same case.
