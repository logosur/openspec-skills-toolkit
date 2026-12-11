# Behaviour contracts

What a piece promised and the tests that prove it. A change can't remove either quietly. If it does, the cloud run
goes red and `./install.sh install` refuses. Not to be confused with `global/contracts/`: those check that a piece
from the override can replace the toolkit's own (Liskov probes).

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

## How the gates fail

- **`check`** (every affected cloud run, the full suite, the installer). It fails when:
  - a behaviour has no test;
  - a named test is missing, skipped or an expected failure;
  - compared with the merge-base, a behaviour or contract disappeared, a behaviour lost a test, or a test lost more
    than half of its assertions.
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
   It goes into `waivers.yaml` and copies the statement and tests it removes.
2. He approves it in a Claude session where he has just written:
   `python3 -m scripts.toolkit.behavior_check approve <id> --note '<his order>'`. It is refused unless he wrote in that
   session within the last 20 minutes. It records a hash of the exact entry in
   `~/.claude/state/behavior-contracts/approved.json`, so changing the entry undoes the approval.
3. The cloud can't see that file, so it reports the waiver as `UNVERIFIED` without failing. The install gate refuses
   until the waiver is approved.
