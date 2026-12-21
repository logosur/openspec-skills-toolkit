## §7 Paced mode (`/loop`)

Default is **inline**: all phases in one turn.

**Paced** is the developer running `/loop /run-spec <slug>` (dynamic mode, no interval). Per tick:

1. Read `RUN-LOOP.md`.
2. Execute **at most one** phase (or one P3 iteration).
3. Persist state.
4. Arm the next wake-up with the Cursor `/loop` **monitored shell output** mechanism — a unique sentinel per loop and the prompt in the JSON payload:

```bash
sleep <seconds>
echo 'AGENT_LOOP_WAKE_build_spec_<slug> {"prompt":"/run-spec <slug>"}'
```

| Situation | Sentinel armed? | Delay |
|-----------|-----------------|-------|
| A phase advanced the state | yes | short (the next phase can start immediately) |
| Waiting on an external signal (deploy CI, remote queue) | yes | matched to that wait (e.g. ~480 s for an ~8 min CI) |
| Terminal verdict reached (`DEPLOYED (pre-production)`, `READY TO DEPLOY`, `BLOCKED`, `NO PROGRESS`) | **no** — stop, kill any watcher PID | — |

- The payload `prompt` is the same `/run-spec <slug>` text, verbatim, every tick.
- Use a unique sentinel per slug so unrelated loops do not collide; do not create duplicate sleepers.
- In **Claude Code** the equivalent contract uses `ScheduleWakeup` (`noop`, `stop`, `prompt`, `delaySeconds` clamped 60–3600) instead of a shell sentinel; never schedule short polls for harness-tracked subagents.
- If no wake-up primitive is available, **say so** and run inline.
