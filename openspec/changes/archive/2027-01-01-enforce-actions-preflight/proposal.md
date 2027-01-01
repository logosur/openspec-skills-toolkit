# Proposal — enforce-actions-preflight

## Why

A written rule asked every session to check a workflow before launching it in GitHub Actions. Sessions kept launching the same
workflow again and again, failing each time, for errors a run on the machine would have shown. Text does not stop a launch.

## What Changes

- **Gate.** `hooks/actions-launch-gate` denies starting a run by any route but the launcher: `gh workflow run`,
  `gh run rerun`, the `/dispatches` and `/rerun` endpoints and the tools of a GitHub MCP server, also wrapped or inside a
  script. It denies the launcher to a session, or a subagent, that has not loaded the GitHub Actions skill.
- **Launcher.** `scripts/actions-launch` launches only a published commit that passed the preflight and a check it ran itself
  (or a passed `cloud-tests` run of that commit), and stops the retries of a workflow that keeps failing.
- **Project override.** Piece `actions-launch`: `checks` (declare) and `runner_only` (each entry approved by the owner).
- `cloud-tests build` of an iOS target, which starts a workflow itself, asks the launcher first.
- **After three failures in a row** only the session that holds the project's supervisor lock tries again, each time with a new
  commit and a diagnosis of the last failure, which is logged. Where nobody supervises, any session may 12 hours after it.
- **Off by default.** The gate acts once the machine's config piece says `enabled: true` and its preflight tool is installed.
- `actions-launch doctor`, `actions-launch log` and `actions-launch-gate --self-test`.

## Limits

- The preflight tool is the machine owner's (`preflight` of the config piece). Without it the gate is silent and the launcher
  refuses. A config file that cannot be read leaves the gate off; `doctor` says so.
- The supervisor's attempts have no maximum: each one needs another commit and another diagnosis.
- The gate reads commands and the scripts they run. It does not see a command a program assembles while running, a web page,
  a compiled program, another machine, or a push that starts an automatic workflow (`actions-trigger-gate` covers those).
- Whether a check covers what the workflow does is not provable: only empty ones are refused. That is why a project declares it.
- The retry count is per workflow and branch, read from GitHub. Another branch starts from zero.
- A script of a project that launches a workflow is denied until it calls the launcher.

## Impact

New: `actions-launch`, `actions-launch-gate`, `lib/actions_launch_common.py`, `lib/actions_launch_detect.py`, the config piece
and two contracts. Changed: `project_override`, `cloud-tests build`, the `heavy-jobs` module, its settings and its rule.
