# Tasks — order-ledger

> **State on 2026-12-30: ready to apply.** The ledger raises its own signals and fills itself until the second delivery of
> `supervision-inventory` (D6, D11). The order of the requests is new (OL15 to OL20). No finding is open
> (`READY-TO-APPLY.md`). Tasks 1 to 5 except 3d have their code and tests; nothing was installed or run in a live session.
> The rest waits for other changes or their owners (3d, 4b to 4f) or for an installation (6, 7). Pending by D22: the host
> documents text in the middle of a turn, and it was not observed.

- [x] 1 Red tests: what is an order, typed, spoken and in the middle of a turn; clauses; claims; limits (OL1 to OL3, OL8)
- [x] 2 Red tests: pending checks, late, silence, announcement (OL4 to OL7)
- [x] 2c Red tests: left halfway, closed as a question, work from before (OL12, OL13)
- [x] 2b Red tests: repeated, replaced, contradicted; one project first (OL9 to OL11)
- [x] 2d Red tests: dialog, image, copy of a conversation, filling that stops, two orders and one claim, reach (OL1, OL3, OL14)
- [x] 2e Red tests: the cut, what is left out, context that asks, dictated, made by the author (OL2); `results` (OL3); an
  image, two supervisors, two writers, an answer nobody reviews (OL1); a module that declares nothing (OL11)
- [x] 2f Red tests: the fixture of planted sequences with its expected orders, before anything else of this row; the place, what
  moves it and what cannot (OL15, OL16); talk of a call, with the shape of F4 (OL17); before answering and closing (OL18); the
  line (OL19); the sentence that must not be there (OL20). The first one says whether the host takes text in the middle of a
  turn (D22)
- [x] 2g Red tests: signals in every wait that hold nothing (OL5, OL7, OL12); division and withdrawal (OL2); record of the
  installation (OL6); states of a control and a refusal that nobody declared (OL11); standing orders of any age (OL14)
- [x] 3 Library, format and command
- [x] 3b The place: brief of the reader with the rules of D17, `orders place`, `orders line`, `orders answering`, `orders.may_begin`,
  and `orders_gate`, that also acts for the owner of a lock (D22)
- [x] 3c `refusal(control, text)` and its exits, the names of what `work_gate` and `child_skills` refuse today, the list of files not
  changed yet, the file of declared names, the search by form, the installer (D16)
- [ ] 3d With `steps-whoever-launches` and `feature-or-fix-by-vote`: `request` in the record of a piece, written by the vote and by
  the brief (D19). For the owner of a lock it needs the record by checkout of `steps-whoever-launches` (SW2) first: today `role`
  refuses that session. OL15 and OL18 are not ticked for the supervisor before
- [x] 4 Who fills it (D11), release, record of an installation under observation in `lint` (D5), `rollout.acts` (D14), the installer (D16)
- [ ] 4b With `supervision-inventory`, in its second delivery and not before: the same fields, `raised_by`, `replaced` as a closed
  row. This change does not wait for it
- [ ] 4c With `quiet-automatic-turns`: its reader against the same file. OL3 is not ticked before
- [ ] 4d Asked of the owners of those files. In `watch.py`: `machine_events` asks `orders.events(project)` in every wait, and
  `ORDER_LATE` is in `GUARD_EVENTS` and in the table of signals; OL5, OL7 and OL12 are not ticked before. In `hook.py`: the end
  of the turn of the owner of a lock calls `orders_gate`; OL18 and OL19 are not ticked before
- [ ] 4e Owner: who keeps the private configuration. The sentence of D26 in the skill and in the global rule that speak of what
  goes first. OL20 is not ticked before
- [ ] 4f In `feature-or-fix-by-vote`: the brief of the voters takes its list from `orders list --for-vote` (D25), and a replacement gives
  the two stretches (OL10). OL14 is not ticked before
- [x] 5 Contract, module, behaviour registry; reference of the supervision
- [ ] 6 [prod-verify] Owner: the supervisor of this project. One review by an outside agent of the orders delivered before the
  installation (OL13)
- [ ] 7 [prod-verify] An order on a call, without a commit, open and then accepted in a real session
