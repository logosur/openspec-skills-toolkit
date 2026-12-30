gaps_pending: 0

# GAPS — skill-every-session (independent review)

> **Date:** 2026-12-30
> **Mode:** A, commit c851fc2f
> **Real status:** no gap leaves the order unfollowed, breaks a gate that works today or stops the build. READY, with notes.

Paths: `spec` = `specs/skill-every-session/spec.md`; `lib/` = `global/scripts/lib/supervisor/`.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| 1 | Never-held list and rules against the existing gate | It holds more; no tool held today is let go |
| 2 | Sessions the gate misses today | Browser, publishing, session and connector tools, and projects without lock: covered (SE1, SE2) |
| 3 | Existing tests | Two change with SE1 (N-3); the no-lock and released-lock ones hold while nothing was loaded |
| 4 | Way out and work in progress | `Skill` never held; mid-turn sessions wait for the next message |
| 5 | Stop check | Rest in notes |

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence | Status | Req |
|----|-----|-----|----------|--------|-----|
| — | — | No counted gap | — | — | — |

"A project with the skill active and no lock" follows the words of the order, which speak of an active skill and not of a
lock. The 24 hours and asking only for the skill that is active there are the author's reading (design D3).

## Useful casuistics (notes, not counted)

- N-1 SE3 says a session that called `Skill` "SHALL NOT be held again for it" (spec:62-63). Today `/clear` empties the
  evidence (`lib/child_skills.py:159`). Write "until `/clear`", or a literal build relaxes that.
- N-2 The never-held list is described, not written as tool names. Its "task list" must not be read as `Task`, the launcher
  of subagents, which is held today (`lib/child_skills.py:43`).
- N-3 Task 2 names one test to change. `test_the_registered_matcher_is_the_list_of_the_code` asserts that the matcher and
  `WORK_TOOLS` are the list of held tools, and changes too.
- N-4 SE2 says "held like in SE1", which speaks of tools. A session that only answers with words is told at its prompt; add
  whether the end of its turn is held once without a lock, as it is with one.
- N-5 Without a lock, loading `supervisa-sesiones` leads by its own §0 to taking the lock, and `multiagente` with no task
  takes over pending work. Only the hook's text stands against that: test it. After a lock is released, the other sessions
  are asked for that skill for 24 hours.
- N-6 Sessions that loaded the skill before the install are not recorded until they load it again.
- N-7 Say whether a consumer project may set `skill_without_lock: false`, and as which class of override key.
- N-8 The `Skill` call itself must still reach the hook under the turned-round matcher: it is the proof.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 0 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

## Verification (this document)

- **Verified:** by reading the change, `child_skills.py`, `lock_still_supervises`, `hooks.supervision.json`,
  `test_supervised_skills_gate.py` (parts) and the role rules of the two required skills.
- **Not verified:** that the app takes a matcher with a negative look-ahead (task 1); which tools run no hook. No suite run.

Gaps pending (mejora + apply): 0
