## ADDED Requirements

### Requirement: Defaults leave the controls unchanged

With the shipped config (`dialog_presence_min` 0, `prior_approval_min` 0, `free_message_projects` empty), a missing or
corrupt config piece, or a value of the wrong type, the ask gate and the cross-project message gate SHALL decide and
word their output exactly as before this change. The code of the three options SHALL NOT run, and no new key SHALL be
written to the session state.

#### Scenario: A prior dialog does not allow a send by default

- **GIVEN** the default config and a transcript with a dialog naming the recipient's project, answered 2 minutes ago
- **WHEN** a session sends to a session of that other project
- **THEN** the gate denies it
- **AND** the decision log has no `allow-prior-dialog` and the session state has no `consumed` key

#### Scenario: Deny, dialog after the denial, allow is unchanged

- **GIVEN** the default config
- **WHEN** a send is denied, a dialog is then opened and answered, and the send is retried
- **THEN** the retry is allowed with action `allow-after-dialog`
- **AND** the first denial text does not mention any prior approval or answered-dialog window

#### Scenario: Nobody is a free project by default

- **GIVEN** `free_message_projects` empty, or of the wrong type (a string, a number, a map, a list with a non-string)
- **WHEN** a session sends to a session of another project
- **THEN** the gate denies it

#### Scenario: An answered dialog counts only for the fresh window by default

- **GIVEN** the default config and no typed message newer than 20 minutes
- **WHEN** a session asks the developer 1 minute after he answered a dialog, and again 8 minutes after
- **THEN** the first question is allowed (an answered dialog is input, as before) and the second is denied

### Requirement: An answered dialog counts as presence for a few minutes

When `dialog_presence_min` (or `ASK_GATE_DIALOG_PRESENCE_MIN`, which wins) is above 0, an AskUserQuestion of this
session whose tool_result is not an error and is less than that many minutes old SHALL count as the developer being
present in the session, exactly like a typed message newer than the fresh window. This SHALL hold for a free session,
for a session supervised by a live lock, for the supervisor itself, for the branch that lets a session ask after the
cross-project gate sent it to a dialog, and for `developer_present`. A typed message newer than the dialog SHALL NOT
hide the dialog. A dialog that errored (denied by a hook, dismissed), has no answer yet or is older than the window
SHALL NOT count. A scan over the time budget, or an unreadable transcript, SHALL count as away. The decision log SHALL say
`developer answered a dialog N s ago`. The deny texts that describe presence SHALL mention the dialog window only while
the option is on.

#### Scenario: A free session may ask after a dialog it got answered

- **GIVEN** `dialog_presence_min` 15, no typed message in 30 minutes and a dialog answered 8 minutes ago
- **WHEN** the session asks the developer
- **THEN** the question is allowed, logged `allow-dialog-answered`

#### Scenario: A supervised session and the supervisor may ask too

- **GIVEN** the same option and a live supervisor lock for the project
- **WHEN** a supervised session, and the lock owner, ask after a dialog answered 8 minutes ago
- **THEN** both are allowed (`allow-present-supervised`, `allow-present-owner`)
- **AND** with the option off both are denied

#### Scenario: A stale typed message does not hide the dialog

- **GIVEN** the option on, a dialog answered 9 minutes ago and a typed message 5 minutes ago that does not ask to be asked
- **WHEN** the session asks the developer
- **THEN** the question is allowed

#### Scenario: Failed, old or unanswered dialogs do not count

- **GIVEN** the option on (15) and a dialog whose result is an error, a dialog answered 20 minutes ago, or a dialog never answered
- **WHEN** the session asks the developer
- **THEN** the question is denied, and the deny text names the dialog window

#### Scenario: The cross-project dialog branch opens with dialog presence

- **GIVEN** `presence_min` 5, the option on (15), a `deny-dialog` entry of this session in the cross-project log, and a dialog answered 8 minutes ago
- **WHEN** a supervised session asks
- **THEN** it is allowed with `allow-dialog-supervised`; with the option off it is denied

#### Scenario: A scan over budget counts as away

- **GIVEN** the option on and a transcript scan that raises a timeout
- **WHEN** a free session asks
- **THEN** the question is denied

### Requirement: A prior yes opens one send

