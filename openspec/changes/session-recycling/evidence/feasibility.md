# Evidence — feasibility of clearing a supervision session (tasks 0.x)

One real run on 2026-12-05 against the desktop app, on a single throwaway helper session (a stopped helper of a
supervision, Sonnet, detached from its parent, Remote Control off, context 162 441 tokens before the first clear). No
supervisor, lock or project was touched. No session or account is named here; times are local and relative.

## What was done and what the app answered

| Step | Action | Observation |
|---|---|---|
| 1 | The parent calls clear on the detached helper | **Refused**: the app says a session may clear only itself or a session it started; a helper detached to the top level no longer counts as started by its parent |
| 2 | The helper starts `sleep 150` in the background and queues a clear of itself | Accepted, no dialog (bypass permissions). The app says the conversation is cleared when the turn ends |
| 3 | The app record right after | `cliSessionId` became `null`, `completedTurns` kept counting, the title and the session id stayed. The session is **left with no process** |
| 4 | Five minutes later | The background process **died with the clear** (its output file was never written) and nothing woke the session |
| 5 | A message is sent to the cleared session | Only then a new CLI session id appears. First response: cache write of 112 769 tokens, all with the 1-hour lifetime |
| 6 | The context breakdown of that first turn | 114 542 tokens: instruction files 35 513, MCP tools 22 564, conversation 17 786, built-in tools 16 471, system prompt 11 094, skills list 9 967. **Fixed base about 96 800**; nothing of the old conversation |
| 7 | Remote Control switched on, then a second self-clear with no client connected | **Accepted**. The record then reads Remote Control off again |
| 8 | The title sync (`titles`) after each clear | Proposed no rename |
| 9 | Read-only look at the usage cache file of the supervision package | It holds only `time` and `has_usage` (a boolean); there is **no usage percentage** |

Saving measured on this helper: 162 441 before, about 113 000 after the first turn, about 48 000 tokens (30 %).

## Hypotheses

| H | Result | Branch selected |
|---|---|---|
| H1 records follow the clear before SessionStart | **Not observed** (no SessionStart trace, see H2). What was seen: the app record's `cliSessionId` is `null` at the clear and gets a new value only when a message arrives | Observe a clear through the record, not through a new transcript (D14) |
| H2 SessionStart fires with `source: "clear"` | **Not observed**: no trace of the hook in the new transcript or in the hook log. The probe session was not a lock owner, so the hook had nothing to write either, so this is not proof it does not fire | The pick-up never depends on the hook (D9, D14) |
| H3 a background job survives the clear and its exit wakes the fresh context | **Fails** (steps 3 and 4) | **Branch B**: an external waker, the 15-minute scheduled task, with a new revive reason |
| H4 a session with Remote Control on and no client can be cleared | **Holds** (step 7). With a connected client: **not observed** | B13 narrows to «client connected», and that is detectable only if the app record says so (D5, D14) |
| H5 a fresh context carries only the base plus what is invoked again | **Holds for the base** (step 6). Two skills invoked then one again: **not run** | `fresh_base_tokens` 97 000 |
| H6 the parent can clear a helper detached to the top level | **Fails** (step 1) | **Message branch**: helpers clear themselves at the end of their own turn when the supervisor asks by message; no code path assumes a mother clears another session |
| H7 cache lifetime | **1 hour observed** (step 5: every written token had the 1-hour lifetime). The 7-day share of the two lifetimes and the 6, 30 and 90 minute gaps were **not measured** | `cache_ttl_min` 60 |

## Not tested, left as is

- Lock, title and skill proof across a clear of a real supervisor (the probe held no lock): task 0.4 beyond the title sync.
- A Remote Control client connected during the clear.
- The complete re-attachment of skills after a clear.
- SessionStart on a real lock owner.

## What the numbers mean for the defaults

- Fixed base 96 800 and first turn 112 769 → `fresh_base_tokens` 97 000; the pick-up text of a supervisor then lands at
  about 117 000 and a helper's at about 100 000.
- The cleared session has **no readable transcript until it is woken**, so a cleared session reads as «not due» until its
  first turn exists.
