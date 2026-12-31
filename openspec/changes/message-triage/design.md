# Design — message-triage

FACT was read in the code or measured. INFERENCE follows from facts. HYPOTHESIS and UNKNOWN name the task that settles them.
Paths without a folder are in `global/scripts/lib/supervisor/`. What was seen in the app, and by whom: `evidence/hook-in-the-app.md`.

## Facts

| # | What | State |
|---|------|-------|
| F1 | `UserPromptSubmit` can add context or block. A block drops the message. Past its timeout the hook is cancelled and its output lost | FACT: https://code.claude.com/docs/en/hooks.md |
| F2 | It fires for messages of the owner, and also for scheduled tasks, reports of subagents and messages of other sessions. Its input has no origin and no source, in the app too. Only the text tells: automatic prompts open with a tag of the app (656 of 659 in a month). It is text, not a field to trust | FACT: docs, `evidence/` |
| F3 | A hook of type `prompt` answers only yes or no, and a no ends the turn. It cannot give a kind | FACT: same docs |
| F4 | `PreToolUse`, `PostToolUse` and `Stop` can add context too, and `PreToolUse` and `Stop` carry the `prompt_id` of the message | FACT: docs and pilot |
| F5 | When that hook runs, the transcript does not have the message yet, and in a new session there is no file. By the first tool call of the turn it is there, with `promptId` equal to the `prompt_id` of the hook and its origin: `human`, `task-notification`, `peer` | FACT: `evidence/` |
| F6 | The record of a message sent in the middle of a turn is a queued command with an origin and **no** prompt identifier | FACT: 138 human ones in local transcripts |
| F7 | A request by voice has the marks of a typed one. Its record begins with a note of the app that says that it came from a call; the other mark is a separate system record, before or after it. `human_turns.human_text` takes that note out, so `typed_since` gives a voice request as typed | FACT: the note in 46 requests of local transcripts. If the hook gets the note: UNKNOWN, task 1.1 |
| F19 | That the hook runs in the app for a typed message, a voice one, one in the middle of a turn and a wake inside a session | HYPOTHESIS, task 1.1. In a headless run it ran in the middle of a turn |
| F8 | The small model answers in 2.6 s (median), 4.6 s at most, for about 0.001 USD at list price | FACT, 16 invented messages |
| F9 | What the present control of the skill leaves out is now in the change `skill-every-session` | see its design |
| F10 | The answer of a dialog comes as the result of `AskUserQuestion`, with `questions` and `answers` | FACT: 99 answers in local transcripts, only their shape was read. It is a result inside the open turn: no new prompt |
| F11 | The words he typed in the calling session can be read back: `human_turns.typed_since` gives only what the app marks as human, without dialogs; it does not leave out voice (F7). `work_role_cmd.py` already asks that a quote be in them and name the role. `developer_presence.py` only proves that he wrote, and is not enough here | FACT |
| F12 | An uninstall cleans compiled caches; an install that leaves a module out removes its files one by one, and a `__pycache__` beside them would stay | FACT: `apply.py` |
| F13 | The app hook: which login, account and environment a headless call from it has. The pilot ran outside it, with every `CLAUDE*` variable removed | UNKNOWN, task 1.3 |
| F14 | With `session_roles` on, a product change waits for a declared role, and a feature for its OpenSpec steps. Any message that is not "go on" asks for the role again | FACT: `work_gate.py` |
| F15 | `shell_writes.changes(command, cwd)` says which files a command changes and what it commits. It stands alone | FACT |
| F16 | An install without a module that was there removes its files, its configuration and its hook entries | FACT: `plan.py`, `build`; `apply.py` |
| F17 | A test or a registered behaviour that disappears from the repository needs a waiver approved by the owner | FACT: `behavior_check.py` |
| F18 | `order-ledger` keeps each message as an order until somebody says otherwise, gives it a place through its own reader, and has its words read only through its command. `feature-or-fix-by-vote` gives voters a fixed brief to which nobody can add | FACT: their specs, branch in review |

## Decisions

**D1. A module that hangs from nothing.** `global/modules/message-triage.yaml`, `depends: [core, supervision]`. It has its own
hook, command `message-triage`, library `lib/message_triage/`, settings fragment, configuration, contract and tests. It calls
functions of the supervision library and changes none. If one is missing or fails, that part stands aside and is logged.

