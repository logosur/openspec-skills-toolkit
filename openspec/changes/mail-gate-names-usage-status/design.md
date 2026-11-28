# Design — mail-gate-names-usage-status

Requirement references: **MG** = `specs/mail-send-gate/spec.md`, **ST** = `specs/usage-watch/spec.md`.

## Current behaviour (FACT, read from the code)

- `decide_connector` in `global/hooks/mail-send-gate` splits `mcp__<server>__<tool>` at the last `__`, then applies in
  order `ignore_servers`, `read_tools`, `drafts` + `draft_tools`, `send_tools`, each with `re.search`, case
  insensitive. Every shipped `send_tools` pattern is anchored with `^…$`.
- A config key from the override replaces the default list whole (`resolve` in `scripts/toolkit/config.py` is a
  shallow merge).
- `cmd_status` calls `report.status_data(cfg, now)`, which builds `Data(cfg, now)`: it reads every
  `<state_dir>/calls/*.jsonl` and `turns/*.jsonl`, reads `sessions.json`, runs `attribution.sessions_info` (globs and
  reads every app session record; `project_of` runs `git rev-parse` once per distinct existing working directory),
  prices and sorts every call. `status` then uses only the calls' time, kind, model and tokens.
- `status` also reads `cursors.json` (skipped lines), `findings.json` (counts) and, for its warning, the usage role
  record and the supervision lock files. It does not run `collect`: its figures are already those of the last
  `collect`.
- **No usage aggregate is stored today.** The state directory holds records (`calls/`, `turns/`), `cursors.json`,
  `sessions.json`, `findings.json`, `announced.json` and `tickets.json`; design D2 of `usage-watch` rebuilds aggregates
  on every read. `usage.html` is rendered output, not a data source. The only figures already computed are the
  findings (and the skipped counts per file in `cursors.json`).

## Decisions

### D1. One more `send_tools` pattern, taken literally

Add `send_.*(email|mail|message|template|campaign)` to `send_tools`, in `DEFAULTS` and in the shipped JSON (a test
already holds them equal). "Followed by" means anywhere later in the tool name, so words may sit between
(`send_test_email`, `send_test_template`). The pattern is not anchored at a word boundary on either side: `resend_…`,
`autosend_…`, plurals and `…mailing` are denied too. The order of `decide_connector` does not change, so `ignore_servers` and
`read_tools` still win, and the server segment still takes no part in the match.

Rejected: anchoring `send_` at the start of a word (lets `autosend_email`-like names through); a read-verb exception
in the middle of a name (a deny gate should not guess that a prefixed name only reads).

### D2. Measured false positives and misses (synthetic names)

Run against the pattern with the shipped read patterns; the spec's tests pin each group.

| Group | Names | Result |
|---|---|---|
| Sends the old list missed or caught | `…_send_test_email`, `…_send_test_template`, `transactional_send_transac_email`, `send_campaign_now`, `send_emails`, `send_mail_merge`, `resend_email`, `send_templated_email` | denied |
| Mail-family names that do not send | `…_get_email_campaigns`, `…_get_smtp_templates`, `senders_get_senders`, `senders_create_sender_email`, `create_email_campaign`, `update_campaign_sender`, `set_sender_email` | pass |
| Other `send_` names | `send_file`, `send_keys`, `send_command`, `send_feedback`, `append_message` | pass |
| Reads that start with a read verb | `get_send_test_email_status`, `list_send_message_logs`, `search_send_campaign_history` | pass |
| Accepted false positive: a read behind a family prefix | `templates_get_send_template_history`, `email_list_send_message_logs` | denied |
| Accepted false positive: changes or cancels a send | `set_send_time_for_campaign`, `campaigns_update_send_time_campaign`, `cancel_send_email` | denied |
| Accepted false positive: not mail, but a message to a person | `slack_send_message`, `sms_send_message`, `whatsapp_send_template`, `send_message_reaction` | denied |
| Mail word only before `send_` | `mailbox_send_status` | pass |
| Known miss (out of scope) | `campaigns_send_now`, `email_send`, `sendEmail`, `send_sms`, `…_send_report`, `send-email` | pass |

Remedy for a false positive, in the override: add the connector's server to `ignore_servers`, or add a narrow pattern
to `read_tools`. Either list replaces the default, so it must repeat the default entries.

### D3. An aggregate written by `collect`

New module `usage_watch/aggregate.py`; file `<state_dir>/aggregate.json`, written atomically (`state.write_json`):

