## ADDED Requirements

### Requirement: Prefixed send names of a connector are denied
`mail-send-gate` SHALL deny by default a connector tool whose name (the part after the last `__`) contains `send_` followed, immediately or after any other characters, by `email`, `mail`, `message`, `template` or `campaign`, case insensitive. The pattern SHALL be part of `send_tools` both in the hook's defaults and in the shipped config file, and a missing or corrupt config SHALL still deny.

#### Scenario: A word between send and the noun
- **WHEN** the hook receives `mcp__x__email_campaign_management_send_test_email` or `mcp__x__templates_send_test_template`
- **THEN** it answers with a `deny` decision that names the tool and logs `deny-connector`

#### Scenario: Other prefixed and variant send names
- **WHEN** the tool is `transactional_send_transac_email`, `campaigns_send_campaign_now`, `x_send_emails`, `resend_email` or `Email_Send_Test_Email`
- **THEN** it is denied

#### Scenario: Corrupt config
- **WHEN** the config file is corrupt and the tool is `mcp__x__templates_send_test_template`
- **THEN** it is denied

### Requirement: The prefixed rule keeps every existing exemption
The new pattern SHALL NOT change the order of decisions: a server matching `ignore_servers` (default `^ccd_`) and a tool matching `read_tools` SHALL pass; the Bash rules, the local test mailer and `exempt_paths` SHALL behave as before, and `exempt_paths` SHALL still not exempt a connector tool.

#### Scenario: The desktop app's tools
- **WHEN** the tool is `mcp__ccd_session_mgmt__send_message` or `mcp__ccd_session__x_send_test_email`
- **THEN** the hook prints nothing

#### Scenario: A read that starts with a read verb
- **WHEN** the tool is `get_send_test_email_status`, `list_send_message_logs` or `search_send_campaign_history`
- **THEN** the hook prints nothing

#### Scenario: Local test mailer and exempt folder
- **WHEN** `exempt_paths` names the working folder and the calls are a Bash send to `localhost` and the connector tool `x_send_test_email`
- **THEN** the Bash call passes and the connector tool is denied

### Requirement: The reach of the prefixed rule is pinned by tests
A test SHALL hold the synthetic names of design D2 in three lists, names that pass because they do not send, accepted false positives that are denied, and known misses that pass, so that a change of the pattern shows what it moves.

#### Scenario: Mail-family and other send names that do not send
- **WHEN** the tool is `x_get_email_campaigns`, `senders_create_sender_email`, `create_email_campaign`, `set_sender_email`, `send_file`, `send_keys`, `send_command` or `append_message`
- **THEN** the hook prints nothing

#### Scenario: Accepted false positives
- **WHEN** the tool is `templates_get_send_template_history`, `set_send_time_for_campaign` or `slack_send_message`
- **THEN** it is denied

#### Scenario: Known misses
- **WHEN** the tool is `campaigns_send_now`, `email_send`, `sendEmail`, `send_sms` or `send-email`
- **THEN** the hook prints nothing, and the hook's «Known limits» text says that such names are not seen
