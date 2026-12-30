gaps_pending: 13

# GAPS — message-triage (independent review)

> **Date:** 2026-12-30
> **Mode:** A, commit 5299eb23
> **Real status:** 13 gaps verified, none hydrated. NOT READY.

Paths: `spec` = `specs/message-triage/spec.md`; `lib/` = `global/scripts/lib/supervisor/`.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| 1 | Spec and design against `child_skills.py`, `human_turns.py`, `work_gate.py`, hook settings | G-01 to G-07, G-09 |
| 2 | The two unmerged specs it leans on (vote, ledger), read in `worktree-feat-independent-acceptance-20261230` | G-07, G-08 |
| 3 | Headless judge, installer removal, probe tasks | G-10, G-11 |
| 4 | Each phrase of the orders against the requirements | G-12, G-13 |
| 5 | Stop check | No further gap that counts; the rest is in the notes |

## Coverage of the orders (paraphrased; his words are not copied here)

| Order and phrase | Covered by | Gaps |
|---|---|---|
| 1a. Guarantee: with the skill active in a project, every session uses it | MT13 (spec:307), MT14 (spec:332) | G-05, G-11 |
| 1b. Decide full flow or not: new feature against fix or correction | MT3 (spec:63), MT6 (spec:139) | G-08 |
| 1c. Any other kind of remark | MT3 (spec:63), only as one of four kinds; no scenario for a note to keep | note N-1 |
| 1d. Every prompt, above all by voice, hydrated with OpenSpec | MT1 (spec:5), MT7 (spec:165), MT8 (spec:190) | G-12, G-13, note N-2 |
| 1e. So that the active model understands it better | MT7, MT9 (spec:210), MT10 (spec:236) | note N-2 |
| 1f. A short, simple prompt belongs to a discussion | MT3 "length decides nothing" (spec:66), MT4 (spec:89) | G-07 |
| 1g. A way to tell discussion from order | MT3, MT5 (spec:108) | G-01, G-06, note N-3 |
| 2a. A patch until Anthropic fixes it | MT16 (spec:372), MT17 (spec:397) | — |
| 2b. It costs more tokens | MT20 (spec:445) | — |
| 2c. The kind of prompt is audited by a low-cost model | MT1, MT3; design D3 (design.md:41) | G-10 |
| 3a. Experimental | MT16, MT19 (spec:429) | — |
| 3b. Can be turned off | MT16 | G-04 |
| 3c. Can be removed later | MT17, design D14 (design.md:109) | note N-6 |
| Earlier: three to five agents decide, never the session alone | MT6 (spec:139) | G-08 |

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | Blocker | **Talk judged as an order, or an order he withdraws, holds the session for good.** A reason from the session ends the turn but does not lift the hold, and no words of his withdraw or replace an order. The bar accepts up to 20 % of talk ending as orders, so this is expected, and the only way out is to invent requirements for talk. A later "go on" needs no version and lifts nothing. | spec:238-239 (held while any order lacks a version), spec:274-275 ("lifts nothing"), spec:110-112, spec:431 | FACT | MT5, MT10, MT11: a way out (a second model agrees with the reason; his later words withdraw or replace) |
| G-02 | Blocker | **A version can be impossible to accept.** (a) Image alone counts as an order, but each requirement quotes a stretch of the message and there is none. (b) The judge's stretches are "copied" but never checked to be in the message; an inexact one can be neither quoted nor left out. (c) With the second model down, over the daily bound or in a reserve episode the record says "not compared", and nowhere is that an accepted version. | spec:91, spec:66 (MT3 text), spec:192-193, design.md:74; spec:214, spec:447-449 | FACT | MT4, MT8, MT9: stretches validated by program; "not compared" is accepted and reported; a form for wordless messages |
| G-03 | Blocker | **A message that arrives during work stops that work.** The hold is by session: any order without a version denies all its acting calls, and a tool call does not say which order it serves. This contradicts MT1 ("work whose order already has its version goes on"). A merge, commit or deploy in hand, and a supervisor's messages to its sessions, stop half-way. Design exempts the supervision commands; the requirement does not. | spec:31 against spec:238-239; design.md:75-78 | FACT | MT10: say what an earlier accepted order may still do, and never hold a merge, rebase or deploy in progress |
| G-04 | Blocker | **Any held session can turn the whole module off.** `message-triage off` is a shell command that changes no file and no requirement asks for his order; `on` and `purge` are the same. One session ends the guarantee for the machine and can erase the evidence. `project-pause` refuses without his recent message; nothing like it here. | spec:374, spec:383-386, spec:238 (what is held), tasks.md:27 | FACT | MT16: `off`, `on`, `purge` only on his order typed in that session |
| G-05 | Blocker | **MT13 as written denies `Skill` and `AskUserQuestion`.** It holds every tool the other control does not look at unless it "only reads". `Skill` is not in `WORK_TOOLS` and does not read, so the session can never load the skill. The working gate never holds the question dialog (a questions session must be able to open one). | spec:309-310; design.md:87-88; lib/child_skills.py:42 (`WORK_TOOLS`), :16 (the dialog is never held), :468 (`Skill` handled apart) | FACT | MT13: a written never-held list: `Skill`, `AskUserQuestion`, `ToolSearch`, plan mode, stopping own tasks |
| G-06 | High | **An order can be answered with words and the turn closed.** "Conversation" is told at once, with "start no work", and confirmed behind. Only acting calls wait for the judge; nothing makes the end of the turn wait for the confirmation, or for a judge still running. A disagreement that comes after a short reply reaches nobody. | spec:115-117, spec:126-127, spec:264-265; design.md:43 | FACT | MT5, MT11: the end of the turn waits up to `total_s`; a late "order" is delivered with the next event |
| G-07 | High | **"Only continues" skips everything, on one cheap answer.** Such a message needs no version and no hold, with no second model (that is only for "conversation"). A yes to a new proposal is counted as going on, while the vote spec says it is a new order. MT19 measures neither this flag nor the recall of the stretches, on which MT8's "nothing left out" rests. With no open version it is undefined. | spec:74-77, spec:111, spec:168-169; spec:431-433; vote spec, RV2 "A yes to a proposal" | FACT | MT3, MT5, MT19: continuing only with an accepted version open; a yes to a proposal is an order; a zero bar for a lost request |
| G-08 | High | **The three-to-five rule is not honoured without a working vote control.** Without it the session types what "the voters answered": no program check, no majority rule, so it decides alone. With it installed, it acts only in supervised projects (RV1) and only where the ledger says it is being proven (RV12), so elsewhere the text says "its control holds" and nothing holds. The transcript can show three or more agents launched after the order. | spec:148-158; design.md:56-58; vote spec, RV1 and RV12 | FACT | MT6: check launched voters and majority in the transcript whenever no vote control acts in that project |
| G-09 | Medium | **Scheduled tasks would be judged as his.** D12 classifies by the rules of `human_turns.py`, whose prefixes lack `<scheduled-task`, and the hook gets no sender. The runs that revive supervisors or resume after an account change, in a supervised folder, would be told they are an order and have their messages held. | design.md:100-103; lib/human_turns.py:63-66; `global/hooks/fallback-gate:72` shows the marker | FACT | MT2: name the marker, add it to the probe |
| G-10 | Medium | **The judge call is neither probed nor required to be harmless.** The pilot ran outside the app hook. Task 1.1 writes down only what the hook receives: not whether a headless CLI started by it can log in, with which account (there are three, and the session carries account variables), with what inherited environment. "No tools, no settings, no MCP, no saved session" is only in design, so no test can fail, and the judge reads pasted text. If 1.1 finds no voice note in the prompt, MT12's default has no other way. | tasks.md:8-11; design.md:36-37; spec has no SHALL for it; `evidence/pilot.md` (Hook section) | FACT | Task 1.3 probe; a requirement with a test on the exact flags and environment |
| G-11 | Medium | **The skill guarantee of order 1 hangs from the experiment.** `observe` tells and holds nothing; a model or prompt without a measure works as `observe`; off and removal drop MT13 and MT14. A bar about classifying messages then switches off a guarantee that does not use the judge, and nothing says he is told. | spec:375-376, spec:432-433; design.md:93-94 | FACT | MT13, MT14 outside `mode` and MT19; on removal, move them or tell him in the command's answer |
| G-12 | Medium | **An order given in answer to a dialog is never judged or hydrated.** It is no `UserPromptSubmit`, the spec does not mention dialogs, and the ledger counts such an answer as an order. | spec:5-9; ledger spec, OL1 "Answered in a dialog" | FACT | MT1: judge the free text of an answer at `PostToolUse`, or say that it is out and why |
| G-13 | Medium | **An order carried by a skill command can be skipped.** "Commands of the app SHALL NOT be judged" does not except `/multiagente <order>`. And with no lock, the message that first loads the skill arrives before the project is "under" it (MT14), so that order is not judged. | spec:39, spec:7, spec:333-334; lib/child_skills.py `typed_skill` | FACT | MT1, MT2: a command with text is judged; the message that activates the skill too |

