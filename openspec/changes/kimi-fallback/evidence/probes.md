# Probes — section 0 of `kimi-fallback`

Run on 2026-11-29 on the developer's machine, before any code depends on the hypotheses. Labels: **HECHO** (observed in
this run), **INFERENCIA** (follows from what was observed), **DESCONOCIDO** (not settled; a later task checks it).
Only names, counts and yes/no answers are recorded: no token, credential, session id or account datum appears here, and
the synthetic values used in 0.2 are fake. "The launcher" is the existing `claude-ollama` script (Claude Code on the local
Ollama service, one cloud model on every tier).

Overall result: no probe contradicts the design. Two observations sharpen it (0.1) and one probe is only partly
conclusive (0.2, credentials-file path); both are listed under each probe.

## 0.1 E12 — hooks and environment in a launcher process: confirmed

Command: from a scratch folder, `claude-ollama -p "<make one Bash call, then reply OK>" --settings '<json adding a
PreToolUse hook on Bash that writes the names of its environment to a file>' --permission-mode bypassPermissions
--debug hooks --debug-file <scratch>`, with an extra marker variable exported before the call. A second identical run
recorded two values (the entrypoint and the presence of three secret variables).

- HECHO: the process answered through the provider (reply `OK`) and made the Bash call.
- HECHO: the user's own hooks ran in that process (debug log: `SessionStart`, `UserPromptSubmit` and `PreToolUse:Bash`
  commands from the user's `settings.json`), together with the extra hook passed by `--settings`.
- HECHO: in the hook's environment `ANTHROPIC_BASE_URL` was present and pointed at the loopback provider, the extra
  exported marker arrived with its value, and so did the provider variables the launcher exports (`ANTHROPIC_MODEL`, the
  tier model variables, `CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST`). So `CLAUDE_FALLBACK_RUN=1` exported by the launcher
  will reach the gate. The launcher's own `--settings` and a second `--settings` on the command line coexisted.
- HECHO (sharpens D10): the launcher does not clean the environment. Started from a desktop session, the hook saw
  `CLAUDE_CODE_ENTRYPOINT` with the value `claude-desktop`, and the names `CLAUDE_CODE_MESSAGING_TOKEN`,
  `CLAUDE_CODE_MESSAGING_SOCKET`, `CLAUDE_CODE_ACCOUNT_UUID`, `CLAUDE_CODE_ORGANIZATION_UUID`, `CLAUDE_CODE_USER_EMAIL`
  and `CLAUDE_CODE_SESSION_ID` inherited from the desktop session. Consequences, both already in the design and now
  evidenced: the allow-listed environment of `claude-fallback` is necessary (it strips them), and the gate must tell a
  Kimi process by the marker `CLAUDE_FALLBACK_RUN`, never by the entrypoint (a Kimi process started from the app would
  otherwise look like a desktop session).
- HECHO: `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY` and `CLAUDE_CODE_OAUTH_TOKEN` were not set in the hook's
  environment although the launcher exports the first two (the CLI does not pass them to hooks).
- Check met: both answers (hooks ran; base URL and marker reached the hook) are stated with the command above.

## 0.2 E13 — the claude.ai login does not reach the provider: confirmed for the environment-variable path

Setup: a header-logging stub on `127.0.0.1` with port 0 (it records which headers arrive and whether the synthetic
string is in any authorization header or body, never the value), a temporary `HOME`, a copy of the launcher with only the
URL pointed at the stub and the service-start step removed (every other variable identical), the real CLI.

| Run | Synthetic token supplied through | Provider variables of the launcher | Result at the stub |
|-----|----------------------------------|------------------------------------|--------------------|
| Control | `CLAUDE_CODE_OAUTH_TOKEN` (the variable `routines` injects, E10) | no (plain base-URL override) | HECHO: `Authorization: Bearer` carried the synthetic token on every request |
| B2 | `CLAUDE_CODE_OAUTH_TOKEN` and a credentials file in the temporary `HOME`, both synthetic | yes | HECHO: `Authorization: Bearer` of the placeholder length only; the synthetic token appeared in no header and no body, 6 of 6 requests |
| A | a synthetic credentials file only | yes | HECHO: placeholder bearer only, synthetic token absent; but see the limit below |

- HECHO: the control proves the stub can see a leaked token, so the absence in B2 is a real result: with the launcher's
  variables the CLI sends the placeholder, not the login token, even when the login token is available in the
  environment. D10's claim for E13 holds for that path, and the synthetic token never appeared. **No stop condition
  met; D10 does not change.**
