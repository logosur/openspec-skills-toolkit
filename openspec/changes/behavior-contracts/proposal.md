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
- **New tests** for behaviours that no test held:
  - `detect`;
  - `doctor` changes nothing;
  - each rule of the session sync;
  - the project order;
  - the pause brake's switch notice;
  - the module wiring.
- **Broken behaviour.** Remote Control coming back after a switch is shown by a failing test, in its own commit.

## Impact

- New files under `scripts/toolkit/behaviors/` and new test files.
- Small edits:
  - the gate in `scripts/toolkit/cli.py`;
  - the steps in `.claude/cloud-tests.json`, `scripts/cloud/setup.sh` and `scripts/cloud/full-suite.sh`;
  - a section in `README.md`.
- No product code of `account-switch` or `claude-sessions-sync` changes.
- Any change to the registry escalates to the full cloud suite, because `scripts/toolkit/**` is in `full_on`.
