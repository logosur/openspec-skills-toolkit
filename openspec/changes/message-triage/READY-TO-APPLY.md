# READY TO APPLY — message-triage

> **Date:** 2026-12-30

Verdict: **READY TO APPLY** as a specification. The first work is the probe, and no code of the piece is written before it is closed.

## Gates

| Gate | Result |
|------|--------|
| `openspec validate message-triage --strict` | valid |
| `GAPS.md`, by an independent agent, fifth review, on commit c9ab9454 | 14 found, 0 pending. Its two notes were taken into the text afterwards |
| Every requirement has a proof and a task | MT1 to MT29: `VERIFY.md`, `tasks.md` |
| `python3 scripts/privacy-check.py` | 0 findings |

## Order of work

1. **Tasks 1.1 to 1.3, the probe.** A passive logger of the prompt hook already runs in the project of the supervisor of this repository. It
   writes only names of fields, so its lines serve 1.1 for whether the hook runs and what it gets, not for what a text says or how it begins.
2. **Task 1.4.** Any fact that the probe denies, whichever it is, sends the design back to review. Nobody works around it in code.
3. Red tests (2), the piece (3), the bar with real models (4), the close in the repository (5).
4. Real use (6): two days in `observe`, his real messages in local, and only then `act`.

`skill-every-session` does not wait for this change and can land first.

## Observed, and not

`evidence/hook-in-the-app.md` has both lists. In short:

- **Observed:** the hook gets no sender; the message is not yet in the transcript when it runs, and is there by the first tool call, with its
  origin; a voice request has a note of the app in its record; a message in the middle of a turn has an origin and no identifier.
- **Not observed:** that the hook runs in the app for typed, voice and middle-of-a-turn messages; that both texts match in the
  middle of a turn; a mark on what he pastes; the record at the end of a turn with no tool call; what comes when a skill
  loads; what the other hooks can tell the session; that the judge can log in from the app.
- **Not measured:** how often the judge is right. The pilot had 16 messages. Until the bar of MT19 is met it only works in `observe`.

## Declared limits, and what is not enforced

- Who sent a prompt, or that it came by voice or with an image, is not known when it arrives. Nothing is held until it is.
- A reason in place of a version can be a bad one. No program judges it; he sees each one.
- An order carried out in a browser, by publishing, by a connector or by a message is asked for its version after the act.
- A product change without a vote is held once at the end of the turn and listed; the edit is not stopped. The vote piece stops it, where it acts.
- That the voters saw no opinion before voting is not checked, where the vote piece does not act.
- That the session thinks from the version cannot be proven; only that it exists before the first change.
- The check on who turns the switch leaves a trace. It is not a lock against a program written to deceive it.

The rest is in `design.md`, "Limits".

## Off, and out

- As shipped it is off, and it is not in the default modules.
- **Off at once:** `message-triage off` in his own terminal, or a sentence that he types in the session and that asks for it.
- **Off for good:** `{"enabled": false}` in the private override, and `install`.
- **Out of the machine:** `message-triage purge`, take the module out of the override, and `install`. Nothing of it stays (MT17).
- **Out of the toolkit:** the files listed in the header of the module and its row in `README.md`. The tests that go need his order.

None of these changes which sessions have to load the skill.

## For the owner to confirm, in his final batch

They stop nothing: each one is applied as written until he says otherwise.

1. That every session uses the skill is kept permanent, in its own change and outside this switch.
2. By default he is shown what was understood only for orders by voice, in three lines at most, without waiting for him. The other
   values are always and never.
3. A small order gets a private record with its requirement and its check, not an OpenSpec change. Only features get one.

## Not included

Integration, installation and the tasks marked `[prod-verify]`: whoever integrates.
