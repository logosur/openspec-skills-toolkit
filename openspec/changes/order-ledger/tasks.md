# Tasks — order-ledger

> **Stopped here on 2026-12-30, not ready: 10 findings open** (`GAPS.md`, second review: G-03, G-05, G-18, G-20, G-27 to G-31,
> G-34). Next step: write the text that closes each one (the matrix proposes it), ask the same reviewer to look only at
> those, and with zero open write `READY-TO-APPLY.md`. Then the red tests. No code exists.
>
> **And one more, learnt after that review:** the first delivery of `supervision-inventory` does not read this ledger, does not
> raise anything about orders and does not fill it; that is a second delivery without a date. D6, D11, OL1, OL5, OL7, OL12 and
> task 4b rest on it. So G-07, G-08 and G-12 of `GAPS.md`, marked closed, are open again: **13 open, not 10**. First decide who
> raises late orders and who fills the ledger: this change, or orders back in the first delivery of the inventory.

- [ ] 1 Red tests: what is an order, typed, spoken and in the middle of a turn; clauses; claims; limits (OL1 to OL3, OL8)
- [ ] 2 Red tests: pending checks, late, silence, announcement (OL4 to OL7)
- [ ] 2c Red tests: left halfway, closed as a question, work from before (OL12, OL13)
- [ ] 2b Red tests: repeated, replaced, contradicted; one project first (OL9 to OL11)
- [ ] 2d Red tests: dialog, image, copy of a conversation, filling that stops, two orders and one claim, reach (OL1, OL3, OL14)
- [ ] 2e Red tests: the cut, what is left out, context that asks, dictated, made by the author (OL2); `results` (OL3); an
  image, two supervisors, two writers, an answer nobody reviews (OL1); a module that declares nothing (OL11)
- [ ] 3 Library, format and command
- [ ] 4 Who fills it (D11), release, record of an installation under observation in `lint` (D5), `rollout.acts` (D14), the installer (D16)
- [ ] 4b With `supervision-inventory`: the same fields, read by its source from a file written by this change
- [ ] 4c With `quiet-automatic-turns`: its reader against the same file. OL3 is not ticked before
- [ ] 5 Contract, module, behaviour registry; reference of the supervision
- [ ] 6 [prod-verify] Owner: the supervisor of this project. One review by an outside agent of the orders delivered before the
  installation (OL13)
- [ ] 7 [prod-verify] An order on a call, without a commit, open and then accepted in a real session
