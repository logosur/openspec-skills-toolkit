# Behaviour contracts

What a piece promised and the tests that prove it. A change can't remove either quietly. If it does, the cloud run
goes red and `./install.sh install` refuses. Not to be confused with `global/contracts/`: those check that a piece
from the override can replace the toolkit's own (Liskov probes).

For [acceptance controls](../../../docs/acceptance-controls.md), cite a public requirement with
`source: docs/file.md#AS-DETECT-SWITCH`. The checker protects its section, direct tests and original triggers.
Keep each existing statement and introduction marker stable. Extend the contract with a new id.

## Add a behaviour

Write the test first. Then add an entry to `<contract>.yaml` here, or a new file to start a contract:

```yaml
contract: accounts                      # = the file name
summary: one line
paths: [global/scripts/account-switch]  # globs: a change here runs every test of the contract
behaviors:
  - id: AS-DETECT-SWITCH                # upper-case words joined by -, unique across the registry
    statement: one line a test can fail
    since: "208a9ba 2026-11-26"
    tests: ["scripts/toolkit/tests/pieces/test_x.py::Class::test_method"]
```

Check it locally (light: it reads files, it runs no test):
`python3 -m scripts.toolkit.behavior_check check --base origin/main`.

## The suite ratchet: every other test is protected too

The registry lists what a piece promises. Everything else the toolkit does is protected by its tests, and the ratchet
stops a change from deleting, skipping or hollowing one of them. It needs no registry entry: it compares every test
method the cloud full suite runs with its state at the merge-base.

- **Which tests.** The `SUITE_ROOTS` constant in `behavior_check.py`: the files `scripts/test_validate_toolkit.py` and
  `scripts/test_privacy_check.py`, and `test*.py` under `scripts/toolkit/tests` (only inside packages, as
  `unittest discover` does). These are the roots of `scripts/cloud/full-suite.sh`. A new place that holds tests goes in
  both. A method counts under the class that defines it and under each subclass of the same file; a method a class
  inherits from another module is counted only where it is defined.
- **Red** (the ratchet's findings are `suite: …` lines):
  - a test method of the base is gone (a deleted file loses each of its tests; a file that stops parsing is one red);
  - a test that ran at the base is skipped or an expected failure at the head (`skip`, `skipIf`, `skipUnless`,
    `expectedFailure`, an unconditional `skipTest`);
  - a test's assertions go to none or below half.
- **Warning only.** A smaller drop of assertions; a test that can now skip itself (a `skipTest` call under a
  condition); a test that moved.
- **Moving a test without a waiver.** Keep the class name and the method name, and keep at least half of its
  assertions: the same `Class::method` in another suite file is `moved to <path>`, a warning. Renaming the class or the
  method is a removal.
- **Already skipped is not this change's fault.** A test skipped at the base and still skipped is not a finding. The
  summary counts them: `suite_tests=<n> legacy_skips=<n>`.
- **Once.** A test that a registered behaviour names is reported by its behaviour, not twice.
- **Install.** The snapshot of the last install holds the same inventory (`suite`), and `./install.sh install` refuses
  with exit 5 when a test of it is gone, newly skipped or hollowed. A snapshot from before the ratchet has no `suite`:
  that install only records it.

## How the gates fail

- **`check`** (every affected cloud run, the full suite, the installer). It fails when:
  - a behaviour has no test;
  - a named test is missing, skipped or an expected failure;
  - compared with the merge-base, a behaviour or contract disappeared, a behaviour lost a test, or a test lost more
    than half of its assertions;
  - compared with the merge-base, a test of the suite is gone, newly skipped or hollowed (the ratchet above).

  With `--cloud` it first fetches a base that is a remote-tracking ref (`origin/main`), because a reused cloud runner
  only fetches the commit under test, and exits 2 if it cannot. The summary line names the commit compared with
  (`base_sha=`).
- **`run --base origin/main`** (every affected cloud run) runs every test of each contract the change touches: its
  `paths`, its test files or its registry file. A skipped test counts as a failure. `run --all` is in the full suite.
  It is heavy: in the cloud, or locally with `heavy-job`.
- **`./install.sh install`** exits 5 before writing anything. It runs the static checks and compares with
  `~/.claude/toolkit/behavior-contracts.json`, which records what the last install was checked against. `--dry-run`
  only reports.
- **No merge gate.** A hook on `gh pr merge` would need the network to know what the PR holds, and the merge can be
  done on the GitHub website. The cloud run on the PR and the install gate cover it.

## How the developer waives one

Only he can. An agent may write the waiver but cannot make it count.

1. Write the entry: `python3 -m scripts.toolkit.behavior_check waive --contract C --behavior B [--test ID [--assertions]] --reason '…' --order '<his words>'`.
   It goes into `waivers.yaml` and copies the statement and tests it removes. Only the order of those tests is free.
   For a test of the suite: `waive --suite-test path.py::Class::method [--suite-test …] [--skip | --assertions] --reason '…' --order '<his words>'`.
   It writes one entry per test (`what: suite-test`, `suite-skip` for `--skip`, `suite-assertions` for `--assertions`)
   and refuses a test the base does not have. A test file that does not parse is waived by its path.
2. He approves it in a Claude session where he has just written:
   `python3 -m scripts.toolkit.behavior_check approve <id> --note '<his order>'`. It is refused unless he wrote in that
   session within the last 20 minutes. It records a hash of the exact entry in
   `~/.claude/state/behavior-contracts/approved.json`, so changing the entry undoes the approval.
3. The cloud can't see that file, so it reports the waiver as `UNVERIFIED` without failing. The install gate refuses
   until the waiver is approved.

An agent never approves a waiver for itself. Before merging, run `python3 -m scripts.toolkit.behavior_check check --base origin/main`
on the machine: it reads his approvals, which the cloud cannot.
