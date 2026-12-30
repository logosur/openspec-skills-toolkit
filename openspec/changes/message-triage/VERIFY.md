# VERIFY — message-triage

Tests in `scripts/toolkit/tests/pieces/test_message_triage.py`, with a false CLI. What needs a real model or the app is below,
apart. States: `pending`, `passed`, `failed`, `blocked`.

| Requirement | Proof | State |
|-------------|-------|-------|
| MT1 | judge at 2 s, 12 s, never; CLI missing, without login, out of usage, bad JSON; a message in the middle of a turn; one with no record is listed; his text is byte for byte the same; no exit that blocks | pending |
| MT2 | notice, scheduled task, report of a subagent, another session, command of the app, headless; talk marked as not typed; an unknown sender; the judge itself; a record of this change offered to a control that asks for his yes | pending |
| MT3 | recorded answers: a short order, go on, a reflection, a dictation with three things; schema; largest kind | pending |
| MT4 | what the judge receives: message, last messages, last answer, open requests; pasted text that gives orders; an image alone calls nobody | pending |
| MT5 | agreement, disagreement after being told, second call that fails or doubts, requests listed with kind conversation; held once and not twice; the reason is kept and the kind does not change | pending |
| MT6 | text for direct; result of the vote different; without the vote, with 2, 3, 5 and 6 answers; order without change of product | pending |
| MT7 | one requirement; doubt; feature without a change, and with one; go on | pending |
| MT8 | without check; quote that is not his; one of three left out, and named as not done | pending |
| MT9 | recorded answers of the comparison: same, missing, added, changed; two rounds; nobody compared; text for another session | pending |
| MT10 | edit, commit in a shell, opening and writing to a session, terminal; a subagent launched before and after; what is never held; `openspec/changes/` and scratch; talk while it works | pending |
| MT11 | judge still working, and past `total_s`; reason for a message not judged, and for one judged; damaged record; another control still denies; no output with «allow» in any test | pending |
| MT12 | the three values, by voice and typed | pending |
| MT13 | browser, publishing, archiving, unknown tool, reading tools; says it and has not; owner of the lock, subagent, headless, reserve provider | pending |
| MT14 | active one hour ago, silent for 24 h, key off; the text says no lock and no pending work | pending |
| MT15 | false ledger command: two requests, error, missing; the ledger file is the same before and after | pending |
| MT16 | installed and off; `off` with a hold and with a judge running; `observe`; a past date | pending |
| MT17 | two homes compared after taking it out; a planted mention in another piece | pending |
| MT18 | set with few of a kind, or labelled by the author; private result of real messages | pending |
| MT19 | planted results: one order lost, each limit passed by one; model or prompt without a measure works as `observe` | pending |
| MT20 | fifth and sixth call, fourth judge, daily bound, reserve provider | pending |
| MT21 | unique word searched in logs and repository; permissions; 31 days; the report with its differences | pending |

## With real models, over invented messages

| What | How | State |
|------|-----|-------|
| Bar of the judge | `message-triage evaluate`: 120 messages, three times each, labels by another agent | pending. The pilot, 16 messages, had no order lost; it is not this proof |
| Bar of the comparison | 30 pairs, 20 with a planted change | pending. The pilot found 5 of 5 |

No order lost among 90 orders still allows a real rate of about 3 % (95 % confidence). That is why real messages come next.

## Real use, only in this machine

| What | How | State |
|------|-----|-------|
| What the hook gets in the app | task 1.1: typed, in the middle of a turn, voice, notice | pending |
| Time and cost | two days in `observe` | pending |
| His real messages | at least 200, labelled by two agents apart and settled by a third one; result not committed | pending |
| The version against his words | ten real orders, five by voice, read by an agent that did not write them, one line for each request: it matches or not, with the proof | pending |
| Every session under the skill | in a supervised project, the transcripts of all its sessions for a day: each one loaded the skill before its first acting call | pending |
| Off, and out | `off`, then an install without the module, then `git diff` of the settings against a copy from before | pending |

## Not proven by any of this

- That the session thinks from the version and not from its first impression. It is only seen by reading the work (third and
  fourth rows).
- That the votes are real when `feature-or-fix-by-vote` is not installed.

Do not implement yet.

No implementes todavía.

**Stop.** Run `/aplica-tarea message-triage` in a new message, after an independent review of the gaps.
