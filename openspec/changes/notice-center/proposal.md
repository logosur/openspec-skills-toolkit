# Notice center: one gate between the pieces and the desktop

## Why

Every piece calls `notify-send` on its own. Each call is a new process, and GNOME Shell groups notices by the process
that sends them, so its own limit of three per source and its grouping never act. Critical notices never expire and come
out one after another, hours later, whether or not they still hold. Nothing ever replaces or withdraws a notice.

Measured on one machine in ten weeks: 2,621 notices, 2,107 of them with the title of another one in the previous 24
hours and 965 identical to it. Four families are 77 % of the total.

The developer asked for eight things. The public text paraphrases them; the literal words are in the maintainer's private
notes under the same identifiers, and the acceptance check reads those, not this file.

| Id | Request | Measurable result |
|---|---|---|
| R1 | No queue of notices one after another | At any moment at most one notice asking for a decision and at most one passing notice are on screen |
| R2 | No obsolete notices | A notice whose cause ended, whose time passed or whose check says it no longer holds is not shown, and is withdrawn if it is on screen |
| R3 | Group or aggregate in real time | New matters join the notice on screen within the grouping wait (30 s, 5 s when urgent); repetitions of a matter never bring a new one |
| R4 | Pressing a notice that is not merely informative opens a temporary session with an explanation to decide on | One press opens one session in the app with the explanation written and numbered options, or a filled draft if that cannot be done |
| R5 | Criterion: what does not need the developer does not interrupt | A notice asks for a decision only if it names where the answer goes or what was tried first; the informative ones pass by, leave nothing to close and have a short life |
| R6 | If a notice is no longer useful when the developer is present, it is not shown | While absent nothing is sent to the desktop; on return only what still holds appears, in one notice |
| R7 | Efficient | One process driven by events, no polling; no model tokens unless the developer presses |
| R8 | A layer between the pieces and the desktop, following known practice | Every notice of the toolkit goes through it, a test fails if a piece bypasses it, and the practice followed is cited in `design.md` |

## What changes

- New optional module `notices`: the command `notice` (post, resolve, list, open, choose, sessions, doctor, replay), a `systemd --user`
  service that owns what is on screen, its config piece and its contract.
- A small client in `core` that every piece uses. Without the module, or with the service stopped, a notice still
  arrives, in a single slot.
- The pieces that notify today declare the matter (`key`), whether it needs a decision, and when it is resolved.
- An optional `notify-send` stand-in for scripts outside the toolkit, put in place by the override.
- `./install.sh services` learns to install one long-running service.

## Scope

Included: the pieces of `global/` that notify, the service, the explanation session, the stand-in, the documentation.

Excluded: notices the desktop app sends by itself (they come from one process and GNOME already withdraws them while the
app is in front), phone push, other desktops' extensions, a history window, and any change to who may answer a question
or approve a resume: the notice only leads to the place where that is done.

## Current and expected behaviour

Current: a stopped supervision, a batch of resumes and an account without usage each send independent critical notices
from several timers; the developer finds them queued on return and has to close each one.

Expected: on return there is one notice, for example "3 matters need your decision", with one line each. Pressing it
opens one session where the three are explained and can be answered. If two were solved meanwhile, it shows one; if all
were, there is nothing.

## Risks

| Id | Risk | Answer |
|---|---|---|
| K1 | The service is down and a notice is lost | Exit 0 only once stored; single-slot direct delivery when the service does not hold its lock or does not process |
| K2 | A notice is withdrawn by silence although its cause goes on | A decision never expires by silence: only by `resolve`, its check, or a limit the sender declares |
| K3 | The app refuses or changes the way a prepared session is opened | The draft link, documented by the vendor, and after it the text itself |
| K4 | Text written by others reaches a model as instructions, or a restricted sender gets a command run | The explanation runs without tools, settings or project files, and the text travels as delimited data; a choice runs only a stored command from a configured list |
| K5 | The temporary session is taken for project work, or stays open for ever | Its own folder outside any repository; the service answers for it, it has an end and someone who archives it |
| K6 | A model call without the developer asking | Only after a press, one at a time, with a time limit |
| K7 | Other branches change the same senders at the same time | Senders change last, a few lines each, on top of `main` |

## Facts, hypotheses and unknowns

- FACT (GNOME Shell 46 sources `messageTray.js`, `notificationDaemon.js`): grouping by process, three per source,
  critical without expiry, `replaces_id` honoured, low urgency without banner, `transient` destroyed when hidden, reason
  1 expired and 2 dismissed, and one more `activated` connection on each replacement.
- FACT (measured): an explanation with `claude -p`, no tools and no customisations takes about 4 s and 0.012 $; with the
  whole configuration, 11 s and 0.34 $, and a hook replaced the answer.
- FACT (vendor documentation): `claude --resume <id> --desktop` and `claude://code/new?q=&folder=`.
- HYPOTHESIS, first task: `claude --resume <id> --desktop` opens in the app a session made with `claude -p`.
- HYPOTHESIS: "Clear all" in GNOME gives reason 2, like a single close.
- UNKNOWN: whether a session can archive itself; the session says so to the developer if it cannot.

## Verification status

READY TO APPLY: the review (`GAPS.md`) has no pending gap.
