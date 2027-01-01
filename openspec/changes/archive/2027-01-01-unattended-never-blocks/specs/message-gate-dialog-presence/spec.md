## MODIFIED Requirements

### Requirement: Defaults leave the controls unchanged

With the shipped config (`dialog_presence_min` 0, `prior_approval_min` 0, `free_message_projects` empty), a missing or
corrupt config piece, or a value of the wrong type, the ask gate and the cross-project message gate SHALL decide and
word their output as if the three options did not exist: their code SHALL NOT run, and the only new keys in the session state
SHALL be `called`, the name each denial printed, and `consumed`, the dialog that opened a denied send.

#### Scenario: A prior dialog does not allow a send by default

- **GIVEN** the default config and a transcript with a dialog naming the recipient's project, answered 2 minutes ago
- **WHEN** a session sends to a session of that other project
- **THEN** the gate denies it
- **AND** the decision log has no `allow-prior-dialog` and the session state has no `consumed` key

#### Scenario: Deny, dialog after the denial, allow is unchanged

- **GIVEN** the default config
- **WHEN** a send is denied, the option it printed is then chosen in a new dialog, and the send is retried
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

### Requirement: A prior yes opens one send

When `prior_approval_min` is above 0 or `no-limit`, the gate SHALL, before denying, allow the send (`allow-prior-dialog`) when
the newest dialog about it was answered inside that window, counted from the answer, with the exact option of this send, and is
not spent. A dialog is about the send when it offers its option or a question of it names the recipient, a name of two letters
included, unless he chose there the option of another recipient. Any answer that is not the exact option SHALL leave no yes. Every
question of that dialog that names the folder of the recipient or its id SHALL have a yes, and at least one SHALL name it. A dialog
opened between a denial and the yes that ended it SHALL NOT count as a prior yes later. The dialog SHALL be spent, and its id SHALL be kept while its yes could be taken again: a day, the window plus the
slack of an open dialog, or for ever. Any other value SHALL be off.

#### Scenario: A prior dialog naming the project allows

- **GIVEN** `prior_approval_min` 10 and a dialog in which «Sí, enviar a project-b» was chosen 2 minutes ago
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
- **WHEN** the dialog was answered 11 minutes ago, or offers no option of this send, or its option says `my-project-b` or `Project-B`
- **THEN** the send is denied

#### Scenario: Errors, refusals and the newest dialog

- **GIVEN** the option on
- **WHEN** the result is an error, the answer is any other than the option, the answer is empty, the answers were not parsed, or a newer dialog about the same recipient was answered «No»
- **THEN** the send is denied

#### Scenario: A newer answer in other words

- **GIVEN** the option on, and the option of this send chosen in a dialog
- **WHEN** a later question that names the recipient without offering the option is answered «Ni hablar», or anything else
- **THEN** the send is denied

#### Scenario: The question does not name the recipient

- **GIVEN** the option on
- **WHEN** the option was chosen but no question names the folder or the id of the recipient, as with a project name of two letters
  or a removed worktree named only by its project
- **THEN** the send is denied, and it can still be opened by a dialog after the denial

#### Scenario: Without a limit, a yes answered five hours ago allows once

- **GIVEN** `prior_approval_min` `no-limit` and a dialog in which «Sí, enviar a project-b» was chosen 5 hours ago (and, in a second run, 3 days ago)
- **WHEN** the session sends to a session of that project
- **THEN** the send is allowed, logged `allow-prior-dialog`, and the dialog id is recorded as spent

#### Scenario: Approval used once, the second send needs a new yes

- **GIVEN** the previous scenario, its send made, and the approval window of the recipient run out
- **WHEN** the session sends again to a session of that project with the same transcript
- **THEN** the send is denied
- **AND** a newer yes to a new dialog opens the next send, and spends only that dialog

#### Scenario: A spent yes is never forgotten without a limit

- **GIVEN** `prior_approval_min` `no-limit` and a dialog id recorded as spent 40 days ago
- **WHEN** the same dialog is found in the transcript and a send is tried
- **THEN** the send is denied and the id is still recorded afterwards
- **AND** with a number of minutes the spent id is kept for the window plus the slack when that is longer than a day

#### Scenario: Without a limit a refusal, an error or another project still leave nothing

- **GIVEN** `prior_approval_min` `no-limit`
- **WHEN** the newest dialog about the recipient was answered «No», the result is an error, or the dialog names another project
- **THEN** the send is denied

#### Scenario: An invalid value is off

- **GIVEN** `prior_approval_min` `No-Limit`, `forever`, `inf`, `10` (a string), `-5`, `true`, `null`, `[]` or a non-finite number, and the option of this send chosen 5 hours ago
- **WHEN** the session sends to a session of that project
- **THEN** the send is denied, no id is recorded as spent, and the deny text does not mention a prior yes

#### Scenario: An unknown recipient binds only through its own id

- **GIVEN** a recipient whose project cannot be known
- **WHEN** the only dialog names the project of some other session
- **THEN** the send is denied; the option «Sí, enviar a la sesión <id>» allows it

## ADDED Requirements

### Requirement: The retry of a denied send needs one exact option

After a denied send, the retry SHALL pass only when, in a dialog opened after the denial, the developer chose the option
labelled exactly «Sí, enviar a <name>» with the name the denial printed. The denial SHALL print that label. Nothing else is a
yes. The newest answered dialog about the send decides, also when it names the recipient without offering the option. A dialog SHALL open one send to one recipient, whatever the options are.

#### Scenario: Denial, dialog with the printed option, retry

- **WHEN** a send is denied, a dialog offers the option the denial printed, he chooses it, and the send is retried
- **THEN** the retry passes, and the second firing of the hook for that send passes too

#### Scenario: A refusal in other words

- **WHEN** he answers «No», «Nunca», «Prefiero que no», «Rechazar», «Enviar más tarde» or «Solo anotarlo en la cola»
- **THEN** the retry is denied, and after an answer that is not the option the text does not send the session to ask the same again

#### Scenario: A yes to something else

- **WHEN** he answers «Sí» to a question about deleting a branch of that project, about cancelling the send, or about which
  project to write to, or types the words of the option in a question that does not offer it
- **THEN** the retry is denied

#### Scenario: A session title

- **WHEN** the project of a session titled «Tests» cannot be known and he answers «Sí» to «¿Lanzo los tests?»
- **THEN** the retry is denied, and the denial names the session by its id

#### Scenario: Two recipients

- **WHEN** two sessions of one project wait for a yes and he chooses the option of the first
- **THEN** only the first send passes, and the option of the second names it apart
