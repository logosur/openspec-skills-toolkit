gaps_pending: 3

# GAPS — message-triage (independent review)

> **Date:** 2026-12-30
> **Mode:** A, second review, commit c851fc2f (first review: 5299eb23)
> **Real status:** of the 13 gaps of the first review, 11 closed and 2 closed on paper only (G-04, G-08); 1 new (G-14). NOT READY.

Paths: `spec` = `specs/message-triage/spec.md`; `skill` = `../skill-every-session/specs/skill-every-session/spec.md`;
`lib/` = `global/scripts/lib/supervisor/`.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| 1 | Each earlier gap against the new text | 11 closed, 2 on paper |
| 2 | The hold that passes on repeat, against the orders | G-14 |
| 3 | Who turns the switch, against `developer_presence.py`, `human_turns.py`, `work_role_cmd.py` | G-04 stays |
| 4 | Probe tasks and the split-off change | notes only |
| 5 | Stop check | No further gap that counts |

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence | Status | Req |
|----|-----|-----|----------|--------|-----|
| G-01 | Blocker | Talk judged as an order, or a withdrawn order, held the session for good. | Closed: each hold acts once (spec:225-229, :251-255); a reason ends it (:267-275). | HYDRATED | MT10, MT11, MT13 |
| G-02 | Blocker | A version could be impossible to accept. | Closed: bad stretches dropped by program (spec:70-71), image form (:96-97), accepted with no model, «not compared» (:176-177, :194-197). | HYDRATED | MT3, MT4, MT8 |
| G-03 | Blocker | A message during work stopped that work. | Closed: only an order that opened the turn (spec:226), merge, deploy, messages never held (:303-307). | HYDRATED | MT10, MT13 |
| G-04 | Blocker | **A held session can still switch the module off, or to `observe`, and purge.** The quote only has to be words of his from the last 20 minutes: nothing says they must ask for it. A hold comes right after his message, so the order that holds the session is itself a valid quote. Text he pasted inside a message is also "in his message". Closed on paper only. | spec:565-567; the refusal scenario lists only no quote, a file, a notice and another session (:569-572). F11 cites `developer_presence.py`, whose `ordered_here` proves only that he wrote, and counts answered dialogs. `human_turns.py:49-59` strips reminders, not pasted text. Precedent: `lib/work_role_cmd.py:72-83` (typed texts, 3 words) and `:103-105` (the quote must name the role). Lines of a call not typed and messages of sessions are refused if `typed_since` is used; no requirement says so. | FACT | MT25: quote checked against app-typed texts only, pasted blocks left out, and it must name the module or switch and the action. Scenarios: quoting the order that holds it, and a pasted line, are refused |
| G-05 | Blocker | MT13 denied `Skill` and `AskUserQuestion`. | Closed: spec:303-307; skill:7-9. | HYDRATED | MT13, SE1 |
| G-06 | High | An order could be answered with words and the turn closed. | Closed: the end waits for judge and confirmation, then counts it as an order (spec:253-254, :262-265). | HYDRATED | MT5, MT11 |
| G-07 | High | "Only continues" skipped everything on one cheap answer. | Closed: accepted version open plus closed list or both models; a new yes is an order (spec:365-388); zero bar for a lost request (:443-445). | HYDRATED | MT15, MT19 |
| G-08 | High | **The three-to-five vote can still be skipped by the session alone.** Faked votes are now caught (MT14). But "words of his that state the role" skip the vote, and the only check named is that the quoted words are in a message of his. Any quote, the order itself included, passes. Closed on paper only. | spec:131-132, :144-147; no list or rule says which words state a role. Same precedent as G-04 (`lib/work_role_cmd.py:103-105`). | FACT | MT6: the quote, from the message of that order, must contain a role word of a written list, with no negation. Scenario: quoting the order itself still asks for the vote |
| G-09 | Medium | Scheduled tasks would be judged as his. | Closed: spec:44, :48-51. | HYDRATED | MT2 |
| G-10 | Medium | The judge call was neither probed nor bounded. | Closed: MT24 (spec:543-562), tasks 1.3. Login from the app stays UNKNOWN until the probe. | HYDRATED | MT24 |
| G-11 | Medium | The skill guarantee hung from the experiment. | Closed: own change (skill:80-87); MT17 does not change which sessions load the skill. | HYDRATED | SE4, MT17 |
| G-12 | Medium | An order answered in a dialog was never judged. | Closed: spec:513-527. See N-14. | HYDRATED | MT23 |
| G-13 | Medium | An order behind a skill command, or the one that loads the skill, was skipped. | Closed: spec:514-516, :534-541. | HYDRATED | MT23 |
| G-14 | High | **The one stop before the first change is passed by repeating it, so hydrating is optional every time.** Repeat the call and end the turn twice: no version, no reason, only a line in a report. The order says the prompt must be hydrated with OpenSpec; "experimental" asks that it can be turned off and removed, not that a session may ignore it. Declared by the author, not enforced. | spec:227-229, :255, :303; design D8 ("it is not prevented"). | FACT | MT10, MT13: the first acting call is denied until the order has a version **or** a recorded reason. Both are checked by program, need no model and are always accepted, so nothing gets stuck. Mid-turn orders and the never-held list stay as they are; an error of the module still lifts it |

## The four questions of the second review

1. Hold once: advice a session can ignore every time (G-14). His words do not allow it; the cheapest stronger rule is in G-14.
2. MT25: forgeable, with his own unrelated words or pasted text (G-04). Another session's message and the lines of a call are
   not his under `typed_since`, but the requirement does not name that reader.
3. `skill-every-session`: relaxes nothing; see its own `GAPS.md`.
4. Probe: covers typed, mid-turn, voice, scheduled task, dialogs, judge login and account change. See N-15.

## Useful casuistics (notes, not counted)

- N-2 (kept) D6 says he has to be told that a direct order gets a private record, not an OpenSpec change. Task 6.4 tells him
  how to turn it off and the review date, not this.
- N-14 MT2 counts a message as his only with a human origin in the transcript (spec:44-46). An answered dialog is a tool
  result with no origin (`lib/human_turns.py:86-87`). Say that it is his, or a literal build never asks for MT23's orders.
- N-15 Task 1.4 sends the design back for two failures only: no hook mid-turn, or no login. A denied origin at the time of
  the hold (D12), dialog hook (F10), text of `PreToolUse`/`Stop` (1.2) or flag of MT24 does not. No probe of the third way in
  (the end of `Skill`, D12). Say: any denied fact goes back to review, and add that event to 1.1.
- N-16 An acting call is a file change, a commit or a session with a task (spec:228). An order carried out in a browser, by
  publishing, by a connector or by a message to a session gets its version only at the end of the turn.

Earlier notes N-1, N-3 to N-13: rechecked in the new text and answered or declared in "Limits", except N-2 above.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 3 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 11 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

## Verification (this document)

- **Verified:** by reading spec, design and tasks at c851fc2f, the split-off change, `developer_presence.py`,
  `human_turns.py`, `work_role_cmd.py`, `project-pause`, `child_skills.py`, its tests and the installed matcher.
- **Not verified:** what the app gives to hooks (voice, mid-turn, dialogs, skill load); the judge's login from a hook; how a
  voice message is marked in the transcript beyond design F5 and F6. No suite or model call was run.

Gaps pending (mejora + apply): 3
