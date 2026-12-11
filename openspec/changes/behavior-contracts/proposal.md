## Why

On 2026-12-11 the developer found that some projects had lost their sessions after an account switch. He gave two
orders:

- «verifica que todo lo que funcionaba antes al cambiar de cuenta, ya funciona igual y no hay regresiones».
- «debes darme garantía que ningun cambio futuro rompa cosas que ya funcoinaban en versiones anteriores».

Until now, a promise lived in rules, skills and test files, and nothing stopped a change from deleting the test that
kept it. His standing preference is that an order ships as a detector, a signal and a gate, not as text alone.

## What changes

- **Registry.** `scripts/toolkit/behaviors/<contract>.yaml` lists each behaviour once, with its id, its statement,
  when it started and its tests. Two contracts are filled in:
  - `accounts`: session sync, project order, detect, the resume kinds, claim, rescue, the message gate and the pause
    brake;
  - `behavior-contracts`: the guarantee itself.
- **Checker.** `scripts/toolkit/behavior_check.py` needs no network. Its unit tests are in
  `scripts/toolkit/tests/test_behavior_check.py`. It fails when:
  - a behaviour has no test, or a named test is missing, skipped or an expected failure;
  - compared with the merge-base, a behaviour disappeared, lost a test, or a test's assertions were removed wholesale.
- **Waivers.** Only the developer can waive one of those failures:
  - an entry in `waivers.yaml` copies what it removes;
  - `approve --note` checks his presence and records a hash of the exact entry in the machine's state.
- **Gates.**
  - Every affected cloud run runs `check` and runs every test of the contracts the change touches. The full suite
    runs both.
  - `./install.sh install` refuses with exit code 5 before writing anything. It compares with the snapshot the last
    install recorded.
  - No merge gate: `design` in `tasks.md` says why.
- **Suite ratchet.** The registry covers only what was listed. The same checker also inventories every test method the
  cloud full suite runs and compares it with the merge-base:
  - a test that is gone, newly skipped or expected to fail, or that lost its assertions is red; a test that only moved
    to another file is a warning;
  - a test skipped before the change is counted, not reported;
  - the same waivers and approvals apply, and the install snapshot carries the inventory.
- **New tests** for behaviours that no test held:
  - `detect`;
  - `doctor` changes nothing;
  - each rule of the session sync;
  - the project order;
  - the pause brake's switch notice;
  - the module wiring.
- **Broken behaviour.** Remote Control after a switch was found weakened. A real switch showed the app links it again
  when a session runs a turn; the idle sessions that run none were the hole. The account-switch fix covers them and the
  registry protects what it promises (`AS-REMOTE-CONTROL` and its siblings).

## Impact

- New files under `scripts/toolkit/behaviors/` and new test files.
- Small edits:
  - the gate in `scripts/toolkit/cli.py`;
  - the steps in `.claude/cloud-tests.json`, `scripts/cloud/setup.sh` and `scripts/cloud/full-suite.sh`;
  - a section in `README.md`.
- No product code of `account-switch` or `claude-sessions-sync` changes.
- `CLAUDE.md` gains one invariant: the check runs green on the machine before a change is merged.
- Any change to the registry escalates to the full cloud suite, because `scripts/toolkit/**` is in `full_on`.
