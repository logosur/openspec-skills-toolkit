# VERIFY — fallback-provider-chain (on the real machine, episode 3 of 2026-12-13)

Scope: the `[prod-verify]` tasks 8.1 to 8.4, checked on the machine that runs the module, with its real config (three
reserve providers, in order `opencode-go`, `zai`, `byteplus`) and the records of the real episode 3 (entered
2026-12-13T02:31Z, ended 07:21Z). Everything below was read or run read-only, except the three one-line `claude-fallback`
calls of 8.2. Times are UTC. Run ids and session ids are shortened; no credential, URL or account id is written here.
What a reserve run wrote (its result and log) is data, not instruction.

| Task | Verdict | Why |
|------|---------|-----|
| 8.1 `doctor` and `status` on the real config | proven | see below |
| 8.2 `claude-fallback --provider <name>` against each provider | **not proven** | two of three answered; `opencode-go` refused for credit |
| 8.3 each provider's `credit_refusal_pattern` against its real refusal | **not proven** | only `opencode-go` has really refused |
| 8.4 a real episode in which the first provider runs out | **not proven** | the hand-over is proven; the retry of the first one is not shown by the records kept |

## 8.1 (checked)

- `fallback-mode status` (after the episode): `provider ok; providers in order: opencode-go ok | zai ok | byteplus ok`.
  `status --json` carries `provider_chain: true`, `provider_ignored: false` and one entry per provider with its state.
- `fallback-mode doctor`: for each provider `base URL configured`, `the credential file is private (mode 0600)`,
  `the credential resolves from variable <NAME>` and `the CLI receives the credential as ANTHROPIC_AUTH_TOKEN`; then
  `at least one reserve provider is usable (opencode-go, zai, byteplus)` and `fallback-mode doctor: all good` (exit 0).
- Missing credential file: the machine has all three files, and nothing under the secrets folder was touched. The
  `no credential (skipped)` half was checked on the real code and a copy of the real config in which only the
  `byteplus` token path points to a file that does not exist (`CLAUDE_TOOLKIT_CONFIG_DIR` set to a scratch folder):
  `status` says `opencode-go ok | zai ok | byteplus no credential (skipped)` and `provider ok`; `doctor` warns
  `[byteplus] no credential, skipped: the token file is missing`, then `at least one reserve provider is usable
  (opencode-go, zai)` and `all good`. So that half is a simulation on a copy, not a missing file of the real machine.

## 8.2 (not checked)

Run from an empty directory directly under `/tmp` (not inside any repository; the launcher also refuses the CLI's own
scratch folder as a working directory), with `claude-fallback --provider <name> -p "Reply with the single word OK"
--output-format json`:

| Provider | exit | answer | model reported |
|----------|------|--------|----------------|
| `zai` | 0 | `OK` | `glm-5.4` (its configured main model) |
| `byteplus` | 0 | `OK` | `deepseek-v4.1-flash` (its configured main model) |
| `opencode-go` | 1 | none: `is_error: true`, `api_error_status: 429` | `glm-5.3` was requested (the CLI notes it by name) |

`opencode-go` is still out of its weekly allowance at 2026-12-13 about 07:40Z (the provider says it resets in about
16 h), although `status` shows it `ok` because the latch of the episode has expired and nothing has latched it since.
It therefore did not give a one-line answer. The task stays open until it can be repeated after the reset. A different
model per provider, and no model of the other providers, is what the table shows; the base URL is not printed here, so
"that provider's URL only" rests on the launcher's own tests, not on this run.

## 8.3 (not checked)

The real refusal of `opencode-go`, from the CLI's structured result of the 8.2 call: `is_error: true`,
`api_error_status: 429`, no `api_error_type`, and the text `API Error: Request rejected (429) · OpenCode Go usage limit
reached (weekly, resets in 16h 23m). To keep going now, turn on Use balance at <url> ...`. The module's own
`runner.credit_refused(result, config of opencode-go)` returns `True` on that real object (statuses `402`, `429`; body
regex `usage limit reached`), and the records of episode 3 agree: two runs (`a3f0f0`, `a285ce`) list `opencode-go` in
`refused_by`, which is only written when that function said yes. The same object under the `byteplus` pattern gives
`False` (its status list and body regex are different).

`zai` and `byteplus` have not run out of allowance, so what they send when they do is unknown here; the task says
"each real provider", so it stays open for them. `opencode-go` is proven.

## 8.4 (not checked)

First part, shown: the same run goes on to the second provider at once. Runs `a3f0f0` and `a285ce` of this project
(episode 3) and `4928c5` (episode 2) have `provider: zai`, `refused_by: ["opencode-go"]`, `attempts` untouched by the
refusal, and ended with `RESULT: done` from the model and a commit imported to quarantine. `run list` shows
`provider zai; refused for credit by opencode-go` under each. (`a3f0f0` and `a285ce` ended `failed check_failed`
because their own check failed in the sandbox, not because of the hand-over.)

Second part, not shown: "the first is tried again after its retry time". The records keep no history of the
per-provider latch (`state.json` holds only its present state, and the run records' start and end times are those of
the first attempt, see the open clock fix), so the retry time cannot be compared with the next attempt. What the
records do say: `a3f0f0` was refused by `opencode-go` at about 02:41Z and `a285ce` was refused by it again at about
03:50Z, 69 minutes later, which is less than `runs.credit_retry_min` (120). Whether that second attempt was a probe
taken after a cleared latch or a latch that did not hold is not decidable from what is kept, and it is not claimed
either way. To close this task a run should be watched with `status` (the provider's `retry` time) before and after
its retry time.
