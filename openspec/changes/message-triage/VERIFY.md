# VERIFY — message-triage

Tests in `scripts/toolkit/tests/pieces/test_message_triage.py`, with a false CLI. What needs a real model or the app is below,
apart. States: `pending`, `passed`, `failed`, `blocked`.

| Requirement | Proof | State |
|-------------|-------|-------|
| MT1 | judge at 2 s, 12 s, never; CLI missing, without login, out of usage, bad JSON; one with no record is listed; his text is byte for byte the same; no exit that blocks; time limits of the installed entries; paused project | pending |
| MT2 | no record at the prompt, then one with the same identifier; middle of a turn, found by text, the same text twice, another text; known opening with a human origin; note corrected; scheduled task, notice, report of a subagent, another session, resume, command of the app, headless; unknown opening with an origin that is not human, and with none: nothing held; talk of a call marked in the transcript and in the ledger | pending |
| MT3 | recorded answers: a short order, a reflection, a dictation with three things; a stretch that is not in the message; schema; largest kind | pending |
| MT4 | what the judge receives; no transcript yet; an image alone calls nobody and its version is accepted | pending |
| MT5 | agreement, disagreement after being told, second call that fails, doubts or is late, requests listed with kind conversation | pending |
| MT6 | text for direct; result of the vote different; role said by him; order without change of product | pending |
| MT7 | one requirement; doubt; feature without a change, and with one | pending |
| MT8 | without check; quote that is not his; one of three left out, and named as not done; accepted with every model down | pending |
| MT9 | same, missing, added, changed; an answer given; still different holds nothing; text for another session | pending |
| MT10 | edit, commit in a shell, opening a session, terminal: denied four times, and passed after a version and after a reason, with every model down; subagent launched before and after; left from the turn before; reading, tests, agent, question; `openspec/changes/` and scratch; judge that answers while it waits | pending |
| MT11 | no version, version, reason, taken back; judge pending, and past `total_s`; second end; two orders; named with the next message | pending |
| MT12 | the three values, by voice and typed, with a version and with a reason; note only in the transcript | pending |
| MT13 | merge, rebase, cherry-pick, revert, push, deploy, and an edit in the middle of each; middle of a turn; `Skill`, `ToolSearch`, `AskUserQuestion`; supervisor to a session; damaged record, full disk and exception pass at the first try; no output with «allow» in any test | pending |
| MT14 | product changed under a direct version, a reason and neither, each with no vote: held once, second end passes with every model down, listed; vote after the hold; reason with no change; his words; OpenSpec change; two orders, the change counts for the last recorded and for each one that waits for its record; second order added in the middle, with a vote only for the first; vote piece present: this one does not act | pending |
| MT29 | no agents; two valid; changed brief; three, four and five, tie; extra agents; agents launched before the order | pending |
| MT15 | closed list with and without a version open; one yes of the small model; a yes to a proposal | pending |
| MT16 | installed and off; `observe`; a past date | pending |
| MT17 | two homes compared after using it and taking it out, `__pycache__` too; a planted mention in another piece | pending |
| MT18 | set with few of a kind, or labelled by the author; private result of real messages | pending |
| MT19 | planted results: one order lost, one request lost, one false «going on», each limit passed by one; without a measure works as `observe` | pending |
| MT20 | fifth and sixth call, fourth judge, daily bound, reserve provider | pending |
| MT21 | unique word searched in logs and repository; permissions; 31 days; the report with its differences | pending |
| MT22 | recorded answers for a note to keep, a rule of one line, something to find out | pending |
| MT23 | dialog typed, chosen, dismissed; command with and without text; message that loads the skill | pending |
| MT24 | false CLI that writes down command, folder, environment and input; hung with a child of its own; the judge's prompt judged by nobody | pending |
| MT25 | each command. Refused: no quote, the order that holds it, a pasted block, with and without a mark, a file, a notice, another session, the record of a call, a voice request, a dialog, 21 minutes ago, a question, a negation, another action. Done: his typed sentence; terminal outside a session; without variables, detached, terminal of the app; writing the state by hand | pending |
| MT27 | each form of the list in both languages; the order itself; «not» cut out; question; pasted; another order; by voice; by talk not delivered | pending |
| MT28 | command and file; empty; one for two orders; with every model down; told to him; in the list while the record lasts | pending |
| MT26 | false ledger command: two requests, error, missing, hung; the ledger is the same before and after | pending |

## With real models, over invented messages

| What | How | State |
|------|-----|-------|
| Bar of the judge | `message-triage evaluate`: 120 messages, three times each, labels by another agent | pending. The pilot, 16 messages, had no order lost; it is not this proof |
| Bar of the comparison | 30 pairs, 20 with a planted change | pending. The pilot found 5 of 5 |

No order lost among 90 orders still allows a real rate of about 3 % (95 % confidence). That is why real messages come next.

## Real use, only in this machine

| What | How | State |
|------|-----|-------|
| What the hook gets in the app | tasks 1.1 and 1.2 | in part: `evidence/hook-in-the-app.md`. The rest, before any code |
| The judge started by the app's hook | task 1.3: login, account, no tools, no recursion | pending, before any code |
| Time and cost | two days in `observe` | pending |
| His real messages | at least 200, labelled by two agents apart and settled by a third one; result not committed | pending |
| The version against his words | ten real orders, five by voice, read by an agent that did not write them, one line for each request: it matches or not, with the proof | pending |
| Off, and out | `off`, then an install without the module, then `git diff` of the settings against a copy from before | pending |

## Not proven by any of this

- That the session thinks from the version and not from its first impression. It is only seen by reading the work (third and
  fourth rows).
- That a reason given in place of a version is a good one. He sees each one; the real use counts them (D8).
- That the voters saw no opinion before voting, where the vote piece does not act (D5).
- That every session loads the skill: `skill-every-session` has its own proof.

Do not implement yet.

No implementes todavía.

**Stop.** Run `/aplica-tarea message-triage` in a new message, and begin with tasks 1.1 to 1.4.
