gaps_pending: 1

# GAPS — message-triage (independent review)

> **Date:** 2026-12-30
> **Mode:** A, fourth review (G-08 only), commit ae598c30 (earlier: 5299eb23, c851fc2f, f5c312bf)
> **Real status:** G-08 closed for a single order, open for an order that arrives in the middle of a turn. NOT READY.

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
| G-08 | High | **An order added in the middle of a turn can skip the vote.** Fixed at ae598c30: a reason no longer spares it, the vote hangs from the product change (MT14), and role words of a later order do not settle an earlier one (MT27). Left: a change made before the new order has a record counts for the order that opened the turn. A mid-turn order is, by design, asked for at the end (MT13, D8), so its changes all come before its record. If the first order has its vote, role words or OpenSpec change, the second is done, recorded as direct or with a reason, and no vote is asked and nothing lists it. | spec, MT14, scenario «Which order a change belongs to» (spec:367-371); design D8. | FACT | MT14: a change made after an order arrived, and before that order has its record, counts for that order too. Scenario: first order with its vote, second added mid-turn, edit, record at the end: held once and listed. Cost: at most one more hold and one line |
| G-09 | Medium | Scheduled tasks would be judged as his. | Closed. | HYDRATED | MT2 |
| G-10 | Medium | The judge call was neither probed nor bounded. | Closed; login from the app stays UNKNOWN until the probe. | HYDRATED | MT24 |
| G-11 | Medium | The skill guarantee hung from the experiment. | Closed. | HYDRATED | SE4, MT17 |
| G-12 | Medium | An order answered in a dialog was never judged. | Closed, also the origin of a dialog answer (MT23, D12). | HYDRATED | MT23 |
| G-13 | Medium | An order behind a command was skipped. | Closed. | HYDRATED | MT23 |
| G-14 | High | The stop before the first change passed by repeating it. | Closed: denied until a version or a reason, both by program; left open into the next turn (MT10, MT11, MT28). A command or a file opens it and a module error lifts it, so nothing stays stuck. | HYDRATED | MT10, MT13, MT28 |

## Declared as not enforced: accepted for an experiment

- A bad reason: no program can judge it, and he sees each one beside his words.
- Orders carried out in a browser, by publishing, by a connector or by a message: the version is asked at the end. Acceptable
  while he is told (task 6.4 now says it); publishing cannot be undone.

## Useful casuistics (notes, not counted)

- N-20 Since MT14, one turn end can be held for MT11 and the next for MT14, against MT11's «a second end SHALL pass». It still
  ends; say «at most once for each».

N-17 to N-19 are answered (task 6.4, MT27, MT28). Earlier notes N-2 and N-14 to N-16: answered or declared (tasks 1.1, 1.4, 6.4; MT23; D12; "Limits").

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 1 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 13 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

## Verification (this document)

- **Verified:** by reading the diffs 3b8d6242..f5c312bf and adcf528b..ae598c30 (MT25 and MT10 unchanged in the second), `typed_since`, `at_work_since`, and the origin marks of the first
  prompt of local transcripts of 20 days (marks only).
- **Not verified:** how the app marks a message sent into a running session, and a pasted block (task 1.1); what hooks
  receive in the app; the judge's login. No suite or model call was run.

Gaps pending (mejora + apply): 1
