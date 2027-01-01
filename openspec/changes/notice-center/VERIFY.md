# VERIFY — notice-center

State: `proved` by an automatic test that ran green on the machine and in the cloud; `desktop`, seen too with the installed service on
the real desktop (7.2).

| Requirement | Request | Proof | State |
|---|---|---|---|
| One notice per slot on screen | R1, R3 | tests 2.3, 3.3; screenshot 7.2 | proved · desktop |
| Nothing obsolete is shown | R2 | tests 2.4, 3.3; 7.2 | proved · desktop |
| Absence holds notices | R6 | tests 2.4, 3.3; 7.2 | proved · desktop |
| Repetitions are one matter | R1, R3 | test 2.2; replay 7.3 | proved |
| Closing means seen | R1 | tests 3.3; 1.2, 7.2 | proved · desktop |
| A decision says where its answer goes | R5 | tests 2.5, 3.3, 5.3 | proved |
| Only what needs a decision insists | R5 | tests 2.3, 2.4; 7.2 | proved · desktop |
| Pressing opens an explanation to decide on | R4 | tests 4.2, 4.3; 1.1, 7.2 | proved (app: below) · desktop |
| The temporary session has an owner and an end | R4, K5 | test 4.4; 7.2 | proved |
| The explanation handles text as data | R4, K4 | tests 3.1, 4.1, 4.2, 4.4 | proved |
| No notice is lost and none needs the service | K1 | tests 3.2, 3.5, 5.1 | proved |
| Event driven | R7 | test 3.3; processor time measured in 7.2 | proved · desktop |
| Inhibition, silence and order | R5 | test 2.5 | proved |
| Every sender goes through it | R8 | tests 5.2 to 5.6, 5.8 | proved |
| Outside scripts can be covered | R8 | test 5.7; 7.1 | proved · desktop |
| The state can be inspected | R5 | tests 3.1, 3.5, 3.6 | proved |
| Reload of the supervision skill in active projects | added by the developer | 7.5 | pending: the supervisor orders it once, with other changes of the same day |

## Evidence

### 1.1 The app opens what a press prepares (2027-01-01, real app, nobody at the computer)

- `claude --resume <id> --desktop`, from a terminal of its own (`script`), opened in the app a session made with `claude -p`: exit 0
  and "Imported CLI session … as Desktop session local_…". The explanation already written was on screen, with its two options, the model
  Sonnet. The app opens it in its mode "Accept edits": a command that is not allowed beforehand is asked for there.
- `claude://code/new?q=…&folder=…` opened a new session with the text written and not sent, under a note of the app asking for caution
  with a prompt that comes from outside. Its model and mode were the ones of the app.
- The first time, the app asked whether the folder is trusted; the second, it did not. Only the developer answers that.
- So D7 and D8 stay as written. The app did not archive the session by itself: the scheduled task does it (D8).

### 1.2 What GNOME 46 does (2027-01-01, a GNOME Shell of its own: headless, private bus, home and runtime folder)

Real pointer events on the real shell, so nothing appeared on the developer's desktop. `explain` ran against a stand-in for `claude`.

| Case | Result |
|---|---|
| The cross of the banner | reason 2; the matter stays open, is seen and does not come back |
| Each notice destroyed with the reason a dismissal gives (the "Clear all" button itself was not pressed) | reason 2; every matter seen, tray empty |
| Six matters, one of them repeated | one notice, "6 asuntos", four lines and "y 2 más"; the five that joined did it without a banner |
| Two of six resolved | the same notice, four lines, no banner (`low`) |
| A `high` matter | critical banner that stays; when another matter is resolved it is redrawn in place, still critical |
| Nobody there | nothing shown; a matter resolved meanwhile never came out |
| Back | one notice, with what is still open and how many were already seen |
| A press on the banner | the action arrives and `claude` is launched once; its stand-in left no session, and the notice says it could not be opened and offers to retry |
| The service stopped and started with a notice on screen | one notice after the start, rewritten without a banner |
| All resolved | tray empty |
| Information | its banner, and nine seconds later nothing in the tray |
| Ten minutes, one matter repeated every minute, somebody there | 0.02 s of processor after 0.10 s to start; one matter, "x10" |

Not proved here: a press that ends in the explanation open in the app. Its second half is 1.1; the whole is part of 7.2.

### 7.2 The installed service on the real desktop (2027-01-01, GNOME 46 under X11)

