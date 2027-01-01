# Feasibility (tasks 0.x)

## 0.1 Model change of a session the caller did not start

Not run yet. It needs a turn the developer drives in a questions session. It settles only who performs «Pasarlas a Sonnet» (group 4). Groups 1 to 3 do not depend on it.

## 0.2 Reserve-provider runs in usage-watch `calls/` (checked 2026-12-21 on the machine, read-only)

- **Source.** Each call row carries `model`, `kind` (main, subagent, advisor), `session`, `turn`, `loc` (transcript path and line), token fields (`in`, `out`, `cr`, `cw5`, `cw1h`, `ctx`) and `ts`. `loc` always points under `~/.claude/projects`: usage-watch reads only the local transcripts there.
- **Before the sandboxed launcher (2026-12-07 to 2026-12-09).** Reserve runs wrote their transcripts under `~/.claude/projects/<worktree folder>`, so 1,888 calls with `model` = `glm-5.4` appear, mixed with plan calls.
- **Since the sandboxed launcher.** Runs keep their state in a private clone under the system temp directory (`isolation.json`: `clone` under `/tmp/fallback-runs-<uid>/`) and leave no transcript under `~/.claude/projects`. No call of a non-Claude model appears after 2026-12-09, although runs ran on 13-12, 14-12 and 21-12.
- **Consequence for D3 (task 2.2).** Calibration pairs plan readings with plan usage. The filter must keep only Claude model ids (`claude-*`) and drop any other model, for the old rows. Sandboxed runs need no filter because they never reach `calls/`. A Claude model served by a reserve provider (a provider that exposes Claude ids) would not be told apart by `model` alone. Today that provider also runs only inside the sandbox, so it never reaches `calls/`. If that changes, the filter needs the run marker, not the model.
- **Account attribution without gaps.** Not checked here. Rows carry no account id. Attribution has to come from the account-switch timeline matched by `ts`, which task 2.1 records with each reading.
