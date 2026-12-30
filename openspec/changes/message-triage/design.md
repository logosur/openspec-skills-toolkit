# Design — message-triage

FACT was read in the code or measured. INFERENCE follows from facts. HYPOTHESIS and UNKNOWN name the task that settles them.
Paths without a folder are in `global/scripts/lib/supervisor/`.

## Facts

| # | What | State |
|---|------|-------|
| F1 | `UserPromptSubmit` can add context or block. A block drops the message. Past its timeout the hook is cancelled and its output lost | FACT: https://code.claude.com/docs/en/hooks.md |
| F2 | It fires for messages of the owner, and also for scheduled tasks, reports of subagents and messages of other sessions. No field tells who sent it | FACT: docs and `evidence/pilot.md` |
| F3 | A hook of type `prompt` answers only yes or no, and a no ends the turn. It cannot give a kind | FACT: same docs |
| F4 | `PreToolUse`, `PostToolUse` and `Stop` can add context too, and `PreToolUse` and `Stop` carry the `prompt_id` of the message | FACT: docs and pilot |
| F5 | In the transcript, a message of the owner has `origin.kind: human`, or is a queued command with `humanTurn: true`. The talk of a call is a system record marked as not typed. `human_turns.py` already tells them apart | FACT |
| F6 | A voice message begins with a note of the app saying that it came from a call, was transcribed, and may join several things | FACT in the transcript. That the hook gets the note in `prompt`: UNKNOWN, task 1.1 |
| F7 | The hook ran for some messages sent in the middle of a turn in the desktop app. That it runs for all: HYPOTHESIS, task 1.1 | — |
| F8 | The small model answers in 2.6 s (median), 4.6 s at most, for about 0.001 USD at list price | FACT, 16 invented messages |
| F9 | `supervised-skills-gate` covers every work session of a project with a lock (live, or up to 24 h after its last beat), whoever opened it, and the questions, closing and reports sessions. It tells them, holds their work tools, holds the end of the turn once and marks them in the census | FACT: `child_skills.py`, `judge` and `gate` |
| F10 | It looks only at `WORK_TOOLS` and the app terminal. The browser tools, publishing an artifact, archiving or changing a session, scheduled tasks and the tools of other connectors pass without the skill | FACT: `child_skills.py:42`, `gate`, and the matcher in `hooks.supervision.json` |
| F11 | With no lock it holds nobody, even when a session of the project has the skill active. A lock older than 24 h is the same case | FACT: `judge` |
| F12 | The owner of the lock is exempt there. Its own control asks for proof in the transcript that it loaded the skill, and holds the end of its turn | FACT: `hook.py`, `beat --skill-seen`. Nothing is missing |
| F13 | Subagents, headless runs and projects on the reserve provider are exempt on purpose | FACT: `pending`, `judge` |
| F14 | With `session_roles` on, a product change waits for a declared role, and a feature for its OpenSpec steps. Any message that is not "go on" asks for the role again | FACT: `work_gate.py` |
| F15 | `shell_writes.changes(command, cwd)` says which files a command changes and what it commits. It stands alone | FACT |
| F16 | An install without a module that was there removes its files, its configuration and its hook entries | FACT: `plan.py`, `build`; `apply.py` |
| F17 | A test or a registered behaviour that disappears from the repository needs a waiver approved by the owner | FACT: `behavior_check.py` |
| F18 | `order-ledger` keeps each message as an order until somebody says otherwise, gives it a place through its own reader, and has its words read only through its command. `feature-or-fix-by-vote` gives voters a fixed brief to which nobody can add | FACT: their specs, branch in review |

## Decisions

**D1. A module that hangs from nothing.** `global/modules/message-triage.yaml`, `depends: [core, supervision]`. It has its own
hook, command `message-triage`, library `lib/message_triage/`, settings fragment, configuration, contract and tests. It calls
functions of the supervision library and changes none. If one is missing or fails, that part stands aside and is logged.

**D2. How the judge is called.** `UserPromptSubmit` writes a private job, starts a detached process and waits up to `wait_s`
(6 s; 10 at most). The process runs the CLI headless with the login of the plan, no tools, no settings, no saved session, a
fixed system prompt and a JSON schema. The hook then adds one short context, with the kind or with "not judged yet, treat it as
an order". A late answer comes with the next tool call or at the end of the turn. A detached process, because the time limit
of a hook would throw away an answer that arrives a second late. A mark in the environment stops the judge from judging itself.

