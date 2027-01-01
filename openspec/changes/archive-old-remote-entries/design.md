# Design — archive-old-remote-entries

- **D1 — Where.** A module of its own, `scripts/lib/supervisor/remote_entries.py`, called by `titles.sync` in the run over every session with Remote Control included. `titles.sync` already
  reads the list and the records of the open sessions, and puts the suffix. Like the renames, it edits no app record.
- **D2 — A pure rule.** `verdicts(rows, open_records, owners, state, now, after_s)` gives for each old entry `archive` with its proof, or `stay` with its reason, and reads nothing. The caller
  reads the files and sends. It gets the rows as they were before the renames of this run, so a suffix put now counts from the next one.
- **D3 — The records.** `app_records` leaves archived records out, so "not there" would read as "archived". For the entries that no open session names, two steps: the files whose bytes carry
  the id of the entry give the session; then every copy of that session, `*/*/<session>.json`, is read. One that is open or cannot be parsed blocks. Reading the bytes of 4 GB took 4 s.
- **D4 — A day disconnected.** The list gives no time of disconnection, and the last event can be much earlier: connected sessions had none for 8.6 hours. So a small file,
  `remote-entries.json` beside the kept list, keeps since when each entry has been seen disconnected, and when it was last seen so; each list read without failure by a run with `--fix` updates it. A
  connected one is out. One that is not in the list keeps its day for a day, because the list is the one of the account signed in and a machine may use several. A session has one
  connection at a time, so the creation of a newer entry that is connected now proves the same for the one before it, unless the older one had events after it.
- **D5 — What is true now.** The kept list may be five minutes old, and entries do connect again. Before the first archive the list is read again (`cloud_active(0)`).
- **D6 — One at a time.** The file is locked from the look to the last request. 200, 204 and 409 mean archived; the row then leaves the kept list (`forget_cloud_session`). The log keeps the shape
  `ARCHIVED <word> <id> …` that `archived_cloud_ids` reads.
- **D7 — What it costs.** An entry that stays is written down with the time and is not looked up again for a day; open sessions are settled with the records already in memory. On the machine measured, ten
  entries always stay, so without this the 4 GB would be read every ten minutes. The field is found with a plain search of the bytes: 4 s for 28,896 files, where a pattern took 37 s. One look
  reads every file whatever it looks for, so when one entry is due all of them are looked up.
- **D8 — Off is 0.** `_positive` would turn 0 into the default; it is read as `skill_quiet_min` is.

## Alternatives left out

- *By the title alone*: two sessions may have the same one.
- *The last event as the time of disconnection*: see D4.
- *When the app archives a session*: there is no event for that in this piece, and the older copies of open sessions would stay.
- *Deleting them*: it cannot be undone.

## Risks

- *The app archives the local session when its entry is archived.* Measured: 33 archived entries belong to open sessions. The first run on the machine archives one, and the rest follow
  when its session is still open ten minutes later (task 3.2).
- *An archived session is opened again and its entry is not there.* The app tries the entry before and, when it is not available, makes a new one (its log shows both). RE1 always leaves
  the newer entry. For RE2 it is tried once on the machine (task 3.3).
