# Design — supervision-hierarchy-limits

**Limits of the budget.** 992 subagents of one week: calls 40 / 262 / 507 (median, P95, P99; most 1 465), active minutes 11 /
124 / 230 (most 452), new tokens 0.42 / 3.3 / 6.0 million (most 18.7). An independent count over 966 of them gave 269 and 506
calls. Share that would pass each limit:

| Calls, active minutes, new tokens | Pass one | Reach 75 % of one |
|---|---|---|
| 200, 150, 4 million (the first proposal) | 9.3 % (9.5 % in the independent count), 87 of 92 by calls | 13.5 % |
| 400, 240, 8 million | 2.3 % | 4.4 % |
| **600, 300, 10 million (chosen for `support`)** | **0.5 %** | **2.0 %** |
| 800, 360, 12 million | 0.2 % | 0.8 % |

The count is of each subagent alone, and a mission adds those it launches, so the real share is higher by an amount nobody
has measured. That is why the limit only warns at first. `feature` has no numbers at all: its carriers do not exist yet. It
takes those of `support` times three as a warning, and its own after 20 finished ones.

**What saves first.** At 75 % the carrier is told to commit and to write what is left, in one line of context. So a stop,
when it exists, finds the work saved.

**Loops.** Literal call plus hash of the result, cycles of up to three. Five commands that differ only in a number are not a
loop. The reader of the transcript tail already runs in that hook.

**Frozen checks.** Only the files the finish names that existed at the opening, and the scenarios and proofs of the
specification once approved.

**Trials.** The three scenarios of the first delivery plus two (blind repetition, an act of a hard limit), ten runs each with
the new text and five with the one before. Cap: `eval_max_tokens`, 6 million.

Patterns only, no code: budgets and loops from gemini-cli (Apache-2.0) and deer-flow (MIT), limits of children from openclaw
(MIT), frozen checks from hermes-agent (MIT), trials from orca and superpowers (MIT).
