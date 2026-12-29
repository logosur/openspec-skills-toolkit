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

## Observed later on real clears (tasks 0.1, 0.3, 0.4)

Read on 2026-12-29, without clearing or creating anything, from transcripts, the app's session records and logs, its
installed bundle (version 20.3155.2) and the supervision package's state. The table above keeps what the probe saw.

### Remote Control (0.1, H4)

| What | Kind | Observation |
|---|---|---|
| Clear with Remote Control on | observed | Accepted. In 40 accepted self-clears the app log shows Remote Control enabled for the running process (the log covers only the newer part of the clears) |
| Remote Control right after | observed (probe) | Off: the session has no process |
| Remote Control at the next start | observed | The app enables it again by itself: 21 of 21 starts after a clear that the log covers. The first reading in the fresh context said `on` in 21 of 22 cases before the session had set anything |
| Clear with a client connected | **not observed** | No log or transcript records whether a client was connected |
| What the app refuses | inferred from its bundle | A self-clear is refused with «serving a Remote Control client» only for a session that was itself started from Remote Control (`remoteControlSpawn`), not for a desktop session with the switch on |

One questions session declined its recycle five times citing Remote Control without calling the clear tool. No refusal of
that kind appears in any recorded clear call.

### The flag behind B13

B13 reads the app record's `steeredByRemoteClient` as «a client is connected». It is not that:

- **Observed:** 155 session records have it `true`. 142 of them had been idle for more than 72 hours, and 138 are
  archived: the flag outlives any connection.
- **Observed:** the last detector row of 12 sessions is held on B13, among them one supervisor and three questions
  sessions that are not archived.
- **Inferred from the bundle:** the app sets it when a remote client, or a peer message it judges to steer, sends the
  session a turn, and resets it on some later actions of the person in the app. It is a record of who steered last.

So B13 can hold a session for as long as nobody types in it again. The code is unchanged here.

### SessionStart on a clear (0.3, H1, H2)

| What | Kind | Observation |
|---|---|---|
| When the hook runs | observed | Not at the clear: when the next message starts a process (median 13 minutes later, at least 20 seconds; 48 cases) |
| `source` | observed | 78 recorded clears: `startup` in 48, no SessionStart attachment in 30, `clear` in none. No transcript on the machine has a `clear` SessionStart |
| Ids | observed | New CLI session id in 78 of 78; same app session id |
| App record when the hook ran | inferred | The hook's timestamp precedes the app's log line that maps the new CLI id, in 39 of 39 pairs (median 11 s). The record's history itself is not observable |
| Owner lookup | observed | All 24 recycled supervisor starts that left a SessionStart attachment were recognised as the lock owner |
| Helper role text from the hook | observed; cause inferred | In none of 12 helper starts. `helper_session_start` finds the session only through the record's `cliSessionId`, which lags. The role text arrived in the supervisor's message |

### Lock, titles and skill proof (0.4)

Observed over the recycles of real supervisors and helpers:

- Lock files keep the same owner and mailbox (app session ids) across clears. 19 of 24 supervisor contexts read the
  lock after the clear: 18 saw `MINE`, one saw it `STALE` by heartbeat age after a long sleep, still naming itself.
- In the 35 clear-history entries of the app records that hold a title, it equals the current one; the rest hold none.
  No title rename is pending.
- All 24 supervisor contexts loaded the supervision skill and ran `recycle --picked-up`; the skill proof is recorded
  again there (`beat --skill-seen`, 24 of 24).
- **Not observed:** the Stop block for a proof older than the clear, because no supervisor tried to end a turn without
  having loaded the skill.

## Not tested, left as is

- A Remote Control client connected during the clear.
- The Stop block for a missing skill proof after a real clear.

## What the numbers mean for the defaults

- Fixed base 96 800 and first turn 112 769 → `fresh_base_tokens` 97 000; the pick-up text of a supervisor then lands at
  about 117 000 and a helper's at about 100 000.
- The cleared session has **no readable transcript until it is woken**, so a cleared session reads as «not due» until its
  first turn exists.
