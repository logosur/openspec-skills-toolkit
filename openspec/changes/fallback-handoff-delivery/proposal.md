# Proposal — fallback-handoff-delivery

> **Status:** implemented on branch `fix/fallback-handoff-delivery`.
> **Related:** `supervisor-fallback-relay` (the relay this change repairs; its tasks 6.5 and 3.2 describe the parts
> that failed in use) and `kimi-fallback` (the launcher's isolation).

## Why

The owner's order for the reserve mode: when the plan reaches its threshold, automatic work moves to the reserve
provider so that the plan's credit is not spent here, as one measure for the whole machine. The first real episode
did the opposite: the mode entered, and supervision stopped everywhere for hours without anybody being told.

Three faults, all measured on the machine:

1. **The watcher's signal never opened the hand-off turn.** The watcher of each supervisor is a background command
   that prints `FALLBACK <episode> …` and exits. The app wakes the session with a `<task-notification>` that names the
   command's output file and does not carry its output. The gate looked for the signal only in the prompt's text, did
   not find it, and held the notice like any other automated prompt. Every supervisor slept with no turn; the same
   would happen to `FALLBACK_RUN` and `FALLBACK_END`.
2. **Every reserve run ended "Not logged in".** The launcher put the credential under `provider.auth.token_env`,
   the name of the credential's line in the env file. When that file belongs to another tool, the line has a name the
   Claude CLI does not read, and the CLI starts without a credential: `blocked credential`, every time.
3. **Nothing said so.** `fallback-mode status` kept saying `provider ok` and `doctor` said the credential resolves
   while every run died.

## What changes

- The gate reads the end of the output file a task notice names (only a regular file of this user inside this
  session's own tasks folder, a bounded tail) and treats a watcher signal found there exactly like one in the text:
  once per signal, and the turn's budget starts again.
- `provider.auth.token_env` keeps naming the file's line. The CLI receives the value under a variable it reads: the
  same name when it is `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_API_KEY`, else `ANTHROPIC_AUTH_TOKEN`. Existing
  configurations work without an edit. Every hook command unsets every name the credential can have.
- A run that ends `blocked credential` is recorded apart from the tick's state. `status` then names the run and the
  time instead of `provider ok`, `doctor` fails on it and says which variable the CLI receives, and the owner gets one
  notice per episode. The first run that signs in clears it.

## Out of scope

- The CLI's own Bash tool inherits the CLI's environment. A run's commands are limited by the gate's allow-list (no
  `$`, no `env`, no `printenv`), but a script the run writes in its clone and runs with `python3` can still read its
  own environment, as it could before under the other name. Closing that needs a CLI-level mechanism that was not
  verified here (see `design.md`, D3).
- Installing, the live episode and the real provider: the owner checks them after installing.