- `version` (1), `collected_at` (the clock of the `collect`), `skipped_lines`;
- `sources`: name and size of every `calls/*.jsonl` file it was built from;
- `buckets`: one row per (hour, model, kind): hour index, model, kind, number of calls and the five token sums. The
  hour index of a call is `ceil(ts / 3600) - 1`, so a bucket covers `(h*3600, (h+1)*3600]` and the week sum equals
  today's `week_start < ts` rule (a week starts on a whole UTC hour).

Tokens are stored, not units: weights are applied when the aggregate is read, so a change of `prices`, of the budget or
of the week start shows at once, and unpriced models are still found. The size grows with hours × models × kinds, not
with calls.

`collect`, inside its existing lock and after appending and pruning, compares `sources` with the files on disk. Equal
and readable: it only refreshes `collected_at` and `skipped_lines`. Otherwise (new records, pruned files, no aggregate,
corrupt, other version, or a previous run that died between appending and writing) it rebuilds from all call records,
deduplicated by the same function `Data` uses (factored out of `Data.__init__`; no attribution, no `git`). The rebuild
adds one read of the call records to a `collect` that found something new; `tick` already reads them for `detect` and
`page`.

Rejected: updating buckets incrementally (deduplication by message id, last record wins, would need a stored id
index); `status` caching its own result (it is the command that must stay fast and write nothing).

### D4. What `status` reads, and missing or old figures

`status` reads `aggregate.json`, `findings.json`, the usage role record and lock files, and only the names and sizes of
`calls/*.jsonl`. It never opens a record file, `sessions.json`, `cursors.json`, an app record or a transcript, never
runs a subprocess and never recomputes from records. `week_elapsed_share`, pace and warning stay computed on read.
Buckets that start at or after the clock are ignored; with a simulated clock earlier than the data the precision is
therefore one hour. A damaged aggregate is read without being moved aside (`read_json_quiet`); `collect` overwrites
it. The age limit is `2 * max(1, timer_interval_min)` minutes, the interval the timer itself uses; `collected_at` is
stored as epoch seconds and printed in ISO form.

`status --json` gains `aggregate` and `collected_at`:

| `aggregate` | When | Output |
|---|---|---|
| `ok` | a valid aggregate that matches the record files and is recent; or no aggregate and no record file at all (zeros, `collected_at` null) | as today |
| `stale` | a valid aggregate whose `sources` differ from the files, or older than twice `timer_interval_min` | its figures, and the line ends with `stale: figures as of <time> (run usage-watch collect)` |
| `missing` | no readable aggregate of this version while record files exist (right after an upgrade, or a damaged file) | usage figures are `null`, pace `unknown`, the line says `usage not aggregated yet (run usage-watch collect)`; findings and warning as usual; exit 0 |

Printing zeros or silently recomputing when the aggregate is missing were both rejected: the first is false, the second
brings the slowness back where it is least expected. The next `collect` or timer `tick` repairs it.

Figures that can be `null`: `week_units`, `week_budget_share`, `projected_ratio`, `calls`, `tokens`, `total_units`,
`unpriced_models`, `skipped_lines`. No code under `global/` parses `status` output (the page calls `status_data` itself).

### D5. `page` shares the arithmetic, not the file

`render_page` keeps building `Data` (its rankings need attribution) and passes it to `status_data`, which builds the
same buckets in memory and uses the same figure function. So the page is never stale or missing, and there is one place
where figures are summed.

### D6. A time test that does not depend on the load of the machine

Two checks, both on synthetic records in a temporary home:

- **Structural (the primary one):** with `subprocess.run`, `attribution.sessions_info` and the record reader replaced
  by functions that raise, and every `open` recorded, `status_data` still returns the right figures and opens no record,
  transcript, app record, `sessions.json` or `cursors.json`.
- **Relative time:** with tens of thousands of synthetic call records spread over a few days, the best of five
  `time.process_time()` runs of `status_data` is at most one fifth of the best of three runs of `Data(cfg, now)` in the
  same process. CPU time of one process barely moves with other processes' load, and there is no limit in seconds.
  The expected ratio is far below the limit (a few hundred rows against tens of thousands of lines).

## Risks / Trade-offs

- An override that already sets `send_tools` does not receive the new pattern. Mitigation: the apply report says to
  compare the installed piece after installing; installation is outside this change.
- A prefixed read tool can now be denied (D2). The deny is visible and the remedy is one override entry.
- `status` shows nothing about usage between an upgrade and the first `collect`; it says what to run.
- A `collect` running at the same moment can make `status` print `stale` once.
