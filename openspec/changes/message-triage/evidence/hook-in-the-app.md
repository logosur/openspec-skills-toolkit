# What the prompt hook gets, and what the transcript has

30 December 2026, one machine, CLI and app 2.1.358. Shapes only: no text of anybody was kept.

## Seen by the agent that ran the probe

| What | Result |
|------|--------|
| Input of `UserPromptSubmit` in an app session (background notice), and in a headless run | `cwd`, `hook_event_name`, `permission_mode`, `prompt`, `prompt_id`, `scratchpad_dir`, `session_id`, `session_title`, `transcript_path`. No origin, no source |
| Transcript when that hook runs | no record with that prompt identifier; the last one is of the turn before. In a new session, no file |
| Transcript at the first tool call | the record is there; `promptId` is the `prompt_id` of the hook |
| Its marks (`origin.kind`, `turnOrigin`, `promptSource`) | typed: `human`, `human`, `sdk`. Notice: `task-notification`, `task_notification`, `system`. Another session: `peer`, `peer`. Scheduled task of the app: `task-notification`, subkind `scheduled-trigger`, `scheduled` |
| How automatic prompts open | with a tag of the app in 656 of 659, over a month of an installed hook |
| Answer of a dialog | a tool result inside the open turn; no new prompt |

## Seen in the local transcripts of this repository by the author

| What | Result |
|------|--------|
| Request by voice | 46 records with a human origin begin with a system reminder that says that the next line came from a voice call; 31 opened a turn and 15 came in the middle of one. This is a mark in the record itself, and the probe did not list it: it named only the separate system record |
| That separate record (`voice_call_talk`) | near the request, before it or after it, and in some cases not near: it is not used as the mark |
| Message in the middle of a turn | a `queued_command` attachment; the 138 human ones have an origin and `humanTurn`, and none has a prompt identifier |
| Block pasted by him | no mark found in any human record. It does not say if there was a pasted block: not proven |

## Seen by the implementer, 30 December 2026

CLI 2.1.358, one machine. Headless runs in a throwaway folder with a hook of its own, over invented text, and counts over the
local transcripts that keep only marks. «Headless» is not the app: each line says which one it was.

| What | Where | Result |
|------|-------|--------|
| Mark of a pasted block | local transcripts, human records | 18 records have `<pasted_content id="…">` and `</pasted_content id="…">` with the same four-character id on both; 2 of them in the middle of a turn. A pasted block **has** a mark in the record |
| Note of a voice request | local transcripts | 215 human records begin with a system reminder whose text says that the next line «came from a voice call»; all of them have it first |
| Image alone | local transcripts and headless | 43 human records with an image and no text. In headless the hook runs and gets an empty `prompt` |
| Message in the middle of a turn | headless | the hook runs, with the **same `prompt_id` as the message that opened the turn**. From the next event the transcript has a `queued_command` attachment with the text of the hook, byte for byte, with the pasted tags, and no prompt identifier. A headless one has no origin |
| Typed command of a skill, with text | headless | the hook gets the raw text (`/name words`). The record has other text (`<command-message>`, `<command-name>`, `<command-args>`) under the same prompt identifier. No `Skill` call follows |
| Call of `Skill` by the model | headless | `PreToolUse` and `PostToolUse` fire, with `tool_input.skill` |
| Record at the end of a turn with no tool call | headless | there, with the prompt identifier |
| Context from the hooks | headless | `additionalContext` of `UserPromptSubmit`, `PreToolUse` and `PostToolUse`, and the `reason` of a `Stop` block, all reach the model. The second `Stop` comes with `stop_hook_active` true and passes |
| Refusal of `PreToolUse` | app, a session of this repository | the text of a refusal of an installed control reached the session |
| Wake inside a session (task notification, report of a subagent) | app, the passive logger | the hook ran for them; the record was not there when it ran, and at a later message it was, with the same prompt identifier, the same length and a non-human origin |

## Unobserved until the owner writes in the app

The passive logger of the project writes, for each prompt, yes or no marks and never text. Each line below says what it will show.

| What (task 1.1) | What the log will show |
|------|------|
| (a) the hook runs for a typed message, a voice one, and one in the middle of a turn, typed and by voice | a row with no known opening; for the middle of a turn, the `prompt_id` of the row before |
| (b) the text of the hook has the note of the call | `prompt_marks.voice_note_first` |
| (c) the text of the hook has the pasted tags | `prompt_marks.pasted_open` and `pasted_close` (the record has them, above) |
| (d) what the hook gets for an image alone and for a command with text | `input.prompt.len`, `prompt_marks.empty`, `starts_slash`, `command_tag` |
| (e) the record of a typed or voice message has the text of the hook | in the next row, `previous[].by_id.len_equal`, or `previous[].queued_same_length` in the middle of a turn |
| (f) what comes when he types a command of a skill | the row itself; the call of `Skill` is not seen by this logger |

Task 1.2 in the app: only the refusal above. That `additionalContext` and the reason of a `Stop` reach a session of the app,
and that a second `Stop` passes there, are seen in headless only.

## What it means for the design

| Fact or decision | State |
|------------------|-------|
| F1, F4 | confirmed (headless), the block of a prompt was not tried: nothing here blocks one |
| F2 (no origin and no source in the input) | confirmed |
| F5 (no record at the prompt; there at the first tool call, with the identifier) | confirmed, app for notices and headless |
| F6 (middle of a turn: queued, no identifier) | confirmed (headless). New: the hook gets the identifier of the message that opened the turn, so a record found by that identifier is the opening one, not this one. D12 has to tell them apart by having seen the identifier before |
| F7 (voice note in the record) | confirmed. In the text of the hook: unobserved |
| F10 (answer of a dialog) | as seen before, not probed again |
| F19 (the hook runs in the app for typed, voice, middle of a turn) | unobserved; a wake inside a session is confirmed |
| D8 (second `Stop`) | confirmed (headless) |
| D9 (note of voice read from the record) | holds |
| D12, MT2 (found by identifier, or by text and time) | holds; the two texts were equal in headless. A typed command of a skill has another text in its record, and is found by its identifier |
| D16, MT25 (pasted blocks left out) | the app marks them: the narrower rule for an app without a mark is not needed, and stays as a guard |
| MT4 (image alone) | holds: the text is empty |
| MT23 (command of a skill; skill loaded) | holds |
| MT12, D4, MT11 (a text reaches the session) | holds in headless; unobserved in the app |

Nothing that was observed is denied, so task 1.4 sends nothing back to review. What is unobserved is not confirmed: each piece of
the module that rests on it stands aside when the fact does not hold (no record: nothing held).
