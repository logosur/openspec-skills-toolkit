# Proposal — fix-skill-seen-after-compaction

## Why

`supervisor-lock beat --session <id> --skill-seen` refused with `SKILL SEEN REFUSED` although the session had called the
`Skill` tool for the supervision skill a few seconds earlier, with a result and no error. The session had to invoke the
skill a second time for the beat to see it.

The proof (`transcripts.skill_load_after`) reads the session transcript from its end and stops at the first record
stamped more than 300 s before the reload floor. That assumes file order is time order. A compaction breaks it: the app
appends the summary record (`isCompactSummary`, `isVisibleInTranscriptOnly`) right after the `compact_boundary` record,
stamped with the time of what it summarizes, which is 30 minutes to several hours older than the records around it. When
the compaction was triggered by the same turn that loaded the skill, the call sits just before the boundary and the
summary sits between the end of the file and the call: the scan stopped at the summary and never reached the call.

Three other backwards scans use the same cut and fail the same way: `human_turns.last_human_input`,
`human_turns.last_dialog_answer` and `answered.answered_questions`. After a compaction they lose a developer message or a
dialog answer written before it, so the ask gate can treat a developer who is typing as absent.

## What Changes

- **One shared rule for the cut.** `human_turns.Horizon` decides what a backwards scan does with a line stamped before
  its window: the scan stops only after `STALE_RUN_STOP` (64) consecutive stale-stamped records, not at the first one, and
  the compaction summary never counts toward that run. A record stamped inside the window resets the run.
- **Four scans use it:** `transcripts.skill_load_after`, `human_turns.last_human_input`, `human_turns.last_dialog_answer`
  and `answered.answered_questions`. Their windows, budgets and results are unchanged.
- **Tests.** `scripts/toolkit/tests/pieces/test_supervisor_transcript_compaction.py` (synthetic transcripts with a
  compaction: the load, the typed message, the answered dialog, the remembered question; and the cases that must stay
  closed), and four checks in section 9b of `supervisor-lock self-test` that drive the real `beat --skill-seen`.

## Out of scope

- `ctxread` stores the summary's timestamp as the time of the compaction, which is the stale stamp. Session recycling
  counts compactions by that time (`compactions_since`). It is the same app behaviour seen from another reader and is
  recorded in `design.md` D6, not changed here.
- Any change to the skill, the reload floor or the refusal texts.

## Impact

- `global/scripts/lib/supervisor/{human_turns,transcripts,answered}.py`, `global/scripts/lib/supervisor/selftest.py`,
  `scripts/toolkit/tests/pieces/test_supervisor_transcript_compaction.py`, this change.
- No new config key, command, flag, exit code or message. In a transcript without out-of-order records the verdicts are
  the same as before; the scan reads at most 63 more timestamped lines past the point where it used to stop.