**D2. How the judge is called.** `UserPromptSubmit` writes a private job, starts a detached process and returns at once: no
hook waits for a model, so his message is never delayed. The context it adds says that the message is being read and counts
as an order until it is. What the reading says is told at the next call of the session (a read too), or at the end of the
turn. The record of a message keeps the size the transcript had when it arrived, so its sender is found however much the turn
writes afterwards; what cannot be read counts as his, and only a transcript that names another origin lets it go. A new
prompt identifier is a new turn, also after an interrupted one; a message with the identifier of the open turn, or whose
record is a queued command, came in the middle of it.

The call is `claude -p` with `--safe-mode --tools "" --strict-mcp-config --no-session-persistence`, a fixed system prompt and
`--json-schema`. The environment is built from a written list (`HOME`, `PATH`, `LANG`, the folder of the login), not copied, so
no variable of the session, account or key gets in; to it are added the mark and `CLAUDE_CODE_DISABLE_ADVISOR_TOOL`, without
which the call keeps a tool of the server although it says `--tools ""` (probe, `evidence/judge-from-the-app.md`). The recursion is cut twice: no hook is loaded, and a mark in the
environment makes ours leave. All of it is MT24, with a test. If task 1.3 shows that it cannot log in from the app, the
design stops there: a service of the user started by `systemd` would be the second way, and it needs its own decision.

**D3. The small model judges, and two have to agree on anything that skips work.** `claude-haiku-5-5` answers with the stretches
that ask for something, the kind, and whether it only goes on. The costly mistakes are to call an order talk, and to call a
new order "going on". So both need `claude-sonnet-5-6` to say the same. A closed list of words ("go on" and the like, the one
the supervision has) needs no model, and only with an accepted version open. A yes to a proposal is a new order: the proposal is
what gets hydrated. "Doubtful" goes to the second one too. No answer, no agreement or a second doubt: order. The confidence that a model
declares about itself is not used: we have no measure that it separates right from wrong.

**D4. The session cannot overrule it in silence.** The kind comes from outside the session. If the message is an order and the
turn ends with no version and no reason, the end is held once. The session can say that it was talk, or that he took it back,
with a reason; that is kept and listed. The end waits for a judge that is still working, up to `total_s`, so a quick answer in
words does not escape.

**D5. The vote stays.** The owner wants three to five agents to choose between the full flow and a direct fix. One cheap
model is not that, so it does not replace the vote, and it does not filter it: "direct" from the judge does not skip the vote,
and "feature" does not spare it. The judge separates talk from orders, which the vote does not do. Its proposal is not shown to
the voters, because it would lean them. Afterwards the program compares the two and lists where they differ: that is the audit.

- With `feature-or-fix-by-vote` installed, its control asks for the vote and holds the product.
- Where it does not act (not installed, a project without supervision, or before it is being proven there), this piece reads the
  vote itself (MT29): `message-triage brief` gives the text and fixes the number, the session launches the agents, and the
  program finds in the transcripts the agents, that exact text, their votes and the majority. With no valid vote: feature.
- The vote hangs from the change of the product, not from what the session wrote down. With a version, with a reason or with
  nothing, a changed product needs the vote, his words, or its OpenSpec change (MT14). A reason opens the edit (MT10), so
  the session is never stuck; it does not spare the vote. An order that arrives in the middle of a turn has its record at the
  end, so each change made until then counts for it too. That can flag it for a change of the first order: one extra hold, and
  the list says so. The end is held once for this and once at most for MT11, each with its own
  mark in the record of the order, and an error lifts both.
- What that does not enforce, and until the vote piece acts in that project: that the voters did not see an opinion somewhere
  else in the repository; and that the change stops while it is worked as direct without a vote (the end is held once and it is
  listed, the edit is not held). A brief asked twice for one order gives the first text again.
- His own words on the role win over the vote and the judge, when they name it (MT27). The program reads the whole sentence of his
  message, because a quote can leave out the «not». A verb such as «fix» in an order names no role.
- An order that changes no product file (wake a session, find out why) needs no vote, as in that change.

**D6. The active session hydrates.** It has the whole conversation, the code and the open work, and its cache is warm. The
judge sees a few thousand tokens and would invent the rest. A new agent would pay for a cold context and know less. What the
session cannot do is check itself, so another model compares (D7). The method is the one of `20-openspec-hydrate-spec`:
requirements that can fail, a check for each, limits, doubts with a name.

