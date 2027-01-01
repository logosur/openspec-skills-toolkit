# Tasks — notice-center

One goal and one check per task. `T=scripts.toolkit.tests.pieces`. Every test uses a temporary `HOME`, configuration and
state, a fake desktop and a fake clock; none reaches the real desktop, app or model. Sections in order; the senders
(section 5) come after bringing `main` into the branch again (K7).

## 1. What everything depends on

- [x] 1.1 [machine] A session made with `claude -p` without customisations opens in the app with `claude --resume <id> --desktop`, and a draft with `claude://code/new`. Once, with the developer inactive. Record both in `VERIFY.md`; if the first fails, D7 keeps only the draft, and D8 loses the recorded session. Its permission mode and whether it can archive itself, also recorded. (R4, K3)
- [x] 1.2 [machine] Reasons given by GNOME on a single close and on "Clear all", and the three operations of D4 (close and send low, redraw a critical one, close and send critical). Record in `VERIFY.md`. (D4, D6, D7)

## 2. Matters and policy

- [x] 2.1 `lib/notices/store.py`: fields, limits, lock, atomic write, 0700 and 0600, damaged file set aside, cap of 200. Check: `python3 -m unittest $T.test_notice_store`.
- [x] 2.2 `store.py`: merge of repetitions (D3), resolve by key and pattern, recent ended ones. Check: `$T.test_notice_store.Merge`.
- [x] 2.3 `lib/notices/policy.py`: content of both slots, order, lines, operation (D4). Check: `$T.test_notice_policy.Content`.
- [x] 2.4 `policy.py`: presence, waits, intervals, life, next deadline (D5). Check: `$T.test_notice_policy.Timing`.
- [x] 2.5 `policy.py`: inhibition, silence, reason of each matter (D5); what may be a decision (D2). Check: `$T.test_notice_policy.Held`.

## 3. Command and service

- [x] 3.1 `scripts/notice`: `post`, `resolve`, `list`, exit codes (D1, D2); `lib/notices/commands.py`: list of allowed commands. Check: `$T.test_notice_cli`.
- [x] 3.2 `lib/notices/direct.py`: single slot, real program by absolute path, no service or stuck service (D10). Check: `$T.test_notice_cli.Direct`.
- [x] 3.3 `lib/notices/center.py`: loop against ports; the three operations, seen, checks, restart and change of owner (D4, D5, D6, D9). Check: `$T.test_notice_center`.
- [x] 3.4 `lib/notices/desktop.py`: Gio adapter for notices, presence, name owner, directory and deadlines. Check: `$T.test_notice_desktop` on a private bus with a fake server; `scripts/cloud/setup.sh` installs what it needs and a skip fails there.
- [x] 3.5 `notice serve`: lock, `sd_notify`, watchdog, exit 78 without Gio; `notice doctor`. Check: `$T.test_notice_cli.Serve`, `$T.test_notice_cli.Inspect` and `$T.test_notice_desktop`.
- [x] 3.6 `notice replay`. Check: `$T.test_notice_cli.Inspect.test_replay` with a synthetic log.

## 4. Pressing

- [x] 4.1 `lib/notices/explain.py`: text for the model, delimited data, draft within its limit (D8). Check: `$T.test_notice_explain.Text`.
- [x] 4.2 `explain.py`: preparation, opening in its own scope, limits, clean environment, reuse of a prepared session. Check: `$T.test_notice_explain.Session` with fake `claude` and `xdg-open`.
- [x] 4.3 `center.py`: one press, immediate answer, already solved, own action, nothing opened (D7); `notice open`. Check: `$T.test_notice_center.Press`.
- [x] 4.4 `notice choose` and `notice sessions`; owner and end of the session (D8); account change and revival leave it alone. Check: `$T.test_notice_cli.Choose $T.test_notice_cli.Sessions`.

## 5. Senders

- [x] 5.1 `lib/notice_client.py` in `core`. Check: `$T.test_notice_client` (with and without module, never raises, time limit).
- [x] 5.2 `routines`: `notify` with the options it may take and its real exit code, failures with their count and every way they end, `failing`, pause, sign-in with action. Check: `$T.test_routines`.
- [x] 5.3 Watchdog and hook: their matters, `--still`, and the stop that becomes a decision. Check: the supervision tests of the watchdog and `$T.test_notice_senders.Supervision`.
- [x] 5.4 Resumes and message gate: options with their commands, resolution at closing. Check: `$T.test_notice_senders.Resumes`.
- [x] 5.5 `account-switch`, `app-relaunch`, `claude-sessions-sync`. Check: their test modules and `$T.test_notice_senders.Accounts`.
- [x] 5.6 `fallback_mode`: `notify.py` and the three places that log the opposite events. Check: `$T.test_fallback_mode` and `$T.test_notice_senders.Fallback`.
- [x] 5.7 `notify-send-gate`. Check: `$T.test_notice_client.StandIn`.
- [x] 5.8 Repository test: nobody else starts `notify-send`. Check: `$T.test_notice_senders.SingleDoor`, and that it fails with a planted call.

## 6. Package

- [x] 6.1 `modules/notices.yaml`, `config/notices.json`, `contracts/notice.yaml`, `core.yaml`. Check: `python3 scripts/validate-toolkit.py`.
- [x] 6.2 Unit `claude-notices.service.in` and a service without timer in `scripts/toolkit/services.py`: enable, restart on change, disable, retire. Check: `scripts.toolkit.tests.test_services`.
- [x] 6.3 `README.md`, `docs/maintaining-toolkit.md`, `rules/rutinas-globales.md`, `scheduled-tasks/reanimar-supervisoras` (archive the finished ones), `reference/piezas-opcionales.md`, example of the override. Check: validator and privacy scan.
- [x] 6.4 Whole suite on the published branch, in the cloud; `behavior_check` and `privacy-check.py --require-private` on the machine.

## 7. In use

- [x] 7.1 [machine] Merge, install, service enabled, stand-in linked, `notice doctor` exits 0.
- [x] 7.2 [machine] On the real desktop: several matters in one notice, one resolved, one closed, absence and return, a press that opens the explanation, a restart of the service with a notice on screen. Processor time in ten quiet minutes under 1 second. Screenshots for the developer.
- [x] 7.3 [machine] `notice replay` on the real log: totals in `VERIFY.md`.
- [x] 7.4 [machine] Someone other than the author compares R1 to R8 with the literal words in the private notes and with what the machine does.
- [x] 7.5 [machine] Ordered by the developer: after 7.4, the supervisors of all active projects reload the supervision skill. Check: each active one has recorded the current version; no paused project was resumed. Done 2027-01-01 19:50: the nine locks of active projects record the same current version of the skill, and the paused projects are still paused, none resumed.
