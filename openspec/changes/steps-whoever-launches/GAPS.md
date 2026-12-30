# GAPS — steps-whoever-launches

Gaps pending (mejora + apply): 0

Reviewed by an agent that did not write the specification, wrote its own cases before reading it and only read. Two rounds.

## What was required and what covers it

| Required | Requirement | Scenarios |
|---|---|---|
| The same steps whoever launches the work, the supervisor and every helper of hers | SW1 | A helper of the supervisor without the steps; The supervisor itself; A helper session |
| Each helper judged for the work it does | SW2 | Two helpers at once; A small fix; An old support |
| The supervisor cannot free itself | SW3 | A feature called a fix; Through the name of a helper |
| A supervisor that only coordinates needs no steps | SW4 | A supervisor that only coordinates |
| Integration without the steps is refused by the program | SW5 | A branch with a bare change; The files were written in the worktree and not committed; A feature branch without a change; Archived on the way; Only a proposal |
| Nothing loosened for child sessions | SW6 | The tests that exist |

## Where the specification was weaker

| # | Severity | What was missing | Closed in |
|---|---|---|---|
| 1 | high | A branch with product files and no change at all was integrated | SW5 |
| 2 | high | A change archived on the way was not looked at | SW5 |
| 3 | high | The supervisor freed itself with the name of a helper session | SW3 |
| 4 | high | A support for a checkout never ended | SW2 |
| 5 | high | A small fix of the supervisor would have needed the three steps: they are for features only | SW1, SW2 and `feature-or-fix-by-vote` |
| 6 | medium | A branch with only a proposal was refused | SW5 |
| 7 | medium | «Nothing changes for child sessions» contradicted the vote | SW6 |

## Still weaker than required

- Of the 41 changes counted in the proposal, nobody has classified which were features. The figure shows that nothing asked, not how many were wrong.
- A run without a conversation is not held while it works. Its branch is refused at the integration.
