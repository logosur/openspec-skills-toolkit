# Tasks — supervision-inventory

> **Next step** (paused on 2026-12-30, nothing running): the independent judge reads the narrowed specification and design. Then one
> implementer takes 2.1 to 3.6 in order. The tests committed in `test_inventory_*.py` were written for an older text: they are
> rewritten in 2.1 to 2.4 from the rows of `VERIFY.md`, not extended.

- [x] 1. Proposal, specification, design, verification plan and independent gap analysis.

## First delivery: find what hangs, and raise it

- [x] 2.1 Failing tests of the sources, one planted thing for each case (`test_inventory_sources`)
- [x] 2.2 Failing tests of the rules (`test_inventory_rules`)
- [x] 2.3 Failing tests of the pass and the memory (`test_inventory_pass`)
- [x] 2.4 Failing tests of the wiring and the command (`test_inventory_wiring`)
- [x] 3.1 `sources/__init__.py`, `rules.py`
- [x] 3.2 `sources/sessions.py`; helpers and processes as rows are out (design D13, border)
- [x] 3.3 `memory.py`, `run.py`: isolation, limits of time, lock, coming back
- [ ] 3.3b `together` (V-39, V-40)
- [x] 3.4 `output.py` and `supervisor-lock inventory`
- [ ] 3.5 The calls from `watchdog.py`, `watch.py` (with both lists of signals) and `hook.py`
- [x] 3.6 Configuration, signal and deadline tables of the skill, behaviour contracts
- [x] 4.1 `skill-lint`, `validate-toolkit`, `privacy-check`, `behavior_check`, focused tests
- [x] 4.2 One pass over a real machine, read only, with a temporary state folder: time, rows, every alarm explained
- [x] 4.3 Full suite in the cloud. Owner: the supervisor. Full cloud run of 2027-01-01: 9,826 tests; its only two reds were a sample message without the mark of the app, corrected in c2cbad9f. Installed.
- [ ] 4.4 [prod-verify] 48 hours in shadow, then `on` in one project (design D9). Owner: the supervisor; judged by somebody who is
  not the author

## Second delivery: a change of its own, after 4.4

- [ ] 5. Specify `supervision-inventory-owed` with what this one left out:
  - containers, the queue of heavy work, cloud runs and cloud sessions as sources
  - the orders of the owner, from the ledger of `order-ledger`, with the dates of their facts; sessions at rest that owe something
    - its format (its design D3 and D6): `progress_at`, `held_by`, `asked_at`, `checks` (`id`, `due`), `wait_until`, `subproject`;
      `filled_at` older than 15 minutes is unknown, not "no orders"; `replaced` closes; a late check of an `answered` order is raised
    - until then that change fills its ledger and raises its own signals: nothing here does
  - a new try keeps the age of the work; what was stopped owes a replacement or an account, except what the owner stopped himself
  - the same error in three different works is one alarm, and their relaunches are held
  - the task that wakes supervisors as a step before the owner; what the owner acknowledges is quiet for a day, with proof that it
    was the owner; an approved configuration
  - a false alarm a day that proves the whole path, marked as such, whose last step is only checked
  - which change removes leftovers in the safe cases; which signals of today are retired, each with its date and the delta of the
    specification that asks for it