- Limit (DESCONOCIDO/INFERENCIA): a fake credentials file is not accepted by the CLI as a login (without the provider
  variables it answers "Not logged in", and when the CLI tries to refresh the synthetic file it wipes the tokens in it),
  so run A does not show what happens with a real, valid file. The inference that a valid file behaves like the
  environment variable (the provider token has precedence) is not proved. It does not change the design, because the
  launcher's allow-listed environment already keeps `CLAUDE_CODE_OAUTH_TOKEN` out, but task 4.2 should say in its header
  test that it covers the variable, and that the credentials-file path is covered only by the placeholder result.
- Cleanup: the stub was stopped by its PID; nothing outside the scratch folder was written.

## 0.3 E14 — how an app scheduled task's first prompt looks to the session

Source: the app's local session records (field `scheduledTaskId`) and the transcript of the latest run of each app task
(`account-switch-resume`, `reanimar-supervisoras`). Names and shapes only.

- HECHO (both tasks, same shape): the first user entry has `origin.kind` = `task-notification`, `origin.subkind` =
  `scheduled-trigger`, `origin.fireReason` = `scheduled`, `promptSource` = `system`, `turnOrigin` = `scheduled`,
  `entrypoint` = `claude-desktop`.
- HECHO: its text does **not** start with the task's first words. It starts with the literal
  `<scheduled-task name="<task id>" file="…">`, then about 500 characters of the app's own boilerplate, then the task's
  body verbatim, and ends with the closing tag. The `name` attribute equals the task id in both runs.
- INFERENCIA: a held-prefix list for scheduled app tasks should be `<scheduled-task name="<task id>"` (or the shorter
  `<scheduled-task`), not the first words of the task. The `task-notification` kind is shared with other automatic
  prompts (E8), so the subkind `scheduled-trigger` is what tells a scheduled task apart where the origin is available.
- DESCONOCIDO: whether the `UserPromptSubmit` hook payload carries `origin`; only the prompt text is certain. Task 5.1
  matches on the text prefix and treats `origin` as an optional extra.
- Fits D5 and `held_prompt_prefixes` (machine values, E14): the key is the tag prefix. No design decision breaks.

## 0.4 E15 — the provider's metadata call and its refusal for lack of credit

Command: `curl` of `/api/version` and `/api/show` on the local Ollama service for the configured cloud model, plus the
service's own log for the last three days (counts and status codes only).

- HECHO: `/api/version` answers (version `0.40.19`). `/api/show` for the configured cloud model answers HTTP 200 in
  about 11 ms with `capabilities`, `details`, `model_info`, `modified_at` and `thinking`, and none of the fields of a
  generation (`done`, `done_reason`, `eval_count`, `response`). An unknown model answers HTTP 404 with a plain error
  and a suggestion.
- INFERENCIA: `/api/show` is a metadata read answered by the local service (11 ms leaves no room for a remote model
  call), so it spends no tokens; whether the provider's balance is touched cannot be measured from here (no balance
  endpoint known). Probing the provider's liveness with `/api/version` and `/api/show` is therefore safe; a real
  generation is only ever done by `claude-fallback`.
- HECHO: the service's log of that day shows `402` answers to `POST /v1/messages` and `POST /api/chat` on the local
  service, earlier than the other requests, and the only status codes mentioning payment or quota in the three days.
