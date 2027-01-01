# VERIFY — fallback-handoff-delivery (on the real machine, episode 3 of 2026-12-13)

Tasks 5.1 and 5.2 are the `[prod-verify]` ones. Read-only: `fallback-mode status|doctor|run list|run result`, the
records of the run, `held-3.jsonl`, and the session transcripts of the supervisors (read, never written). Times are
UTC; session ids are shortened.

| Task | Verdict |
|------|---------|
| 5.1 each supervisor got its hand-off turn from the watcher's `FALLBACK` notice, and `held-<episode>.jsonl` holds no watcher notice | **not proven** (the second half is false) |
| 5.2 a run with the machine's credential file signs in and ends with its `RESULT:` line; `status` says `provider ok` | proven |

## 5.1 (not checked)

- `held-3.jsonl` has 28 rows. One of them is a watcher notice: session `b22556c2` (this project's supervisor) at
  04:39:19Z holds a task notification whose output file reads `FALLBACK 3 five_hour=100% seven_day=14% paid=on
  extra=81.37%`. The supervisor's own transcript confirms it ("the notice you see held was from my own watcher ... it
  only repeated that the reserve mode is still active"). The task says the file must hold none, so the task fails as
  written. The other rows are scheduled `reanimar-supervisoras` runs and task notifications whose output was not a
  `FALLBACK` line or was not read here (the held record keeps only the first 240 characters).
- Hand-off turn from the notice, not shown. This project's supervisor shows `FALLBACK 3 ...` in its transcript at
  03:36:07Z (a read of a watcher output file), about 64 minutes after the episode began (02:31Z); another project's
  supervisor (`6013ab39`) shows one at 02:43:40Z, and its notices at 02:43:51, 02:57:34, 02:59:24 and 03:56:30 are in
  the held file. In neither case does the transcript show that the notice itself opened a turn. The same transcript of
  this project's supervisor records at about 03:42Z that a supervisor's watcher notice had been held by the gate
  (`dropped_by_hook`) and that another supervisor stayed asleep (`SKILL_CHANGED` held with no watcher left), which is the
  opposite of delivery. The supervisor of a third project: no transcript of that project changed since 02:30Z contains a
  `FALLBACK` line, so nothing can be said for it.
- So neither part holds on this episode. The fixes this change made (an output-file signal) are tested, but the real
  episode does not show them working for every supervisor. A new episode, with each supervisor's transcript checked
  right after its watcher notice, is needed.

## 5.2 (checked)

- Run `003136` of this project (episode 3, provider `zai`): `model_exit` 0, `result_line` `RESULT: done`,
  `outcome` done, `check_exit` 0, commit imported to the quarantine reference. The model answered, so the credential
  file signed in. The same holds for `004306`.
- `fallback-mode doctor` today: for each of the three providers `the credential resolves from variable <NAME>` and `the
  CLI receives the credential as ANTHROPIC_AUTH_TOKEN`; `status`: `provider ok` with `credential_rejected: null`.
- Independent direct check with the launcher: `claude-fallback --provider zai -p "Reply with the single word OK"` and
  the same for `byteplus` returned `OK` with exit 0.
- Not covered by this line: a run that ended with a refusal of the credential (`blocked credential`) did not occur in
  episode 3 for this project; the two `blocked` runs of the episode (`f0d257`, `9194d2`) are `blocked`, not
  `blocked credential`.