**D3. The small model judges, and two have to agree on "conversation".** `claude-haiku-5-5` answers with the stretches that ask
for something, the kind, and whether it only continues something open. The one costly mistake is to call an order talk, so
"conversation" is told at once and confirmed behind by `claude-sonnet-5-6`. If the second one disagrees, it is an order. "Doubtful"
goes to the second one too. No answer, no agreement or a second doubt: order. The confidence that a model declares about itself is not
used: we have no measure that it separates right from wrong.

**D4. The session cannot overrule it in silence.** The kind comes from outside the session. If the message is an order and the
turn ends with no hydrated version and no reason, the end is held once. The session can say that it was talk, with a reason,
and that disagreement is kept and listed.

**D5. The vote stays.** The owner wants three to five agents to choose between the full flow and a direct fix. One cheap
model is not that, so it does not replace the vote, and it does not filter it: "direct" from the judge does not skip the vote,
and "feature" does not spare it. The judge separates talk from orders, which the vote does not do. Its proposal is not shown to
the voters, because it would lean them. Afterwards the program compares the two and lists where they differ: that is the audit.

- With `feature-or-fix-by-vote` installed, its control asks for the vote and holds the product.
- Without it, the context asks for three read-only agents, or for the full flow. No program checks that these votes are
  real. The report says so.
- An order that changes no product file (wake a session, find out why) needs no vote, as in that change.

**D6. The active session hydrates.** It has the whole conversation, the code and the open work, and its cache is warm. The
judge sees a few thousand tokens and would invent the rest. A new agent would pay for a cold context and know less. What the
session cannot do is check itself, so another model compares (D7). The method is the one of `20-openspec-hydrate-spec`:
requirements that can fail, a check for each, limits, doubts with a name.

- Direct order: a record, as short as one requirement and its check.
- Feature: the OpenSpec change is the hydration. The private record only ties each stretch of his words to a requirement.
- Only goes on with something open: no new record; it works under the one that order has.

**D7. The comparison.** `message-triage hydrate` first checks by program: every requirement quotes a stretch that is in the
message, has its check, and every stretch that the judge saw asking is covered or named as not done. Then the small model
compares literal and hydrated. A difference goes back to the session, that corrects or answers it. After two rounds the
stronger model decides. If it still differs, the work goes on with the literal words and the difference is told.

**D8. What is held.** Before the hydrated version exists: a change to a file, a commit, opening or writing to another session,
and the app terminal. Not held: reading, searching, tests, agents (the voters and the explorers are agents), questions to the
owner, `openspec/changes/`, the scratch folder, and the commands of the supervision. A subagent launched after the order is held too,
or the session would delegate the edit; `work_role.at_work_since` tells it from one that was already at work. A hold only adds a refusal; the hook never
answers "allow", so no other control is relaxed. An error of the module lifts its own hold.

**D9. Showing him what was understood.** `show_understanding`: `voice` (default), `always` or `never`. Dictation is where words
arrive changed, so there he gets up to three lines before the work, with the doubts. It never waits for his answer. He has not
confirmed the default; it is one key.

**D10. The skill.** What is missing is F10 and F11, and nothing else.

- F10: this hook asks `child_skills.pending` for the tools the other control does not look at. Every tool that is not in a
  short list of reading tools counts, so a new tool is covered from its first day.
- F11: when a session loads the supervision or the multi-agent skill, the project counts as under that skill for 24 h after
  its last sign of life. The other sessions are told to load the same skill, for their own order only: they take no lock and no
  pending work. INFERENCE from his words. `skill_without_lock` turns off this part.

These two live here so that nothing else is edited. If the module is removed and they are still wanted, they move to the
supervision piece. That is a decision of that day.

**D11. With the ledger, and without it.** Read only, through its command: the open requests as context for the judge, and the
identifier of the order. This change never marks a request as answered or finished, never orders them, and leaves the talk that
was not delivered to the ledger. Its reader cuts and places; this judge only gives a kind. Without the ledger, the context is his last
messages from the transcript.

**D12. Which messages.** Those of a session of a project under the skill, the supervisor's too. Not: subagents, headless
runs, notices, messages of other sessions, commands of the app. The text of the hook is classified by the same rules as
`human_turns.py`. What cannot be told apart is judged, and that gives it no authority: this module authorises nothing.

**D13. Bounds.** At most 5 calls for a message, 3 judges at once and `max_usd_per_day` (3 USD at list price). Beyond that, "not
judged". INFERENCE: 175 messages, the highest day counted, cost between 0.5 and 2.2 USD, depending on how warm the cache of the
second model is. In an episode of the reserve provider no call goes to the plan.

**D14. Off, and out.**

