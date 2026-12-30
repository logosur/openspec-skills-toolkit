# Tasks — message-triage

Requirements: `specs/message-triage/spec.md`. Decisions **D** and facts **F** in `design.md`. Each task ends with its own check.
Suites run in the cloud recipe (`cloud-tests request --affected`). No task edits a file of another piece.

## 1. What is not known yet (before any code)

- [ ] 1.1 In the desktop app, with a throwaway session and invented text, a hook that writes down what it gets: a typed message, one in
      the middle of a turn, a voice message and a notice. Settles F6, F7 and U1. If the app does not run it for a message
      in the middle of a turn, MT1 needs another way in, and the design changes before going on. *Check: `evidence/hook-in-the-app.md`, shapes only*
- [ ] 1.2 Confirm which text `PreToolUse` and `Stop` can bring to the session in the app (F4). *Check: same file*

## 2. Red tests, with a false CLI in the place of the judge

- [ ] 2.1 MT1, MT2: in time, late, missing, hung, without login, bad JSON; senders; no judge inside the judge
- [ ] 2.2 MT3, MT4, MT5: context, several requests, agreement, disagreement, hold at the end, reason of the session
- [ ] 2.3 MT6, MT15: with and without the vote, with and without the ledger, both by a false command
- [ ] 2.4 MT7, MT8, MT9, MT10, MT11, MT12: versions refused and accepted, comparison, holds, what is never held, a broken module
- [ ] 2.5 MT13, MT14: tools outside the list, project without a lock, 24 hours, proof in the transcript, exemptions
- [ ] 2.6 MT16, MT17, MT20, MT21: off, observe, taken out against a home that never had it, mentions, bounds, permissions, words in logs

## 3. The piece

- [ ] 3.1 Module, configuration (`enabled: false`), settings fragment and contract; the header of the module lists its files (D1, D14)
- [ ] 3.2 Library: whose message it is, private records, bounds, detached call (D2, D12, D13, D15). *Check: 2.1, 2.6*
- [ ] 3.3 Judge: prompt, schema, second model, context (D3, D11). *Check: 2.2, 2.3*
- [ ] 3.4 Command: `status`, `hydrate`, `show`, `answered`, `report`, `off`, `on`, `purge`, `evaluate` (D6, D7). *Check: 2.4*
- [ ] 3.5 Hook: message, acting call, end of the turn (D4, D8, D9). *Check: 2.2, 2.4; median of 150 ms or less for a call that is not held*
- [ ] 3.6 The two gaps of the skill (D10). *Check: 2.5*

## 4. The bar

- [ ] 4.1 An agent that has not seen the prompt writes and labels the invented messages and the pairs (MT18)
- [ ] 4.2 `message-triage evaluate` with the real models over that set, by hand, not in the suite. *Check: the bar of MT19*

## 5. Close in the repository

- [ ] 5.1 Row in `README.md`, registered behaviours, `validate-toolkit.py`, `privacy-check.py`
- [ ] 5.2 The affected suites in the cloud, with none skipped

## 6. Real use

- [ ] 6.1 [prod-verify] In this machine, `mode: observe` for two days: time, cost, share not judged (U3)
- [ ] 6.2 [prod-verify] Local evaluation with at least 200 of his real messages: two agents label apart, a third one settles. An order
      that ended as conversation goes back to 3.3. Nothing of it is committed (U2)
- [ ] 6.3 [prod-verify] `mode: act`. An agent that is not the author reads ten real orders, five of them by voice, against their
      hydrated version and against what was done
- [ ] 6.4 Tell him how to turn it off and take it out, and the date of `review_after`
