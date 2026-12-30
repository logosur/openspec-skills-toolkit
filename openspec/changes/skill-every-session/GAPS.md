gaps_pending: 0

# GAPS — skill-every-session (independent review)

> **Date:** 2026-12-30
> **Mode:** A, commit c851fc2f; checked again at f5c312bf
> **Real status:** no gap leaves the order unfollowed, breaks a gate that works today or stops the build. Still READY after the changes of f5c312bf.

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

N-1 to N-4 and N-8 are now in the spec and tasks (`/clear`, `Task` and `Agent` held, the second test, one hold at the end of
the turn without a lock, `Skill` in the matcher). N-5 to N-7 are declared in the design's limits.

- N-9 The hold at the end of the turn without a lock (SE2) has no scenario and no row in `VERIFY.md`.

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
