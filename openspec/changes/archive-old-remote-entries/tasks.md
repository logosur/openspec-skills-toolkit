# Tasks — archive-old-remote-entries

Each task ends with its test, seen red first. Tests in `scripts/toolkit/tests/pieces/test_remote_entries.py`.

## 1. The rule
- [ ] 1.1 `cloud.slim_cloud_session` keeps `connection` (`connection_status`)
- [ ] 1.2 `verdicts`, the pure rule: every scenario of RE1 to RE4 in a table, and a row without a last event or without a creation
- [ ] 1.3 `owners`: the account folders, a file cut in half, an open copy that does not name the entry, an id in its two spellings (`session_`, `cse_`)
- [ ] 1.4 The days: the file of what has been seen disconnected, a failed list, one connected again, one gone

## 2. What it does
- [ ] 2.1 The second reading, the archive, the log line, the kept list; 409, 403, 404, 500 and a network failure; two runs at once
- [ ] 2.2 Called only by the run over every session with Remote Control included; no second look in a day by the watchdog
- [ ] 2.3 `remote_archive_after_h` in the settings and the shipped piece, with 0 and a wrong value
- [ ] 2.4 Text: the docstrings, `reference/arranque.md` and the README; a behaviour contract

## 3. Prove
- [ ] 3.1 The tests the change reaches, green on a published commit, and a review by somebody who did not write it
- [ ] 3.2 On the machine: the count before, `titles` without `--fix` against it, one archived and its session still open ten minutes later, the older copies, and the count; the ones of
  archived sessions a day later
- [ ] 3.3 On the machine, with a session of this project that is archived: open it again, switch Remote Control on, and write down what the app does