## Useful casuistics (notes, not counted)

- N-1 No scenario for "write this down": say which kind it is.
- N-2 A direct order gets a private record with the hydration method, not an OpenSpec change (design.md:61-70), and it is enforced only before changes: reading, answering and delegating start from the raw words. Say so to him.
- N-3 `work_gate` still asks for the role again after plain talk (lib/work_gate.py:351-353), so MT10 "talk while it works" (spec:257) can still be held by that control. The proposal lists this as current behaviour and nothing changes it.
- N-4 `wait_s` up to 10 and `total_s` 20 need hook timeouts above the 10 s used in `hooks.supervision.json`, or the output is lost (F1).
- N-5 MT14 says "no lock"; it must be "no lock that still supervises" (design F11). `child_skills` records a skill only while some lock file exists (lib/child_skills.py:456, :469), so this module has to record loads itself.
- N-6 `__pycache__` of `lib/message_triage/` survives an uninstall and can fail MT17's comparison.
- N-7 MT4 "pasted text does not decide" cannot fail with a false CLI, and MT18 asks for no injection cases in the real set.
- N-8 MT19 "25 % go up for a doubt": say that confirmations of "conversation" do not count.
- N-9 MT6 does not mention that a role he states himself wins over the vote (vote spec, RV7).
- N-10 MT3 takes its definitions from an unmerged spec (RV11): copy the words here. The record format of the vote that MT6 compares with is not given.
- N-11 The ledger's open requests may include talk of a call marked as such (OL17): MT4 should filter it (MT2).
- N-12 MT9: say whether answering a difference lifts the hold before it is compared again.
- N-13 Paused projects are not mentioned: say that his message there is judged and nothing else runs.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 13 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 0 |

## Verification (this document)

- **Verified:** by reading the change, `child_skills.py`, `human_turns.py`, `work_gate.py`, `shell_writes.py` (header), `supervised-skills-gate`, `hooks.*.json`, `modules/supervision.yaml`, `modules/core.yaml`, the removal loop of `plan.py`, and the two unmerged specs; CLI 2.1.358 help for the headless flags.
- **Not verified:** what the hook receives in the desktop app (voice, mid-turn, scheduled task); whether a headless call from a hook there can log in and with which account; the hooks documentation behind F1 to F4; the pilot figures; how `apply.py` and `behavior_check.py` treat removal. No suite or model call was run.

Gaps pending (mejora + apply): 13
