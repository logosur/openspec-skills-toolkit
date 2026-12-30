gaps_pending: 0

# GAPS — message-triage (independent review)

> **Date:** 2026-12-30
> **Mode:** A, fifth review (G-08 and the design after the probe), commit c9ab9454
> **Real status:** G-01 to G-14 closed. READY, with two notes; tasks 1.1 to 1.3 still come before any code.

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
| G-08 | High | An order added in the middle of a turn could skip the vote. | Closed: a change also counts for every order that has arrived and has no record (MT14, «Which order a change belongs to» and «Added in the middle of a turn»). | HYDRATED | MT14, MT29, MT27 |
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

## The design after the probe (c9ab9454)

At the prompt only the text decides and nothing is held; from the first acting call the origin in the transcript decides
(MT2, D12). G-04, G-09, G-14 and the never-held list stay closed: MT10, MT13 and the sentence of MT25 are not weakened, and
MT25 now refuses a voice request too. In local transcripts of 20 days, scheduled, headless (`-p`) and session-written prompts
carry no human origin, so none passes as his. A program that types into an interactive terminal is the limit already declared.

## Useful casuistics (notes, not counted)

- N-21 A message in the middle of a turn is found by its text (MT2). Nothing seen or probed says that the text of the record
  is the one the hook got (voice note, pasted block, command). If they differ, that order stays «sender unknown»: listed, never
  held. Add to task 1.1 (e) that the two match, so 1.4 sends the design back if not.
- N-22 MT12 shows the lines when a version is recorded: an order by voice worked under a reason gets none.

Earlier notes: answered or declared.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 0 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 14 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

## Verification (this document)

- **Verified:** by reading the diff fbf55470..c9ab9454 and `evidence/hook-in-the-app.md`; earlier, by reading the diffs 3b8d6242..f5c312bf and adcf528b..ae598c30 (MT25 and MT10 unchanged in the second), `typed_since`, `at_work_since`, and the origin marks of the first
  prompt of local transcripts of 20 days (marks only).
- **Not verified:** how the app marks a message sent into a running session, and a pasted block (task 1.1); what hooks
  receive in the app; the judge's login. No suite or model call was run.

Gaps pending (mejora + apply): 0
