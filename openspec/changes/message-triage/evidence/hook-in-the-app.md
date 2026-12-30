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

## Not seen yet

- That the hook runs in the app for a typed message, a voice one, one in the middle of a turn, or a wake inside a session.
- If the text the hook gets has the note of the call, and if, in the middle of a turn, it is the text of the record.
- If a pasted block has a mark; what comes for an image alone; the record at the end of a turn with no tool call; the end of `Skill`.
- What `PreToolUse`, `PostToolUse` and `Stop` can bring to a session of the app (task 1.2), and the call to the judge (task 1.3).