- Direct order: a private record, as short as one requirement and its check. It uses the method of OpenSpec, and it is not an
  OpenSpec change: a folder in the repository for each change of a word would bury the real ones. He has to be told this.
- Feature: the OpenSpec change is the hydration. The private record only ties each stretch of his words to a requirement.
- Only goes on with something open: no new record; it works under the one that order has.

**D7. The comparison.** `message-triage hydrate` first checks by program: every requirement quotes a stretch that is in the
message, has its check, and every stretch that the judge saw asking is covered or named as not done. Then the small model
compares literal and hydrated. A difference goes back to the session, that corrects or answers it. The stronger
model says who is right about an answer. If it still differs, the work goes on with the literal words and the difference is
told. The comparison never holds anything: a version is accepted by the program alone, and "not compared" is a valid state.

**D8. No change before the version or a reason.** The first draft held until a version was *accepted*, and had no way out. The second
let the same call pass when repeated, and that made hydration optional every time, which is not what was ordered. Now an acting
call is denied until one of two records exists. Both are written by the session and checked by program:

| What opens it | Needs a model | Can be refused |
|---------------|---------------|----------------|
| the version | no | only if it is incomplete, and the text says what is missing |
| a reason, one for each order | no | only if it is empty |

So nothing gets stuck, and the reason costs more than it saves: it is said to him in one line and listed beside his words (MT28).
Both can also be left as a file in the scratch folder, for a session that may not run the command. A session that may
write no file at all has no change to be held.

Only for an order that opened the turn. One that arrives in the middle of work is asked for at the end, because a call does not say
which order it serves. That end is held once: a turn that cannot end burns tokens, and the order stays open, so the first
change of his next message meets it again. A subagent launched after the order is held like the session, or delegating would be the
way round; `work_role.at_work_since` tells it from one already at work, and in doubt it is not held.

Never held or delayed: a merge, rebase, push or deploy, anything while the repository is in the middle of one (`recycle.py`
already lists the marks), `Skill`, `ToolSearch`, `AskUserQuestion`, messages between sessions, launching agents, and the command
of this piece. An error of the module lifts its hold. The hook never answers "allow", so no other control is relaxed.

"Once", at the end, is kept in the record of the order, not read from `stop_hook_active`: another control may have held that end before. With
that flag set and no record that can be read, ours lets the turn end. A turn that he interrupts leaves no end: the next message
then counts as "in the middle", which only removes the hold.

**D9. Showing him what was understood.** `show_understanding`: `voice` (default), `always` or `never`. Dictation is where words
arrive changed, so there he gets up to three lines before the work, with the doubts. It never waits for his answer. He has not
confirmed the default; it is one key. `hydrate` looks for the note of the call in the record of the message, which is there by
then (F5, F7), so this does not hang from what the hook gets. An order worked with a reason gets the lines too: `reason` answers
like `hydrate`.

**D10. The skill is not here.** That every session of a project under the skill loads it is permanent, and this is an experiment. It
is a change of its own, `skill-every-session`, in the piece that already holds the sessions. A separate change and not a part of this one,
because it edits files of the supervision, has another life and can land first. It reads nothing of this module, and `off`,
`observe`, an unmeasured model or the removal do not touch it. This module only asks that piece if a project is under the
skill; without it, only a lock counts.

**D11. With the ledger, and without it.** Read only, through its command: the open requests as context for the judge, and the
identifier of the order. This change never marks a request as answered or finished, never orders them, and leaves the talk that
was not delivered to the ledger. Its reader cuts and places; this judge only gives a kind. Without the ledger, the context is his last
messages from the transcript.

**What waits (MT10).** The hook entry takes every tool but the ones that only read, load or ask (the matcher of the
supervised skills gate), and the hook decides. Holding by default is the point: a list of the tools that act is never
complete. A shell command is read with the tokenizer of the supervision library; anything it cannot read, and any program
not on the short list of readers, waits. So a test run waits too, until the version is written: the price of one line.
Release commands stay free by the same parsing, part by part. What a program writes by itself once it is allowed to run is
not seen, and nothing here claims it is.

