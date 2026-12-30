# GAPS — independent-acceptance

Gaps pending (mejora + apply): 0

Reviewed by an agent that did not write the specification, wrote its own cases before reading it and only read. Two rounds.

## What was required and what covers it

| Required | Requirement | Scenarios |
|---|---|---|
| An acceptor that is neither the author nor who launched it, gets the order and the result, and can reject | IA1 | The author accepts its own work; The agent that launched the author accepts; An invented agent; The brief was dressed up; The acceptor was coached; A fork accepts; An acceptor is stopped and another launched; Nobody can be found as the author |
| Cases derived from the order before the tests of the author are seen | IA2 | The acceptor looks first; Only the good path; A case disappears |
| One line per item: met, not met, not proven, with evidence of real use | IA3 | Partial acceptance; One item is not met; Met without real use; Evidence that never happened; A refusal is the right result; Evidence from another version; An instruction for agents; Documentation for people |
| A record bound to the exact commit; a later commit invalidates it | IA4 | A later commit; Ticks after the acceptance; A task is rewritten under cover of a tick; Rejected, repaired and accepted; A record edited by hand; A revert in an incident |
| The red run | IA5 | Tests that pass without the code; No changed test; Same behaviour, other code |
| Three figures, 100, 95 and 95 per cent, every survivor explained | IA6 | A survivor nobody explained; Below the threshold; Code that runs as another process; An item without a test |
| Tests without a meaningful assertion raise nothing; reading a text is not behaviour | IA16 | A test that only reads a text; Tests without assertions; Lines hidden from the measure; A sample too small |
| Any stack; no tool is «not measured», neither a pass nor a silent block | IA7 | No tool declared; The declared tool is missing or crashes; The piece changes its own measure |
| Nothing closes without the record, the work of the supervisor included | IA8 | A branch without acceptance; The supervisor's own commit; A clean merge commit; Everyday work; A paused project; An excluded project; Other ways to move the branch; A script that merges; Bringing what others published; The check fails; Letting the supervision go; Ticks close nothing; Published to avoid the check |
| A narrow exemption, declared and counted | IA9 | Code declared trivial; One change cut in pieces; Too many |
| A pending real-use check has a deadline and keeps the order open | IA10 | Delivered and not yet seen in use; A deadline is pushed away |
| The watcher raises it, also for the supervisor | IA17 | The deadline passes; Seen in use at last; The project is paused |
| The literal order | IA11 | Words he never wrote; Half an order; An order turned into a task; The order that was voted |
| An owner at every level and one acceptor per ordered piece | IA12 | An order nobody asked to accept; A rejected commit is offered to another acceptor |
| What happens when a level does not answer | IA15 | The acceptor does not answer |
| Say what is proven and what is not | IA13 | A sample of faults |
| Heavy measures in the cloud | IA14 | Measured in the cloud; Measured on another commit |

## Where the specification was weaker

| # | Severity | What was missing | Closed in |
|---|---|---|---|
| 1 | high | Evidence from a refused command was invalid, although error cases are demanded | IA3: each case has its expected exit |
| 2 | high | A refactor, a change without code and a revert could never be accepted | IA5, IA16, IA4 |
| 3 | high | No link between an item and its tests, and no coverage per test | IA6, D6, D7 |
| 4 | high | Pull requests, moved refs, pushes of another branch and releasing the supervision closed work | IA8 |
| 5 | high | The order could be narrowed with a quote, or avoided by calling it a task | IA11, D16 |
| 6 | high | Pulling what others published was refused | IA8 |
| 7 | high | The author could change or remove its own measure, or sample little | IA7, IA16 |
| 8 | high | Documentation for people could never be accepted, and lowered the first figure | IA3, IA6 |
| 9 | medium | Evidence could come from the installed version, or from printing the text | IA3 |
| 10 | medium | Lines marked out of the measure disappeared from it | IA16 |
| 11 | medium | An acceptor that was stopped left no trace | IA1 |
| 12 | medium | Publishing with an unreadable program made commits look like those of others | IA8, D12 |
| 13 | medium | A check that fails or is late let the command pass | IA8, D13 |
| 14 | medium | The state column of `VERIFY.md` invalidated the record | IA4 |
| 15 | low | A pending check needed no reason; tests that do not load counted as red; a paused project had no case | IA10, IA5, IA17 |

## Still weaker than required

- Authors: the record names who made each commit when a transcript of the machine shows it. A commit from elsewhere stays «author not found»; only the independence of the acceptor is proven.
- A program that cannot be read is found after it moved the branch, not before. The commits come out as pending work.
- The watcher raises a late check when it is on guard and the project is not paused. Raising it in its other waits needs an edit of `watch.py`, that belongs to another piece of work.
- Faults may be a sample. The record says how many of how many.
- That the acceptor thinks of every case is not provable. What is proven is that it wrote them first, and that each has its evidence.
