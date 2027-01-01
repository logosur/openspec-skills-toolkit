# GAPS — archive-old-remote-entries

Independent review of 2027-01-01, by somebody who did not write the spec: 11 findings, two of them blocking. All settled; 0 pending.

| ID | Severity | Finding | Settled in |
|----|----------|---------|------------|
| G1 | blocking | Only the files that name the entry were read, so an open copy that does not name it, or one cut in half, was not seen | RE2, D3: the session first, then all its copies |
| G2 | blocking | The last event can be hours before the disconnection, so a day was not proven | RE3, D4: since when it has been seen disconnected, or the creation of the newer entry |
| G3 | important | It acted on a list up to five minutes old, and a suffix put in the same run counted | RE5, D2, D5 |
| G4 | important | The archived one stayed in the kept list, and two runs sent it twice; 409 was a refusal | RE5, D6 |
| G5 | important | "Three refusals" had no store and no end, and a network failure stopped or counted | RE6 |
| G6 | important | "Reads no app record" cannot pass: the renames read them | RE7: it does not look up the archived ones |
| G7 | important | The six hours had no file and no rule, and the 4 GB were read for ever | RE7, D7: each entry with its own day |
| G8 | important | An archived session that is opened again | Risks, task 3.3 |
| G9 | minor | After installing, the dry run could say nothing | RE3, last scenario |
| G10 | minor | `_positive` turns 0 into 24; a missing date reads as very old; the field had no name | D8, RE3, task 1.2 |
| G11 | minor | An entry of two sessions; `titles --json --fix` | RE2, RE4, RE7 |
