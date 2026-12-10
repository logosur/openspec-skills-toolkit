# supervisor-transcript-scans Specification

## Purpose

The supervision reads session transcripts backwards, from their end, to prove a skill load (`beat --skill-seen`), to
find the developer's last message or dialog answer (the ask gate's presence) and to find a prior «yes» for the
cross-project message gate. A compaction writes records stamped out of order, so these scans stop only after a bounded
run of records older than their window, never at the first one, and the compaction summary never counts toward that
run. The run is bounded in records and in bytes, so the cost of a scan stays what was written since its window began
plus a fixed amount.

## Requirements

### Requirement: A compaction does not hide a skill load from the proof of `beat --skill-seen`

`transcripts.skill_load_after` SHALL find the newest load of a skill later than the floor even when the transcript holds,
between that load and the end of the file, records stamped before the floor minus its slack because a compaction wrote
them out of order (the summary record and the attachments re-sent with it). It SHALL keep refusing every other case: a
load older than the floor, a load of another skill, a failed load, a load by a subagent, and a transcript with no load.

#### Scenario: Load, then the compaction it caused

- **GIVEN** a transcript with a `Skill` call for the supervision skill and its successful result 100 s ago, then a
  `compact_boundary` record, a summary stamped 1900 s ago (floor 300 s ago) and ordinary records after it
- **WHEN** `skill_load_after` reads it
- **THEN** it returns the time of the call, and `beat --skill-seen` exits 0 and stores `skill_seen`

#### Scenario: Block of stale attachments after the summary

- **GIVEN** the transcript of the previous scenario with seven attachments stamped 620 s ago right after the summary
- **WHEN** `skill_load_after` reads it
- **THEN** it returns the time of the call

#### Scenario: A compaction does not open the gate

- **GIVEN** a transcript whose only load is older than the floor, or that has no load, followed by a compaction
- **WHEN** `skill_load_after` reads it, or `beat --skill-seen` runs
- **THEN** it returns None, or the beat exits 8 with `SKILL SEEN REFUSED` and `skill_seen` stays unset

### Requirement: A compaction does not hide the developer's last message or answer from the presence scans

`human_turns.last_human_input`, `human_turns.last_dialog_answer` and `answered.answered_questions` SHALL return a
developer message, a dialog answer and an answered question written before a compaction and inside their window, and SHALL
still return nothing when the window holds none.

#### Scenario: Message before a compaction

- **GIVEN** a message typed 120 s ago, a compaction 60 s ago whose summary is stamped 4000 s ago, and a window of 20 minutes
- **WHEN** `last_human_input` reads the transcript
- **THEN** it returns the time of the message

#### Scenario: Dialog answered before a compaction

- **GIVEN** a dialog answered 120 s ago and the same compaction
- **WHEN** `last_dialog_answer`, `last_human_input` and `answered_questions` read the transcript
- **THEN** the first two return the time of the answer and the third returns the question with its answer

#### Scenario: No message in the window

- **GIVEN** a message typed 5000 s ago followed by a compaction and a window of 20 minutes
- **WHEN** `last_human_input` and `last_dialog_answer` read the transcript
- **THEN** both return None

### Requirement: The cost of a backwards scan stays bounded by its window

A backwards scan SHALL stop after `STALE_RUN_STOP` consecutive records stamped before its window, or after
`STALE_RUN_MAX_BYTES` of them, ignoring records without a timestamp and the compaction summary, so its cost remains what
was written since the window began plus a fixed number of lines and bytes. Its time and byte budgets are unchanged.

#### Scenario: Long old history

- **GIVEN** a transcript whose last 3000 records are all older than the window
- **WHEN** `skill_load_after` or `last_human_input` reads it
- **THEN** it returns None after reading fewer than 400 lines

#### Scenario: Huge old records

- **GIVEN** a transcript whose last 20 records are 1 MB each and all older than the window, after a message typed 2
  minutes ago
- **WHEN** `skill_load_after` or `last_human_input` reads it
- **THEN** it returns None after reading at most 10 lines, and it never raises over budget because of old records

#### Scenario: The run restarts and the summary never counts

- **GIVEN** 63 stale records between the target and a recent record, or 40 stale, one recent and 40 stale, or 63 stale
  plus the compaction summary
- **WHEN** a backwards scan reads it
- **THEN** it finds the target; with 64 stale records in a row (the summary not counted) it returns None

### Requirement: A compaction does not hide a prior «yes» from the cross-project message gate

`prior_dialog` of the message gate SHALL find an answered dialog inside its approval window even when a compaction wrote
a record stamped before the window minus the slack between that answer and the end of the file, using the same rule as
`human_turns.Horizon` (its own copy, kept equal by a test). It SHALL keep ignoring an answer older than the window, a
«No», and a run of 64 stale records or 8 MB of them.

#### Scenario: Yes, then the compaction

- **GIVEN** a dialog naming the recipient answered 2 minutes ago, then a compaction whose summary is stamped 200 minutes
  ago, and `prior_approval_min` of 10
- **WHEN** the hook decides a send to that recipient
- **THEN** it allows it with `allow-prior-dialog`

#### Scenario: A yes older than the window stays closed

- **GIVEN** the same transcript with the answer given 11, 69 or 100 minutes ago
- **WHEN** the hook decides the send
- **THEN** it denies it
