# session-recycling Specification

## Purpose

TBD - created by archiving change recycle-unseen-hold. Update Purpose after archive.

## Requirements

### Requirement: A supervisor does not clear itself over deliverables nobody showed (B14)
With `recycle.enabled` on, a due recycle of the supervisor SHALL be held with B14 while `unshown` lists a deliverable of its
project, or while that cannot be determined. The reason SHALL name the folders and how to show or waive them.

#### Scenario: Unshown deliverable
- **GIVEN** a supervisor whose project has a video nobody showed
- **WHEN** it runs `recycle --apply --target self`
- **THEN** it exits 7 with `held=B14`, says how to resolve it and writes no marker

#### Scenario: Waived
- **WHEN** the video is waived and nothing else holds
- **THEN** the recycle is runnable

### Requirement: A supervisor does not clear itself over text the developer has not seen (B15)
A due recycle of the supervisor SHALL be held with B15 while its conversation holds text addressed to him, written after his
last input there and after the newest `lastFocusedAt` of its app records, and the oldest such text is younger than
`unread_hold_min` minutes. Text addressed to him is what a turn he opened answered, and the closing text of any other turn.

#### Scenario: Unseen reply
- **GIVEN** a reply written 170 minutes ago and no later focus or message
- **WHEN** `recycle` runs
- **THEN** it prints `held=B15` and when the hold ends

#### Scenario: The wait ends
- **GIVEN** the oldest unseen text is older than `unread_hold_min`, and newer ones exist
- **WHEN** `recycle` runs
- **THEN** B15 does not hold

### Requirement: The hook denies the clear whatever path led to it
The PreToolUse hook SHALL deny `clear_session` on a supervisor while B14 or B15 holds, and while it has text to carry over
and no applied recycle. It SHALL NOT change the clear of a questions, closing, child or unsupervised session.

#### Scenario: Skipping `recycle`
- **GIVEN** a supervisor with an unshown deliverable that never ran `recycle`
- **WHEN** it calls `clear_session` on `self`
- **THEN** the call is denied with `held=B14`

### Requirement: Unseen text survives the clear and is shown first
`--apply` SHALL write the texts since his last input to a private file. The pick-up order SHALL make the new conversation
show him first those without a sign, five at most. Until a final message shows them, the Stop hook SHALL ask for it at most
`stop_blocks_max` times and B15 SHALL hold.

#### Scenario: Carried over
- **GIVEN** a recycle applied after the wait ended with two unseen texts
- **WHEN** the new conversation ends a turn without them
- **THEN** the Stop hook asks for them and names the file

### Requirement: A held recycle is silent
A recycle held by B14 or B15 SHALL NOT produce a `wait` signal, a `beat` line or a Stop block of its own.

#### Scenario: Watching while held
- **WHEN** `wait` polls a supervisor held by B14
- **THEN** it prints no `RECYCLE` line
