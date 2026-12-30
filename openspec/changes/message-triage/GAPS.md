gaps_pending: 1

# GAPS — message-triage (independent review)

> **Date:** 2026-12-30
> **Mode:** A, third review, commit f5c312bf (earlier: 5299eb23, c851fc2f)
> **Real status:** G-04 and G-14 closed. G-08 still open by another door. NOT READY.

Paths: `spec` = `specs/message-triage/spec.md`; `skill` = `../skill-every-session/specs/skill-every-session/spec.md`;
`lib/` = `global/scripts/lib/supervisor/`.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| 1 | MT25 and D16 against `typed_since` and the origin marks of local transcripts | G-04 closed |
| 2 | MT27, and every way an order can change the product without a vote | G-08 open through MT28 |
| 3 | MT10, MT11, MT13, MT28: rule or advice, stuck sessions, work under way | G-14 closed |
| 4 | Declared limits against the orders | notes only |
| 5 | Stop check | No further gap that counts |

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence | Status | Req |
|----|-----|-----|----------|--------|-----|
| G-01 | Blocker | Talk judged as an order held the session for good. | Closed: a reason always opens (MT28), the end is held once. | HYDRATED | MT11, MT28 |
| G-02 | Blocker | A version could be impossible to accept. | Closed at c851fc2f; MT28 adds the reason. | HYDRATED | MT3, MT4, MT8 |
| G-03 | Blocker | A message during work stopped that work. | Closed: merge, push, deploy and work under way never held (MT13). | HYDRATED | MT10, MT13 |
| G-04 | Blocker | A held session could switch the module off. | Closed: a typed sentence that names piece and action, pasted blocks, questions, negations and dialogs out (MT25, D16). In local transcripts a scheduled prompt and one written by another session carry no human mark; only a fork copies one, with his history. | HYDRATED | MT25 |
| G-05 | Blocker | MT13 denied `Skill` and `AskUserQuestion`. | Closed. | HYDRATED | MT13, SE1 |
| G-06 | High | An order could be answered with words and the turn closed. | Closed. | HYDRATED | MT5, MT11 |
| G-07 | High | "Only continues" skipped everything. | Closed. | HYDRATED | MT15, MT19 |
| G-08 | High | **A reason skips the three-to-five vote.** Quoting is fixed (MT27). But the vote is asked of "a version recorded as direct"; an order worked with a reason has no version. The session writes one line, edits the product, and no vote is asked, the end is not held and nothing lists it as direct without a vote. It decides alone. | spec:345-348 (MT14) against MT28 (spec:662-666, "in place of the version") and MT11 (spec:262-264, held only with neither). | FACT | MT14: an order that changes the product under a reason, with no vote and no role words, is «direct without a vote»: end held once and listed. Scenario: reason, edit, turn end |
| G-09 | Medium | Scheduled tasks would be judged as his. | Closed. | HYDRATED | MT2 |
| G-10 | Medium | The judge call was neither probed nor bounded. | Closed; login from the app stays UNKNOWN until the probe. | HYDRATED | MT24 |
| G-11 | Medium | The skill guarantee hung from the experiment. | Closed. | HYDRATED | SE4, MT17 |
| G-12 | Medium | An order answered in a dialog was never judged. | Closed, also the origin of a dialog answer (MT23, D12). | HYDRATED | MT23 |
| G-13 | Medium | An order behind a command was skipped. | Closed. | HYDRATED | MT23 |
| G-14 | High | The stop before the first change passed by repeating it. | Closed: denied until a version or a reason, both by program; left open into the next turn (MT10, MT11, MT28). A command or a file opens it and a module error lifts it, so nothing stays stuck. | HYDRATED | MT10, MT13, MT28 |

## Declared as not enforced: accepted for an experiment

- A bad reason: no program can judge it, and he sees each one beside his words.
- Orders carried out in a browser, by publishing, by a connector or by a message: the version is asked at the end. Acceptable
  while he is told; publishing cannot be undone. See N-17.

## Useful casuistics (notes, not counted)

- N-17 Task 6.4 tells him that a direct order gets a private record, not that these orders get their version after the act.
- N-18 MT27 takes the sentence "for that order or after it": role words said later about another order settle the earlier one.
  A later message that is itself an order should not count for another.
- N-19 MT28 lists a reason "until he has seen the list": nothing says how the program knows he saw it.

Earlier notes N-2 and N-14 to N-16: answered or declared (tasks 1.1, 1.4, 6.4; MT23; D12; "Limits").

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 1 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 13 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

## Verification (this document)

- **Verified:** by reading the diff 3b8d6242..f5c312bf, `typed_since`, `at_work_since`, and the origin marks of the first
  prompt of local transcripts of 20 days (marks only).
- **Not verified:** how the app marks a message sent into a running session, and a pasted block (task 1.1); what hooks
  receive in the app; the judge's login. No suite or model call was run.

Gaps pending (mejora + apply): 1
