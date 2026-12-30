# GAPS — bound-background-work

> **Date:** 2026-12-30
> **Mode:** A (the specification against the brief and the acceptance cases)
> **Real status:** 14 found, 14 hydrated, 0 pending. Seven weaker points stay, declared with their reason.

One reader, the author of the change. An independent check is still owed (`READY-TO-APPLY.md`).

## Requirements of the brief → scenario

| Brief | Scenario or requirement that covers it |
|-------|----------------------------------------|
| No work for hours without a checked justification | "The night of the queue"; requirement "No background work goes on for long…" |
| A. Hard limit on total age for every kind of work, that nothing resets | "Answered all along"; "Requeued at minute 14"; "Requeued after some other work" |
| B. A running test or build is audited; a documented duration raises the limit and never removes it | "Audited, still compiling"; "Three minutes become fifteen"; "A documented duration" |
| C. `correcto` needs measured progress; repeated approval escalates; other verdicts need an action | "Approved again and again"; "A command that prints the same for ever"; "Stuck, and nothing done"; "Stopped only on paper" |
| D. An idle session with queued work is told early, with the holder; `other-work` is checked | "The night of the queue"; "Nobody works"; "Real work goes on" |
| E. The supervisor's turn, and one read-only listing | "A turn that ends with an answer owed"; "A queued command of a child" |
| F. Failures visible, never a wedged session, folders outside a repository | "The watcher crashes"; "Outside a repository" |
| G. What is right today stays | requirement "Quiet when there is nothing to say"; "A session the owner drives" |
| H. A check that depends on no session | "The supervisor is dead"; "Solved in time" |
| Listing of the whole machine that supports the final test | requirement "Every task can be listed…" |

## Methodology

| Iter | Focus | Result |
|------|-------|--------|
| **1** | The older change against the brief | G-01, G-02 |
| **2** | Acceptance cases T, Q, B, S and I one by one | G-03 to G-10 |
| **3** | Quiet cases and the combination rules | G-11 to G-13 |
| **4** | Recorded reviews of real sessions, as measured by the audit | G-14 |

## Consolidated matrix

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | Critical | A running test had an exemption without any limit | `detect-stalled-child-agents`, scenario "Long test": 40 minutes and nobody told; two tests asserted it | HYDRATED | "Only a test or build that executes now…"; the scenario is corrected there |
| G-02 | Critical | Any concrete sentence approved a task, without end | 17 approvals in a row for one task; 96 % of the recorded reviews say `correcto`; replayed in `test_background_replays` | HYDRATED | "Approved again and again" |
| G-03 | High | `REVIEWLATE` needs a missing review, so a recorded one silenced the supervisor | `reviews.poll` | HYDRATED | "The supervisor audits by total age" |
| G-04 | High | A command launched by a helper just after a review had up to 30 minutes | case S5; the clock was only the helper's | HYDRATED | "A command inside a helper" |
| G-05 | High | Cancelled and requeued after more than 15 minutes was a new task | case Q11; the first text of D1 | HYDRATED | "Requeued after some other work" |
| G-06 | High | The supervisor's own approval without progress left no trace | case B6 | HYDRATED | "Approved by the supervisor without progress" |
| G-07 | Medium | A queue whose holder is dead was told as a queue | case Q10 | HYDRATED | "The queue itself is broken" |
| G-08 | Medium | A decision could be renewed for ever with new words | D5 | HYDRATED | D5: two void decisions, and only the end counts |
| G-09 | Medium | Several tasks due together had no scenario | cases S4 and S9 | HYDRATED | "Several at once" |
| G-10 | Medium | A dead watcher that says nothing was not a failure | case I5 | HYDRATED | "A broken watcher is visible" |
| G-11 | Medium | A session the owner drives was only in the owner's notice | case N10 | HYDRATED | "A session the owner drives" |
| G-12 | Medium | A test seen executing with hidden output fell under two rules | rules 3 and 5 of the combinations | HYDRATED | D11, D13 |
| G-13 | Low | The same words twice while the work advances: two rules disagree | rules 3 and 6 | HYDRATED | D11 |
| G-14 | High | No figure of false alarms on healthy long work | nothing measured it | HYDRATED | `VERIFY.md`, check V-12 |

## Weaker than the brief, on purpose

Each one has its reason in `design.md`, D11. None is counted as covered.

| Point | What is weaker |
|-------|----------------|
| T8 | a stuck test that uses CPU or hides its output reaches the supervisor at 45, not at 30; its name is not parsed |
| Goal | new results are measured; that they are the ones the goal needs is only what the reviewer writes |
| Rule 6, supervisor's own tasks | nobody but the owner can be told, at 60; until then the listing shows it |
| Q8 | "no other place can run it" is written, not verified |
| N7 | a service is listed; whether it still answers is not measured |
| B12 | an open dialog keeps its existing signals; nothing is added |
| S1, S8, S10 | not claimed: existing signals, listed orphans, and a simulated jump of the clock |

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 0 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 14 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

Gaps pending (mejora + apply): 0

## Verification (this document)

- **Verified:** the evidence of G-01 to G-05 was read in the code or replayed on it; the rest, on the acceptance cases.
- **Not verified:** the counts of recorded reviews (G-02) come from the audit, not from this reader.
