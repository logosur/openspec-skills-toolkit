# GAPS — archive-old-remote-entries

Two independent reviews of 2027-01-01, by somebody who did not write it: the spec (G1 to G11, two blocking) and the code (G12 to G17, one blocking). All settled.

Gaps pending (mejora + apply): 0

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
| G12 | blocking | After the clock goes back, `cloud_active(0)` gave the kept list, so an entry that was connected again could be archived | `cloud.fresh`; RE5, its scenario |
| G13 | important | The creation of the newer entry was a proof even when the older one had events after it | RE3, `verdicts` |
| G14 | important | An entry of an archived session that the service refuses made the files be read at every run | RE7, one mark of rest for the three cases |
| G15 | important | A folder that cannot be written made `titles` fail | RE7, `listed` and `sweep` |
| G16 | important | A list of another account erased what was seen, so with several accounts nothing was ever a day old | RE3, D4 |
| G17 | minor | One that somebody brings back was archived again; an old date counted after a week without looking | RE5 and RE3, their scenarios |
| G18 | blocking | Third review, by somebody who ran cases on the joined version: a permanent access that an app record names was renamed and archived | RE8 |
| G19 | minor | The same review: the folder of an account that cannot be listed was passed over, and the open copy may be there | RE2, its scenario |

Left for another change, one line each:

- The list is read again once for the whole run: an entry that connects while the ones before it are being sent is archived.
- A session archived on this machine and open on another one: only the records of this machine are read.
