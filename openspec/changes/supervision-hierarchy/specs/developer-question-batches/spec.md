## MODIFIED Requirements

### Requirement: A queued question is blocking-due by order or by age
`ask-queue` SHALL treat an item as blocking-due when its status is `open`, it is not radical, it has an admitted reason
(`interruption-control`, I3), and either it carries a non-empty `order`, or its `blocks` field names real work and the item
is at least `ask_due_after_h` hours old. A `blocks` field names real work unless it is empty or its first word, case- and
accent-folded, is `nada`, `nothing`, `none`, `ninguno`, `ninguna` or `ningun`.

#### Scenario: An order makes it due at once
- **WHEN** a session runs `ask-queue add --order "<the developer's words>" …` with an admitted reason and lists
  `ask-queue list --due` a second later
- **THEN** the new item is listed with `due_reason` `order`

#### Scenario: Real work blocked for longer than the threshold
- **WHEN** an open admitted item with `blocks` "el envío de la candidatura" is 25 hours old and `ask_due_after_h` is 24
- **THEN** it is listed by `ask-queue list --due` with `due_reason` `blocks` and its age in hours

#### Scenario: Too young
- **WHEN** the same item is 23 hours old
- **THEN** it is not listed

#### Scenario: Blocks nothing
- **WHEN** an open item 100 hours old has `blocks` "Nada", "nada: solo su archivado", "Ninguno" or an empty text
- **THEN** it is not listed

#### Scenario: Already presented, answered, closed or radical
- **WHEN** an item is `asked`, `answered`, `closed`, or radical
- **THEN** it is not listed, whatever its age or order

#### Scenario: Items queued before this change
- **WHEN** an item has no reason because it was written before this change, whatever its age or order
- **THEN** it is not listed as due, `list --due` counts it apart as «to decide again», and every other subcommand treats it
  as before

### Requirement: Behaviour without a live supervisor is unchanged
`ask-queue-prompt` SHALL inject, without a live supervision lock, the admitted unasked items into the session that queued
them or into the project's questions session; with one it injects nothing. An item without an admitted reason SHALL NOT be
injected: the session that queued it is told once to decide it again.

#### Scenario: Free project
- **WHEN** no supervision lock is alive and the developer writes in the session that queued an admitted item carrying an
  order
- **THEN** the hook injects that item exactly as it injects any other unasked item

#### Scenario: An old item in a free project
- **WHEN** the same happens with an item without a reason
- **THEN** it is not injected as a question, and the session is told its identifier and to decide it