**D12. Which messages.** Those of a session of a project under the skill, the supervisor's too, and in a paused project only that
message. A dialog he answered is his: it is a tool result, has no origin, and needs none. Three ways in: the prompt; the answer of a dialog, at `PostToolUse` of `AskUserQuestion`, typed or chosen; and the message
that made the session load the skill, when `Skill` ends. In a command of a skill, the text behind it is the message.

Not: subagents, headless runs, notices, scheduled tasks, messages of other sessions, commands of the app, talk of a call. The
hook gets no sender and the transcript does not have the message yet (F2, F5), so it goes in two steps:

| | When the prompt arrives | From the first acting call, or at the end of the turn |
|---|---|---|
| What is known | the text, and the conversation up to the turn before | the origin, the note of voice, the image |
| Known opening of the app | not judged | if the origin is human after all, it is judged then |
| Anything else | judged, and told as being read | human: his. Another origin: dropped, and the session is told. None, or no record: held as his, listed |
| What is held | nothing | MT10, MT11, MT14 |
| Commands | the text says it: a typed command of a skill counts as its load | a load by the `Skill` tool |

The record is found by its prompt identifier, or by its text and its time when it came in the middle of a turn (F6).
If the two texts differ, the sender cannot be told and the order is held as his; task 1.1 (e) looks at
whether they match. Only a transcript that names another origin lets a message go: an order of his that is not held costs
more than a machine text that asks for one reason, which the reason command closes in one line.

**D16. What proves that he turned the switch.** Recent words are not enough: the order that holds a session is always recent. The
sentence has to name the piece and the action, in a text the app marks as typed, without what was pasted. If the app
leaves no mark on a pasted block (task 1.1), only a message that is nothing but that order counts. By voice it cannot be
done: he has his terminal, or the next typed message. A voice request has the marks of a typed one, so the check looks for the
note of the call in the raw record, before `typed_since` takes it out (F7). If a version of the app stops writing that note, a
sentence he says by voice would count: it would still be his, and task 1.1 looks at it.

A sentence is taken only from a message that both arrived as a prompt (the hook notes a mark of each one that names the
piece: its hash, the session, the time, the size of the transcript and whether a switch used it, no word) and stands in the transcript as typed: a line a program writes into the
transcript never arrived. The sentence is read by its grammar, not by two words in it: a verb of the action governs the name,
quotations, reported speech, questions, negated or conditional verbs are dropped. A list of forms is not the whole of a
language: a form it lacks is refused, and the way out is his terminal or plainer words.

No model is asked. A cheap reading of his order was tried and removed: any program named like the CLI on the path of the
session could answer yes, and a yes or a no of a model decided alone. The program decides by fixed rules, the same in the
command and in the guard (also the one that stops the module being dropped from the override):

- the newest message of this session that names the piece decides, typed or spoken. A spoken one orders nothing and cancels
  what came before it; one that the transcript does not give yet, or one whose arrival was not noted, does the same;
- forms with a pronoun attached count («apágame», «quítame», «desactívalo»);
- a negation before the verb in its clause refuses, and in the whole sentence when the clause leans on it («que apagues»,
  «a apagar», an infinitive); so does a verb that only states a purpose («para apagar») or a condition;
- «para» is an order only when the whole message is that word and the name: anywhere else it may mean «for».

Every refusal prints the sentence that is sure to work and says that his own terminal always does.

**The choice is recorded apart.** A shell cannot be fully read, so refusing the writes that show is not enough. His last
choice is in `~/.claude/state/message-triage-switch.json`, written by `on`, `off` and `mode` (and, the first time, from the
configuration it finds enabled), removed by `purge`. Every run of the hook compares it with the configuration and applies his
choice where they differ. So editing the override and installing does not switch it: the command does. The guard runs before
the «off» exit, so a session cannot switch it either way.

**The honest limit.** A process of the same user can write any file of the user, this record included, and can forge the
note of an arrival: what is stopped is what the text of a call shows, and what is detected is a change to one side. A program
that changes both sides, or removes the hook from the settings of the app, is not seen by this piece. The claim is «refused
where seen, detected and undone otherwise», not «impossible».

**D13. Bounds.** At most 5 calls for a message, 3 judges at once and `max_usd_per_day` (3 USD at list price). Beyond that, "not
judged". INFERENCE: 175 messages, the highest day counted, cost between 0.5 and 2.2 USD, depending on how warm the cache of the
second model is. In an episode of the reserve provider no call goes to the plan.

