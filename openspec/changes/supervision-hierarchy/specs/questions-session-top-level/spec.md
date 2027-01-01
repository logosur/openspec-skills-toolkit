## MODIFIED Requirements

### Requirement: The ask gate never blocks the questions session twice
After that one deny, no later attempt of the same session SHALL be denied **for where it hangs**, and the log SHALL say
`mailbox-attached` or `mailbox`. Any failure to read its record or to write the gate's marker SHALL NOT deny it either. The
test of the reason (`interruption-control`, I2 and I11) SHALL apply to this session as to any other, and repeating a call
does not pass it.

#### Scenario: Retry while still attached
- **WHEN** the same session calls `AskUserQuestion` again with an admitted item and its record still hangs from `local_sup`
- **THEN** the hook allows it and the decision log has an `allow-mailbox-attached` line

#### Scenario: Detached
- **WHEN** the questions session record has `lineageDetached: true` and its item is admitted
- **THEN** the question is allowed with `allow-mailbox`, with or without an earlier deny

#### Scenario: Fail open
- **WHEN** the questions session has no app record, its record is not valid JSON, reading it fails, or the gate cannot
  write its marker
- **THEN** it is not denied for where it hangs, and only the test of the reason decides

#### Scenario: Once per session
- **WHEN** the questions session was denied once (its marker under the gate's `detach-asked/` directory exists, even
  empty or not valid JSON) and asks again, a different admitted question, while still hanging
- **THEN** it is allowed with `allow-mailbox-attached`; a different questions session (another local id) is denied
  once on its own first attempt

#### Scenario: Marker lifetime
- **WHEN** a marker is older than 30 days when the gate writes a new one
- **THEN** the old marker is pruned, so at most one deny per session per 30 days remains possible

#### Scenario: A question without a reason
- **WHEN** the questions session, attached or not, asks with an item that has no admitted reason, twice
- **THEN** both are denied, by I2

#### Scenario: Other sessions unchanged
- **WHEN** a supervised session, a free session or a lock owner asks
- **THEN** where it hangs decides nothing, as before
