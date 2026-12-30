# GAPS — feature-or-fix-by-vote

Gaps pending (mejora + apply): 0

Reviewed by two agents that wrote none of it and only read. One made its own cases first and went over the text three times;
the other compared it with the orders. Their last findings are answered here and have not been read by them again.

## What was required and what covers it

| Required | Requirement | Scenarios |
|---|---|---|
| A recorded vote before the product is touched | RV1 | A sentence is not enough; Decided as a small fix; Decided as a feature; Another order arrives |
| The literal order, typed or spoken, kept private and outside the repository | RV2 | Half an order is quoted; Words that were never written; A yes to a proposal; An order with an image; A task while an order waits; Said on a call |
| Three, four or five agents, a tie is a feature, three minutes each, a silent one replaced, none of them the one that works, proven by their transcripts | RV3 | Votes typed by the session; Too few, too many; Counted at a good moment; More votes after a bad result; A brief with an opinion; A voter that does the work; A voter without a clear vote; Two against two; Two or six voters; A voter that hangs |
| Each voter, its vote, its reason and the result by majority | RV4 | Vote again until it fits; The same words months later; A task written in other words; The votes disappear or change; What the record shows |
| The same for the supervisor and for the work given to helpers | RV5 | A helper of the supervisor on a small fix; A brief that only says support; A borrowed vote; A small fix made by a run; More work after the voted text; One piece in two worktrees |
| Opened again by the program when the work grows, with a measured limit | RV6 | The sixth file; Grown in small commits; Many tests; Voted again as a small fix; Split between worktrees; On a branch named like a feature |
| The developer's word wins | RV7 | The developer says that it is small; A word that is not about the role |
| A small fix goes direct | RV8 | From the order to the branch |

## Where the specification was weaker

| # | Severity | What was missing | Closed in |
|---|---|---|---|
| 1 | high | Four votes were forbidden | RV3 |
| 2 | high | A voter that hangs stopped the work, with no limit of time | RV3, D12 |
| 3 | high | A small fix did not go direct | RV8 |
| 4 | high | The moment of counting, or two voters more, chose the result | RV3 |
| 5 | high | The same words months later kept the old result; a task reworded got a new one | RV4 |
| 6 | high | A message with a fix and a feature had one result | RV2, RV4 |
| 7 | high | A normal order that contains the word support was taken as his word on the role; «small fix» was not | RV7 |
| 8 | high | The integration could not find the vote of a branch, nor of a run | RV4, RV5 |
| 9 | medium | Other work could follow the voted text in a brief; nothing said who extends a vote to another worktree | RV5 |
| 10 | medium | A «yes» to a proposal kept the old vote | RV2 |
| 11 | medium | The growth could be split between worktrees; instructions for agents did not count | RV6 |
| 12 | medium | Nothing said whether the vote or the name of the branch wins | RV6, D8 |
| 13 | medium | A piece could be voted under one order and accepted under another | `independent-acceptance` IA10 |
| 14 | low | Attachments; the second vote after growing | RV2, RV4 |

## Still weaker than required

- Which piece of a message a file belongs to cannot be known. What was not voted keeps the order open (`order-ledger`, OL2); it does not hold the voted piece.
- The wishes of the session are kept out of the brief, not out of the choice of model or moment.
- Three agents can agree and be wrong.