| What | How | Effect |
|------|-----|--------|
| Off | `{"enabled": false}` in the private override, `config/message-triage.json`, and `install`. At once: `message-triage off` | Next message. The hook leaves on its first read |
| Watch only | `"mode": "observe"` | Judges and counts. Says nothing, holds nothing |
| Out of the machine | take `message-triage` out of `modules` in the override, and `install`; `message-triage purge` before it deletes the records | Files, configuration and hook entries gone |
| Out of the toolkit | delete the files listed in the header of the module, and its row in `README.md` | The tests that go need the waiver of F17, that is, his order |

`review_after` in the configuration is a date. Past it, `status` and `report` say that it is time to try the app without it.

**D15. Privacy.** The records are in `~/.claude/state/message-triage/`, only for the user, for 30 days. They hold his words, as
the transcripts do. Nothing of that goes to a repository, a log or a commit. The judge sends text to the same provider the session uses.

## Reuse

Searched in this order: this repository, the platform, libraries, and projects on GitHub and the web (30 December
2026). Control search: "semantic router" on GitHub returns the two known projects. Four searches there for an intent classifier
in a Claude Code hook returned nothing; the hook projects below came from the web.

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Whose message it is | domain | here: `human_turns.py` | use |
| Which files a command changes | common | here: `shell_writes.py` | use |
| Who needs the skill, and proof of it | domain | here: `child_skills.py` | use, not edited |
| Off by default, private override, removal | domain | here: modules and `toolkit_config`; `resume-approval` is the pattern | use |
| Hydration method | domain | here: `20-openspec-hydrate-spec` | use |
| Judge inside a hook | common | platform: hook of type `prompt` | no: F3 |
| Kind of a message by similarity to examples | common | `aurelio-labs/semantic-router`, 4 112 stars, MIT; `vllm-project/semantic-router`, 7 036, Apache-2.0 | nothing taken. They need an embedding model or a server, and a short order only makes sense with its conversation |
| Choose the model for a prompt | common | `lm-sys/RouteLLM`, 5 811, Apache-2.0; `katanemo/plano`, 7 164, Apache-2.0; `musistudio/claude-code-router`, 38 763, MIT | nothing taken. They choose who answers, not what the message is |
| From a cheap model up to a strong one | common | `stanford-futuredata/FrugalGPT`, 297, Apache-2.0 | the known idea of a cascade; no code |
| Improve a prompt from a hook | common | `severity1/claude-code-prompt-improver`, 1 995, MIT, read at `50aae187bb4f08b852f318234b654df3332726a4` | nothing taken. The active model judges itself, and it asks the user questions |
| Same, with a small model | common | `SamitMohnot/prompt-preflight`, 1, MIT, read at `ef93e4e0571cb71f2b5e1fb6e7dcd87b35a93a75`; `GaZmagik/claude-prompt-improver`, 4, MIT, read at `690db0b4fa34ce8478e08c38c818cb6c4a3b5846` | no code. The first one agrees with two choices of ours: a failure lets the message through, and the original wins on any conflict. Both skip short prompts, which here would lose the shortest orders |
| Evaluate prompts | common | `promptfoo/promptfoo`, 29 029, MIT | not added: the set is small and `unittest` runs it |

No project was found that tells talk from orders in a coding session and holds the work until the order is hydrated.

## Limits

- No program can prove that the session thinks from the hydrated version. It proves that the version exists before the first
  change, and what the comparison said.
- A program that a command runs can change files that its text does not show (F15).
- If the app does not run the hook for a message, that message is not judged. `report` counts them from the transcript.
- A message with an image is judged by its text; an image alone is an order.
- The two judges are of the same family and can share a mistake. The bar of MT19 measures them together.

## Open

| # | What | State | Settled by |
|---|------|-------|-----------|
| U1 | The exact text the hook gets for a voice message, and if it runs for every message in the middle of a turn | UNKNOWN | task 1.1 |
| U2 | If the bar is met with real messages | HYPOTHESIS | task 6.2, local, not committed |
| U3 | Time of the judge on a machine under more load | UNKNOWN | task 6.1, `observe` |
| U4 | If he wants the lines of D9 always, only by voice or never | his choice | one key; default `voice` |

## Evidence map

| Requirement | Rests on |
|-------------|----------|
| MT1, MT2 | F1, F2, F4, F5, F8; D2, D12 |
| MT3, MT4, MT5 | F8, pilot; D3, D4 |
| MT6 | F14, F18; D5 |
| MT7, MT8, MT9, MT10, MT11 | F15, pilot; D6, D7, D8 |
| MT12 | D9 |
| MT13, MT14 | F9 to F13; D10 |
| MT15 | F18; D11 |
| MT16, MT17 | F16, F17; D13, D14 |
| MT18, MT19, MT20, MT21 | pilot; D13, D15 |