- INFERENCIA: HTTP status `402` on `/v1/messages` is how a refusal for lack of credit shows to a caller of the local
  service (402 means payment required, and it appeared when the developer's credit had not been added yet). The body of
  that answer was not captured and the documented text is DESCONOCIDO (no documentation was found on this machine, and a
  generation was not provoked to read it).
- Check met. Provisional value for `provider.credit_refusal_pattern`: match on the HTTP status `402` (a status, not a
  text), to be confirmed the first time the credit really runs out; the key's text part stays empty. Task 1.1 should
  give the key the form «HTTP status list plus optional body regex», with `[402]` as the default, if the config shape
  allows it; otherwise the pattern is the string `402`. This is a naming detail of the config, not a design change.

## 0.6 D13 — the CLI's Linux command sandbox: confirmed

Source: the installed CLI's own `--help`, then the settings schema and explanatory strings bundled in that executable.
`--help` documents `--settings <file-or-json>`; the bundled schema documents `sandbox.enabled`, `failIfUnavailable`,
`allowUnsandboxedCommands`, `autoAllowBashIfSandboxed`, `filesystem.allowWrite`, `filesystem.denyRead` and
`network.allowedDomains`. It says Linux needs bubblewrap and socat. Both executables were present for this probe.

Command: a probe script in a throwaway directory ran the real CLI four times with a temporary HOME, synthetic provider
credentials, `--settings <temporary file>` and `--permission-mode bypassPermissions`. A loopback HTTP stub played the
provider and requested exactly one Bash command per run. The settings enabled the sandbox, set `failIfUnavailable` and
`allowUnsandboxedCommands` to true and false respectively, allowed writes only in the working and temporary directories,
denied reads of a synthetic sibling directory, and allowed network only to the provider's loopback host and port.

- HECHO (control): Bash wrote and read a file in the working directory; the tool result was not an error.
- HECHO (read): `cat <denied directory>/synthetic.txt` exited 1 inside the tool and reported the file as absent; the
  synthetic read marker did not appear in the result.
- HECHO (write): shell redirection to a sibling directory outside both write grants exited 1 with `Read-only file
  system`; no file appeared there.
- HECHO (network): `curl` to a second loopback HTTP listener on a port absent from `allowedDomains` exited 7; that
  listener recorded zero requests.
- HECHO (provider): all four CLI processes exited 0 with a final response from the loopback provider, which received
  both the tool-use request and the follow-up containing each tool result. Thus the CLI itself still reached its
  provider while its Bash commands were contained.
- Check met: denied read, denied write and denied network were observed empirically, together with a working write
  control and provider connectivity. No real home path, account, credential or external provider was used.

## 0.7 D15 — inherited directories and file-tool permission rules: confirmed with syntax caveats

Source: the installed CLI 2.1.332's own `--help`, then its bundled settings schema. The help documents `--settings
<file-or-json>` and print-mode permission options; the schema documents `permissions.additionalDirectories`, `deny`,
`blockWritesOutsideWorkingDirectories` and `workingDirectoriesExclude`.

Command: a probe script in a throwaway directory ran the installed CLI in `-p` mode with a throwaway HOME, synthetic
provider credentials, a temporary settings file and a loopback HTTP provider. User settings listed a synthetic
`/tmp/probe/inherited` additional directory containing a marker file. The provider requested one Read, Edit or Write
call per run and returned the tool result to the probe. No real settings, credential, content or provider was used.

- HECHO (inheritance control): Read returned the synthetic marker from the inherited directory.
- HECHO (empty does not clear): with `permissions.additionalDirectories: []` in the `--settings` file, Read still
  returned the marker. The array is merged, not a replacement for the inherited list.
- HECHO (absolute syntax): `Read(/tmp/probe/inherited/**)` did not deny the read; `Read(//tmp/probe/inherited/**)` did.
  An exact `Read(//tmp/probe/inherited/synthetic.txt)` rule also denied it. The double-slash Edit rule denied Edit.
- HECHO (Write caveat): `Write(//tmp/probe/inherited/**)` alone did not stop Write in either bypass or accept-edits
  mode. `Edit(//tmp/probe/inherited/**)` did stop Write in both modes, without creating or changing the target file.
- HECHO (write boundary): `blockWritesOutsideWorkingDirectories: true` denied Write outside the working directories
  in bypass mode. A working-directory write succeeded, and a temporary-directory write succeeded when that directory
  was listed in this launch's `additionalDirectories`.
- HECHO (exclusion not used): listing the inherited directory itself in `workingDirectoriesExclude` did not stop Edit
  or Write there; the launcher therefore uses explicit denies instead.
- Check met: inherited-directory enumeration plus exact and recursive double-slash Read/Edit/Write denies, with Edit
  also covering Write, and the outside-write block have empirical support. The single-slash and Write-only forms are
  recorded as ineffective rather than assumed to work.

## 5.5 D12 — real shell fast-path cost

Command: `python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_mode -k gate_hook_fast_path`, which extracts
the exact command shipped in `global/settings/hooks.fallback.json` and runs it as `sh -c '<command>' < payload`, 200
times without the `active` flag and 200 times with it. The active case has a fresh synthetic fallback state and a typed
prompt. HOME, the installed hook, libraries, config and state are all temporary; no live session or state is touched.

- HECHO on 2026-11-29: median without the flag **1.19 ms** (required: under 10 ms).
- HECHO on 2026-11-29: median with the flag **64.02 ms** (required: under 200 ms).
- HECHO: every subprocess exited 0, inactive calls printed nothing, active calls delivered the typed-prompt context,
  and `python3 -m unittest scripts.toolkit.tests.test_installer` passed all 29 tests with the fragment installed.
