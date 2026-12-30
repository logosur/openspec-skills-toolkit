# Tasks — message-triage

Requirements: `specs/message-triage/spec.md`. Decisions **D** and facts **F** in `design.md`. Each task ends with its own check.
Suites run in the cloud recipe (`cloud-tests request --affected`). No task edits a file of another piece.

## 1. The probe (no code of the piece before it is closed)

`evidence/hook-in-the-app.md` has what is already seen and what is not. The rest is seen with the passive logger, when such turns
happen, or with a throwaway session, a throwaway hook and invented text. Only shapes and results are written down.

- [ ] 1.1 In the app, what is still not seen: (a) if the hook runs for a typed message, a voice one, one in the middle of a turn, typed and by
      voice, and a wake inside a session; (b) if its text has the note of the call; (c) if a pasted block has a mark, in the text and
      in the record; (d) what the hook gets for an image alone and for a skill command with text; (e) if the record is there at the end of
      a turn that called no tool, and at the next event for a message in the middle of a turn, and if the text of
      that record is the one the hook got: plain, by voice, with a pasted block and with a command; (f) the end of `Skill`, and
      what comes when he types the command himself. *Check: the file has a line for each one*
      Open: every line is in the file; (a) to (f) for typed and voice messages in the app are unobserved until the owner writes there.
- [ ] 1.2 Which text `PreToolUse`, `PostToolUse` and `Stop` can bring to the session in the app, and that a second `Stop` passes. *Check: same file*
      Open: seen in headless; in the app only a refusal of `PreToolUse`.
- [ ] 1.3 The call of MT24 started from that hook, by the app: if it logs in, with which account (the one in use, told by a count
      of usage, without writing its name), that it had no tools, that no hook ran in it, that it left no session, its time, and the
      same after a change of account. *Check: `evidence/judge-from-the-app.md`*
      Open: seen from a headless hook. Unobserved: started by the app, and after a change of account.
- [ ] 1.4 Each fact that the probe denies, whichever it is, sends the design back to review before any code: a message of his for
      which the hook does not run, a record that is not there at the end of the turn, a record in the middle of a turn
      with another text (that order would only be listed, never held), a text that does not reach the session, a pasted block without
      a mark, a flag of MT24 that does nothing, a login that fails. *Check: the two files say, one by one, which facts, decisions and
      requirements they confirm or deny, and none is left out*
      Open while 1.1 to 1.3 are: nothing of what was observed is denied, so nothing went back to review.

## 2. Red tests, with a false CLI in the place of the judge

- [x] 2.1 MT1, MT2, MT23, MT24: in time, late, missing, hung, without login, bad JSON; senders; dialogs; commands; what the call has
- [x] 2.2 MT3, MT4, MT5, MT15, MT22: context, stretches, agreement, disagreement, going on, a yes to a proposal, a note to keep
- [x] 2.3 MT6, MT14, MT26, MT27, MT29: with and without the vote piece, votes invented, changed brief, extra agents; with and without the ledger; the role quoted from the order,
      with its «not» cut out, and of another order; product changed under a reason, under nothing, and with an order added in the middle
      Open: neither piece exists yet, so both contacts are assumptions. The ledger is read through `ledger_command` (JSON
      requests with `id`, `text`, `delivered`); the vote piece is taken to act where `supervisor.vote.acts_in(cwd)` says so.
      Set both when `order-ledger` and `feature-or-fix-by-vote` exist.
- [x] 2.4 MT7, MT8, MT9, MT12: versions refused and accepted, comparison, no model at all
- [x] 2.5 MT10, MT11, MT13, MT28: denied each time until a version or a reason, subagents, end held once, merge, push and deploy, middle of a turn, supervisor, everything broken at once
- [x] 2.6 MT16, MT17, MT20, MT21, MT25: off, observe, who turns it, taken out against a home that never had it, bounds, words in logs
      Found: D14 said that `install` without the module removes its hook entries. The installer removed the files and left the
      entries, which then run a file that is not there. It now removes the entries it had added for the files it removes, and
      the folders left empty. `purge` also takes back what the switch wrote (installed configuration, `enabled` and `mode`).

## 3. The piece

- [x] 3.1 Module, configuration (`enabled: false`), settings fragment with its own time limits, and contract; the header of the
      module lists its files (D1, D2, D14)
- [x] 3.2 Library: whose message it is, private records, bounds, detached call (D2, D12, D13, D15). *Check: 2.1, 2.6*
- [x] 3.3 Judge: prompt, schema, second model, context (D3, D11). *Check: 2.2*
- [x] 3.4 Command: `status`, `hydrate`, `show`, `answered`, `reason`, `brief`, `report`, `off`, `on`, `mode`, `purge`, `evaluate` (D4 to D7,
      D14). *Check: 2.3, 2.4, 2.6*
- [ ] 3.5 Hook: message, dialog, skill loaded, first acting call, end of the turn (D4, D8, D9, D12). *Check: 2.5; median of 150 ms or
      less for a call that is not held*
      Open: the 150 ms bar is not met. 40 runs each on a 12-thread machine with load between 10 and 30: interpreter alone
      45 ms; end of turn of a session with no record 70 ms; edit of a session with no record 275 ms; edit after its order
      was hydrated 225 ms; a shell that only reads 208 ms (medians). Every call that is not held goes through the switch
      guard first. To be measured again on an idle machine, and the guard made lighter if it still does not meet it.

## 4. The bar

- [ ] 4.1 An agent that has not seen the prompt writes and labels the invented messages and the pairs (MT18)
      Open: the set exists (198 messages, 38 pairs) and is marked as labelled by somebody else, but nothing shows that
      whoever wrote it had not seen the prompt. It is to be written again by an agent whose brief is MT18 alone, before 4.2.
      `evaluate` refuses the present set for that reason: it has no `labeller_saw_prompt: false`. The field is a
      declaration of whoever writes the set; no program can check it.
- [ ] 4.2 `message-triage evaluate` with the real models over that set, by hand, not in the suite. *Check: the bar of MT19*
      Open: not run. It makes several hundred real calls, above the cap of this work, and may need more than the default
      `max_usd_per_day`: raise it in the private override, then
      `message-triage evaluate --set scripts/toolkit/tests/fixtures/message_triage/set.json`. Until it passes, `act` only watches.

## 5. Close in the repository

- [x] 5.1 Row in `README.md`, registered behaviours, `validate-toolkit.py`, `privacy-check.py`
- [ ] 5.2 The affected suites in the cloud, with none skipped

## 6. Real use

- [ ] 6.1 [prod-verify] In this machine, `mode: observe` for two days: time, cost, share not judged, senders unknown (U3)
- [ ] 6.2 [prod-verify] Local evaluation with at least 200 of his real messages: two agents label apart, a third one settles. An order
      that ended as conversation goes back to 3.3. Nothing of it is committed (U2)
- [ ] 6.3 [prod-verify] `mode: act`. An agent that is not the author reads ten real orders, five of them by voice, against their
      hydrated version and against what was done; and counts the reasons (U6)
- [ ] 6.4 Tell him how to turn it off and take it out, the date of `review_after`, and that a direct order gets a private record,
      not an OpenSpec change, and that an order carried out in a browser, by publishing, by a connector or by a message gets its
      version after the act