| What | Result |
|---|---|
| The same matter told twice | one notice, "x2" |
| Two matters | one notice with both |
| One of them resolved | it leaves the notice, the other stays |
| The service restarted with a notice on screen | one notice, not two |
| `notice open`, the command behind a press | the app opens one session with the explanation written and its options |
| Time of a press | 37 s at first, all but 0.4 of it reading the records of the app (G-75); after the correction, 0.4 s plus the model |
| Processor, 11 quiet minutes | 0.014 s |

Installed for the first time at 12:20 and again, with the corrections of the first hour (G-100 to G-106), at 13:33. After the second:

| What | Result |
|---|---|
| The notice of the sessions of the other accounts, three times | one matter, only in the list; nothing in the tray |
| The same key three times with the center missing | one notice, with the last text |
| The resumes of several projects | one notice, written again with the urgency that shows no banner when two duplicated matters of the earlier key format were taken out by hand; both batches closed by themselves at the first pass of the watchdog, seven minutes after the installation |
| The notice of a script outside the toolkit, three times and a fourth with it on screen | one notice, "x4", one banner; it leaves when it is resolved |
| The 67 tests whose notices once reached the desktop | nothing new in the tray |
| The press of the developer | one: it opened the explanation of the three matters there were |

Not proved on this desktop: that what is on screen leaves when nobody is there and comes back with them (on a desktop of its own, in
1.2). The only notice of a decision left because its matters ended.

News is redrawn at most every five minutes (`group_interval_s`), so one that comes right after another waits that long.

One hour after the installation, read on the real desktop at 14:34: nothing of the center in the tray, where that same morning there
were 383 notices of these programs. There were 15 in all: four of before the installation, and eleven of other programs, among them three of
the desktop app about archived sessions (G-109). In that hour the center received nothing but the trials, so what it saves is counted
from the first installation, 12:20: eight notices sent by these programs, which on screen were one of the resumes and one of the notes,
and none of them was left.

### 7.4 Compared with the order, by someone who did not write it

First reading: not yet. Most decisions offered nothing to choose, the resumes of a project came back as another matter, and what the
machine was still mending took the screen. G-77 to G-84 are the answer.

Second reading: not yet. A stop told by the earlier version was never shown again, one that waited for an answer spent an hour in the
list, and a good check of a backup could take away a true notice. G-85 to G-89 are the answer; the last one was in the units of the
machine, outside this repository. G-85 came from a rehearsal of another session that put a false notice on the real desktop:
`test_no_desktop.RehearsalTests` fails with the code of 53d02a9f.

Third reading, on 05cdcb92: it matches R1 to R8. What it noted, left as it is:

- a pause and a resume of a project inside one ten-minute gap of the watchdog can leave the second stop without its notice;
- matters pressed at different hours come back each at its own hour, 24 hours after the press;
- a restart of the service with a notice on screen shows its banner again;
- an urgent notice of a program outside the toolkit waits until somebody is there.

Fourth reading, a case run for each correction of the first hour: two of four failed (G-105, G-106), and both hold in 1e680241.

### What is left open

G-107 to G-109 of `GAPS.md`, each with the change that takes it. Besides, notices of before the installation stay in the tray until
somebody closes them.

### 7.3 The real log, replayed

2,621 notices in ten weeks are 206 matters and would have come out 1,064 times at most. That is the ceiling: a log does not say when a
matter was over nor when nobody was there, so nothing is taken off for either.

### An assertion of another change that this one touches

`test_refute_switch_reporting.SupervisorsTold.test_18_what_the_watchdog_says_of_an_archived_owner`:

| | Before | Now |
|---|---|---|
| What it counts | the notices of the two looks of the watchdog | those, and the notice of the look before them (`self.told()`), which the test did not count |
| What it demands | exactly 1 | exactly 1 |
| With the code of 5c183d04 | passes | fails: 2 notices for the same stop, one of the switch and one of the watchdog |
| With the code of this change | fails: 0, the first look had told him already | passes |

Its `setUp`, and with it `test_17`, reads the store of the notice center in place of a stand-in for `notify-send`, because
`account-switch` no longer calls that program. Both still demand one notice, and a plain repetition still fails. One thing is less
strict: the store lists what is open, so a notice withdrawn and told again would count once, where the stand-in counted each call.

## Verdict

**IMPLEMENTED, INSTALLED AND CHECKED IN USE**, from 1e680241: 8,001 tests in the cloud without a failure, `behavior_check` green, privacy
scan clean. What is left is 7.5, which belongs to the supervisor.