When `prior_approval_min` is above 0 and the recipient is not of the sender's project, the cross-project gate SHALL,
before denying, allow the send (action `allow-prior-dialog`, setting `approved[to]` so the second firing of the hook
for the same send passes inside `APPROVAL_WINDOW`) when the newest AskUserQuestion of the session that names the
recipient: has a tool_result that is not an error less than that many minutes old (counted from the answer, not from the
question); names the recipient's project (the basename of one of its resolved roots, 3 characters at least, as a whole
token, case and accents ignored, a hyphen or an underscore belonging to the token) or the literal recipient (the only
binding when the recipient's roots are unknown or it is a cloud session), in its question, header or option texts;
has an answer that is not empty and does not start with «no» for every question that names it; and has not been spent.
Spending SHALL record the tool_use id in the session state; ids older than a day SHALL be pruned. The dialog that
opened after a denial SHALL be spent too while the option is on, so it cannot be replayed through this path. A result
whose answers cannot be read is no yes.

#### Scenario: A prior dialog naming the project allows

- **GIVEN** `prior_approval_min` 10 and a dialog answered «Sí, envíalo» 2 minutes ago that names the recipient's project
- **WHEN** the session sends to a session of that project
- **THEN** the send is allowed, logged `allow-prior-dialog`
- **AND** the same hook call fired a second time passes inside the approval window

#### Scenario: It is not accepted again once the window ran out

- **GIVEN** the previous scenario and the approval window of the recipient run out
- **WHEN** the same send is tried with the same transcript
- **THEN** it is denied

#### Scenario: One dialog opens one recipient

- **GIVEN** a prior dialog already spent on one session of the project
- **WHEN** another session of that project, or of another project, is the recipient
- **THEN** the send is denied

#### Scenario: Too old, not naming it, or only inside a longer word

- **GIVEN** the option on (10)
- **WHEN** the dialog was answered 11 minutes ago, or names neither the project nor the recipient, or the project name appears only inside `myproject-b`, `my-project-b`, `project-bis` or `project_b`
- **THEN** the send is denied

#### Scenario: Errors, refusals and the newest dialog

- **GIVEN** the option on
- **WHEN** the result is an error, the answer starts with «No» (any case or accent), the answer is empty, the answers were not parsed, or a newer dialog about the same recipient was answered «No»
- **THEN** the send is denied

#### Scenario: An unknown recipient binds only through its own id

- **GIVEN** a recipient whose project cannot be known
- **WHEN** the only dialog names the project of some other session
- **THEN** the send is denied; a dialog naming the recipient's id allows it

### Requirement: A free project may write to any session

When `free_message_projects` lists a directory whose project is the same project (`same_project`: equal roots, a
worktree of the repository, or a workspace and a folder inside it) as the sender's, the gate SHALL allow a send to any
recipient without a dialog (action `allow-free-project`). An entry SHALL count only as an absolute path after `~`
expansion; a relative entry SHALL be ignored and SHALL NOT be resolved against the working directory of the process. The
check SHALL come after `project_resume`, `skill_reload`, `supervisor_revive` and `account_switch`, so their refusals of
a stale or repeated marker keep working. A value that is not a list of strings SHALL allow nothing. Nothing changes for
what a received message may authorise.

#### Scenario: The sender's project allows every recipient

- **GIVEN** an absolute entry equal to the sender's project root
- **WHEN** the sender, from the root, from a subfolder or from a worktree of that repository, writes to a session of another project or of an unknown one
- **THEN** the send is allowed, logged `allow-free-project`

#### Scenario: A relative entry never allows

- **GIVEN** the entries `.`, `project-a`, `../project-a` and `project-a/`, with the process working directory set so that each would resolve to the sender's project
- **WHEN** the sender writes to a session of another project
- **THEN** the send is denied

#### Scenario: Stale markers are still refused

- **GIVEN** a free project and an account-switch marker with no pending event (or already delivered), or a resume marker nobody listed
- **WHEN** the sender sends it
- **THEN** the gate denies it with the marker's own refusal text and action

#### Scenario: Another project is not free

- **GIVEN** an entry that is another project
- **WHEN** the sender writes to a session of a third project
- **THEN** the send is denied