**D14. Off, and out.**

| What | How | Effect |
|------|-----|--------|
| Off | `message-triage off`, from his terminal, or with a typed sentence of his that asks for it (D16). It records the choice and writes the private override, so the next install keeps it | Next event. The hook only keeps the switch: it judges, says and holds nothing |
| Watch only | `"mode": "observe"` | Judges and counts. Says nothing, holds nothing |
| Out of the machine | take `message-triage` out of `modules` in the override, and `install` (or `uninstall`) | Files, configuration and hook entries gone, and what `purge` deletes: the module lists its records and the two override keys its switch writes under `on_removal`, which the installer applies when it leaves, after its hooks. No `__pycache__` stays (F12). A version left in the temporary folder of the machine stays until that folder is cleared |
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
| If a project is under the skill | domain | here: `lock.py`; `child_skills.py` after `skill-every-session` | use, not edited |
| What he typed here a moment ago | domain | here: `human_turns.typed_since`, and the pattern of `work_role_cmd.py` | use |
| Off by default, private override, removal | domain | here: modules and `toolkit_config`; `resume-approval` is the pattern | use |
| Hydration method | domain | here: `20-openspec-hydrate-spec` | use |
| Judge inside a hook | common | platform: hook of type `prompt` | no: F3 |
| Kind of a message by similarity to examples | common | `aurelio-labs/semantic-router`, 4 112 stars, MIT; `vllm-project/semantic-router`, 7 036, Apache-2.0 | nothing taken. They need an embedding model or a server, and a short order only makes sense with its conversation |
| Choose the model for a prompt | common | `lm-sys/RouteLLM`, 5 811, Apache-2.0; `katanemo/plano`, 7 164, Apache-2.0; `musistudio/claude-code-router`, 38 763, MIT | nothing taken. They choose who answers, not what the message is |
| From a cheap model up to a strong one | common | `stanford-futuredata/FrugalGPT`, 297, Apache-2.0 | the known idea of a cascade; no code |
| Improve a prompt from a hook | common | `severity1/claude-code-prompt-improver`, 1 995, MIT, read at `50aae187bb4f08b852f318234b654df3332726a4` | nothing taken. The active model judges itself, and it asks the user questions |
| Same, with a small model | common | `SamitMohnot/prompt-preflight`, 1, MIT, read at `ef93e4e0571cb71f2b5e1fb6e7dcd87b35a93a75`; `GaZmagik/claude-prompt-improver`, 4, MIT, read at `690db0b4fa34ce8478e08c38c818cb6c4a3b5846` | no code. The first one agrees with two choices of ours: a failure lets the message through, and the original wins on any conflict. Both skip short prompts, which here would lose the shortest orders |
| Evaluate prompts | common | `promptfoo/promptfoo`, 29 029, MIT | not added: the set is small and `unittest` runs it |

No project was found that tells talk from orders in a coding session and asks for the hydrated order before the work.

**His message waits for nobody.** The hook of the prompt waits half a second at most for all its locks together; a
message it cannot write into the record is left beside it and taken in by the next event that holds the record, unjudged,
so as an order. A desktop notice is sent by a detached process that nothing waits for.

**A change that waives a vote is a new one.** The names of the changes are noted when each message arrives (the checkouts of
the project and of the folder of the session). A change that was there is accepted as the change of the order when it quotes
him, and waives nothing; with no note (a message taken in late, an older record) none does, and the vote is the way out. Not
seen: who created a new change, another session or a merge in the meantime included.

**What is damaged is told.** A record that cannot be read is put aside (or, for the arrivals, rebuilt) and noted in
`untold/`; the supervisor of the project hears of it once. What was told about a restored switch lives in the record of his
choice, not in a file of its own.

## Limits

- No program can prove that the session thinks from the hydrated version. It proves that the version exists before the first
  change, and what the comparison said.
- A program that a command runs can change files that its text does not show (F15).
- While an order is not hydrated every acting call is held: files, commits, new sessions, shell that can write, browser,
  publishing and connectors. Reading, answering and a message to a session start from the raw words.
