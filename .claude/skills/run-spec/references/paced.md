## §7 Paced mode (`/loop`)

Default is **inline**: all phases in one turn.

**Paced** is the developer running `/loop /run-spec <slug>` (dynamic mode, no interval). Per tick:

1. Read `RUN-LOOP.md`.
2. Execute **at most one** phase (or one P3 iteration).
3. Persist state.
4. Yield with `ScheduleWakeup`:

| Situation | `noop` | `delaySeconds` | `stop` |
|-----------|-------:|---------------:|-------:|
| A phase advanced the state | `false` | 60 (next phase can start now) | — |
| Waiting on an external signal (deploy CI, remote queue) | `true` | matched to that wait (e.g. ~480 for an ~8 min CI) | — |
| Terminal verdict reached (`DEPLOYED (pre-production)`, `READY TO DEPLOY`, `BLOCKED`, `NO PROGRESS`) | — | — | `true` |

- `prompt` = the same `/run-spec <slug>` text, verbatim, every tick.
- `reason` names what is actually being awaited ("waiting on deploy CI", not "waiting").
- **Never** schedule short polls for harness-tracked subagents — completed subagents notify on their own; use a long fallback instead.
- In **Cursor**, use the `/loop` monitored-shell mechanism (unique `AGENT_LOOP_WAKE_<slug>` sentinel + JSON prompt payload) with the same one-phase-per-tick contract.
- If no wake-up primitive is available, **say so** and run inline.
