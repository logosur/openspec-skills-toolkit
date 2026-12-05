# Proposal — session-recycling

> **Created by:** `/prepara-tarea session-recycling` — 2026-12-05
> **Status:** PROPOSED. Documentation only; nothing is implemented. Tasks 0.x are feasibility tests that must run first:
> several requirements are HYPOTHESIS until they pass (each one says which task settles it).
> **Related:** `supervisor-wake-economy` (fewer wakes; this change makes each wake smaller), `usage-watch` (rule
> `large-context`, which detects the problem and acts on nothing), `account-switch-questions-resume`.

## Why

The supervision is built on long-lived sessions: one supervisor per project, its questions session and its closing
session. Nothing ever gives them a fresh context. They compact, and they keep living. (FACT: no code path in
`global/scripts/lib/supervisor/` clears, restarts or replaces a session's conversation; a decision of 2026-11-11 rejected
recycling supervisors when the compaction window was 200 000 tokens.)

Two things changed since that decision:

1. **The compaction window is now 320 000.** A supervisor measured right after a compaction held 165 000 tokens, of which
   about 76 000 were old conversation and re-attached skills, and about 90 000 the fixed base every session pays. It grows
   to about 288 000 before it compacts again (`evidence/diagnosis.md` M1).
2. **The machine rotates between several accounts.** After a rotation every woken session writes its whole context into an
   empty prompt cache. In the 40 minutes after the last rotation that was 5.31 M tokens, 23 % of all spending in the
   window; questions and closing sessions spent 98 % of their cost rewriting 135 000 to 293 000 tokens of old
   conversation just to receive one notice (`evidence/diagnosis.md` M2).

The cost does not come from the rotation itself. It comes from waking a big context whose cache is cold: 22 of the 36
sessions had been idle for 7 hours or more and would have paid the same at any wake.

## What Changes

A session of a supervision can be **recycled**: its conversation is cleared with the app's clear primitive, and the
fresh context picks up the work from what is on disk. The session keeps its id, so the lock, the links to the questions and
closing sessions, the title and the sidebar position stay as they are.

- **When.** A recycle becomes *due* when a cold wake is foreseeable and the saving is worth it:
  - the session is about to sit idle for longer than the prompt cache lives (guard, a long wait, an idle helper);
  - the account is close to its usage limit, so a rotation is near (only when the supervisor passes the usage figure it
    reads from the app; the automatic signals cannot read it);
  - as backstops, a number of compactions since the last recycle, or the context size right after a compaction.

  - as a size limit, the context ceiling `max_context_tokens` (200 000 by default, 0 turns it off): a session whose
    context reaches it is due at the end of its current turn, without waiting for it to idle.

  It only *runs* at a safe point. Nothing may be in flight that reports back to the session, there may be no merge,
  deploy or install under way, no unanswered message of the developer, the developer may not be driving the session, the
  project may not be paused, and the app may not have refused recently.
- **Helpers first.** The supervisor clears its own idle questions and closing sessions. Their state is already on disk
  (the ask queue, the closable list), so they need no baton. At the next wake they get only their role text, which
  points them to the section of the supervision skill that holds their brief.
- **The supervisor recycles itself.** Before the clear it writes a **baton**: a short hand-over note that holds only what
  lives in the conversation and nowhere else (the developer's open orders, word for word; what to read first; what to
  verify on disk before trusting it), plus a pointer to the registry, which stays the single home of the state. The baton
  file goes where the machine's private config says, which is meant to be the developer's vault. Without that config it
  goes next to the registry. A lint command checks the baton, and a baton that fails the lint blocks the recycle.
- **Pick-up.** `supervisor-lock recycle --apply` writes a marker on disk and logs the context size; then the session
  queues a clear of itself, and its last turn on the old context ends without any Stop-hook block reopening it. Once the
  clear is observed, the lock's proof that the skill was loaded counts as missing, so the fresh context must load it again. A new `revive` reason, `recycled`, wakes the cleared supervisor (the real run showed that
  nothing else does) with the pick-up order: switch Remote Control on again, invoke the skill, prove its version, read the
  baton and the registry state, run the baton's checks on disk, re-arm the watcher. The SessionStart hook can give the
  same text, but nothing depends on it. If the pick-up fails, the session falls back to today's re-entry path, and the old transcript stays readable
  through the path the marker kept.
- **Enforcement, in the house pattern.**
  - Detector: `supervisor-lock recycle --json`, with exit codes.
  - Signal: a `RECYCLE` line in `beat` and in `wait`.
  - Gate: a Stop-hook block, at most twice per session and trigger episode.
  - Backstop: the 15-minute scheduled task.
  - Option: a `recycle` object in the `supervision` config piece, off in the toolkit.
  - Skill: reference rows in the supervision skill.
  - Measurement: `recycle --report`, so usage-watch can compare tokens before and after.
- **Long-lived children**, optional and off by default: the supervisor may clear an idle child it started, at a verified
  micro-task boundary, and send it again its brief with what is left. Otherwise a child is closed and archived as today.
  A session the developer started or drives is never cleared.

## Capabilities

### New Capabilities

- `session-recycling`: when a supervision session is recycled and when it must not be, the baton and its lint, the clear
  and the pick-up, the helpers and children rules, the enforcement controls and the measurement.

### Modified Capabilities

None as a requirement change. With the option off, every existing control behaves as today (requirement «Off restores
today's behaviour»). The SessionStart hook gets a new branch that only fires with a fresh recycle marker.

## Impact

- Code (when applied): `global/scripts/lib/supervisor/` (new `recycle.py`, plus `hook.py`, `watch.py`, `revival.py`,
  `lock.py` (beat), `settings.py`, `cli.py`, `selftest.py`); `global/config/supervision.json`;
  `global/scheduled-tasks/reanimar-supervisoras/SKILL.md`; the supervision skill's `reference/vigilancia.md`, `arranque.md`,
  `registro-y-cierre.md`, `cambios.md`, `anti-patrones.md`; the default proposal text of the usage-watch rule
  `large-context`; contract probes in `global/contracts/`; tests in `scripts/toolkit/tests/pieces/`.
- State: one marker per recycled session under the supervisor's home (`recycle/<session>.json`), a log
  (`recycle.log`), the baton file per role and project.
- Privacy: the baton holds the developer's own words. It is written only to the configured path (the private vault) or
  to the git-ignored registry directory, never to a tracked file.
- Risk: losing context the registry does not hold. This is mitigated by the lint, by the rule that nothing in flight may
  remain, and by the fall-back to the old transcript (design, «Risks»).

## Non-goals

- Lowering the compaction window. The developer raised it on purpose; recycling does not depend on it.
- Starting brand-new sessions to replace old ones in unattended turns. The app refuses it.
- Changing the account-switch flow, the order of its wakes or the texts it sends. The measurement ruled out staggering
  and shorter texts.
- Recycling sessions of a project the developer paused, or sessions of another project.
- Clearing any session the developer drives, pinned, or has open on screen.
- Reducing the fixed base of a fresh session (instruction files, tools, skills list).