- **Leaving the module out is a switch.** The guard refuses a session a change that drops it from `modules` in
  `override.yaml`, and an install that takes it out keeps his recorded choice and leaves word for the supervisor. It does not
  see a list changed by a program a command runs, `uninstall` or `install --modules` typed with another list, or an override
  kept somewhere the installed configuration does not point to; for those there is only the word left behind.
- A reason can be a bad one. The program does not judge it; he does, in the list.
- After plain talk, the control of roles still asks for the role again (`work_gate.py`). It is of another piece and stays so.
- The checks on who runs the switch see the command, its session and the terminal it hangs from, the guard sees what the
  text of a call writes, and the recorded choice shows a change made to the configuration alone. A program written to deceive
  them, by a session with the same user, is not stopped (D16).
- **It cannot be built:** to know who sent a prompt when it arrives, or that it came by voice or with an image. So until the first
  acting call, an automatic prompt with an opening we do not know costs a call to the judge and leaves a note, corrected later,
  and a turn that only answers gets its sender at the end. No requirement needs more than that.
- If the app does not run the hook for a message, that message is not judged. `report` counts them from the transcript.
- A message with an image is judged by its text; an image alone is an order.
- The two judges are of the same family and can share a mistake. The bar of MT19 measures them together.

## Open

| # | What | State | Settled by |
|---|------|-------|-----------|
| U1 | If the hook runs in the app for a typed, a voice and a middle-of-a-turn message; if a pasted block has a mark; if the record is there at the end of a turn with no tool call; what comes when a skill loads | UNKNOWN | task 1.1 |
| U2 | If the bar is met with real messages | HYPOTHESIS | task 6.2, local, not committed |
| U3 | Time of the judge on a machine under more load | UNKNOWN | task 6.1, `observe` |
| U4 | If he wants the lines of D9 always, only by voice or never | his choice | one key; default `voice` |
| U5 | If a headless call works from the app's hook | UNKNOWN | task 1.3; without it nothing here is built |
| U6 | How often a session gives a reason in place of a version | UNKNOWN | task 6.3; if it is often, D8 is not enough |

## The reviews of 30 December

Numbers of `GAPS.md` against the requirements of today. MT13, MT14 and MT15 there are of the first version. The reviewer
decides if each one is closed.

| Gap | Where it is answered |
|-----|----------------------|
| G-01 | MT28 (a reason always opens), MT11, MT13; D8 |
| G-02 | MT3 (stretches checked), MT4 (image), MT8 (accepted by program, "not compared"); D7 |
| G-03 | MT10, MT13 (middle of a turn, merge, supervisor); D8 |
| G-04 | MT25; F11, D16 |
| G-05 | `skill-every-session` SE1; here MT13 |
| G-06 | MT5, MT11 |
| G-07 | MT15, MT19; D3 |
| G-08 | MT14 (version, reason or neither; in the middle of a turn), MT29, MT27; D5, with what is not enforced |
| G-09 | MT2; D12; task 1.1 |
| G-10 | MT24, MT12; D2, D9; tasks 1.2 and 1.3 |
| G-11 | `skill-every-session` SE4; MT17; D10 |
| G-12 | MT23; F10 |
| G-13 | MT23; D12 |
| G-14 | MT10, MT28; D8 |
| N-2, N-14, N-15, N-16 of the second | task 6.4 · MT23, D12 · tasks 1.1 and 1.4 · Limits |
| N-1 to N-13 | MT22 · D6 and Limits · Limits · MT1 · SE2 · MT17 · MT18 · MT19 · MT6 · MT22, MT14 · MT2 · MT9 · MT1 |

## Evidence map

| Requirement | Rests on |
|-------------|----------|
| MT1, MT2, MT23 | F1, F2, F4, F5, F6, F8, F10, F19; D2, D12 |
| MT3, MT4, MT5, MT15, MT22 | F8, pilot; D3, D4 |
| MT6, MT14, MT27, MT29 | F11, F14, F18; D5 |
| MT7, MT8, MT9 | pilot; D6, D7 |
| MT10, MT11, MT13, MT28 | F4, F15; D8 |
| MT12 | F5, F7; D9 |
| MT16, MT17, MT25 | F7, F11, F12, F16, F17; D14, D16 |
| MT18, MT19, MT20, MT21 | pilot; D13, D15 |
| MT24 | F13; D2 |
| MT26 | F18; D11 |
