# Design — supervision-hierarchy

Code paths are relative to `global/scripts/lib/supervisor/`; text paths to `global/skills/supervisa-sesiones/`.

## Facts

| # | Statement | Kind | Evidence |
|---|---|---|---|
| F1 | The main census, closing and watcher leave out other scopes, and supervisors that released their lock | FACT | `subprojects.sibling_session_ids`, `census.collect_sessions`, `closing.other_supervision`, `watch.wait_events` |
| F2 | Once a scope has no lock, nobody may close the session titled as its supervisor, and its work sessions read as free | FACT | `closing.is_other_supervision_row`, `lock.lock_containing` |
| F3 | Guard is open to any lock owner, and the end of its turn demands a watcher | FACT | `lock.cmd_beat`, `hook._hook_decide` |
| F4 | A lock has no parent, mission or end; a release hands over nothing | FACT | `lock.new_owner`, `lock.cmd_release` |
| F5 | Only the owner of a lock may run `integrate`; the texts make it integrate and deploy | FACT | `integration.cmd_integrate`, `reference/f6-f9.md` |
| F6 | The role control leaves out supervisors, helpers and the subagents of a supervisor | FACT | `work_role.Session._look`, SR13, SR24 |
| F7 | A session that never writes the product never gets a role | FACT | SR2, `work_gate._before_tool` |
| F9 | `start_session` starts nothing outside a turn the developer opened | FACT | the tool's own text; `SKILL.md`, «Abrir sesiones y permisos» |
| F10 | The source of the skill measures 248 784 characters, and an overlay can replace its files one by one | FACT | `wc -m`; `scripts/toolkit/overlay.py` |
| F11 | In a turn the developer did not open, in bypass permissions, an idle helper session was archived, brought back and archived again at once, with no card. Not tried: the supervisor of another scope, and a session in another permission mode | FACT, probe 0.3 | tried live by the supervisor |
| F13 | The question control decides by presence alone, and lets every dialog of the questions session through | FACT | `ask_gate.ask_gate_decide`, `ask_gate.present_verdict` |
| F14 | An answered dialog can count as presence with no limit of time | FACT | `ask_gate.dialog_answer_age`, key `dialog_presence_min` |
| F15 | The final batch must ask to confirm decisions already taken | FACT | `reference/f5-decisiones.md`, «La tanda final» |
| F16 | In a week of ten supervised projects, 61 % of the turns did nothing that can be seen; some were legitimate waiting. One supervisor gave the same warning 86 times | FACT for the counts, INFERENCE for the waste | audit of their transcripts |
| F17 | What stayed open were replaced supervisors, supervisors of scopes, replaced helpers and stopped sessions. Work sessions that said they had finished were archived well | FACT | same audit |
| F18 | Outside guard the watcher wakes for the end of any turn: the list of events filters only with `--guard` | FACT | `watch.wait_events`, `GUARD_EVENTS` |
| F19 | The text that refuses a relay is the same for five conditions. Eight successors found in the transcripts failed the same one: the session that opened them was not the one the ticket expects; the time, the fork and the identity were right | FACT, probe done | `handoff.recipient`; their transcripts |
| F20 | In two weeks: 380 interruptions, 127 of them (33 %) without one question that needed him; 139 of the 233 needless questions in dialogs confirmed something already decided | FACT for the counts. The reasons are a judgement: a blind second reading agreed in 16 of 20 and was stricter | audit of transcripts and logs |
| F21 | Denying every question that has a recommended option would stop 193 of 233 needless ones and 138 of 367 needed ones; in facts only he knows, his answer was not the recommended one in 45 % | FACT, same judgement | same audit |
| F22 | Presence was not a main cause: 17 dialogs, 4 needless questions | FACT, same judgement | same audit |
| F23 | The content filter of questions lets the identical second call through: 31 of 89 denials | FACT | `global/scripts/handoff-guard` |
| F27 | No test puts an agent in front of the text | FACT | search in `scripts/toolkit/tests` |
| F28 | In a week of nine roots (19 370 calls, 12 735 of them shell): 450 git writes, commits included, 303 suites, 223 deployments, 6 writes to the product and 83 merges of pull requests or launches of workflows; grouped, 212 pieces of work, 30 a day. Besides, 671 inline programs, 505 of them without a sign of writing: refusing them all is 72 false denials a day | FACT for the calls, approximate for the classes | independent replay |
| F29 | A subagent of 1 to 8 calls costs 38 000 new tokens (median; P90 63 000), so those pieces cost 1.1 to 1.9 million a day more | INFERENCE: less if pieces are grouped | same replay |
| F30 | The event of a hook carries the identifier of the subagent, and its shell only has that of the parent. So a command cannot tell them apart | FACT, tried both ways | same replay |
| F31 | The metadata of every subagent has the identifier of the call that launched it: 948 of 948 in a week. Nested ones also have their parent and depth | FACT | their metadata files |
| F32 | `supervised-skills-gate` already receives every tool that writes, launches or sends | FACT | `global/settings/hooks.supervision.json` |
| F33 | With the real wrapper, a question control that crashes or hangs lets the dialog through; six more lines in the wrapper deny both and say nothing when it is healthy | FACT, prototype | `global/hooks/supervisor-stop-gate` |
| F34 | 77 of 124 dialogs carry the identifier of their item in `metadata.source`. The closing card has only `recap`, `ask`, `actions` and `blocked` | FACT | transcripts; the tool's own text |
| F35 | `shell_writes.changes` drops in silence what it cannot parse | FACT | its code |
| F36 | The app refuses to archive a session with live background work, an armed watcher included, and asks that the user agreed | FACT for the tool's text; no card was seen in F11. The refusal with live work was not tried | the tool's own text |
| F37 | The search of his last message ran out of time 133 times and counted him as away | FACT | log of the question control |
| F38 | A replaced questions session stayed open and five items were `asked` in it. Nothing in the queue looks at whether that session can still answer: an `asked` item only counts as unasked after 12 hours | FACT, seen live | `ask-queue`, `is_unasked` |

## Roles

| Role | Answers to | Mission | Ends when | Archived by |
|---|---|---|---|---|
| Root supervisor | The developer | Everything specified in the project is met | The developer ends the supervision | The developer |
| Mission supervisor (`feature`) | Root | One change, from its specification to its verification where it is deployed | Its finish is proved on disk | Root |
| Support session | Whoever opened the mission | One bounded piece with a named result | The result exists | Root |
| Subagent that carries a mission | Root | The same as the session it stands for | The same | Nobody: it ends by itself |
| Questions session | Root | The questions of the queue | Requirement H19 | Root |
| Closing and reports sessions | Root | Their task, only where the machine or the developer turns them on | They are turned off or replaced | Root |
| Replaced supervisor | The new one | Hand over | The hand-over is read | The new one |
| Session the developer opened (`answer` if he only asked something) | Root, once it exists | What he asked there | His request is met | Root, never while he drives it |

Panels, auditors and other subagents belong to the session that launched them and end with their report. The root
launches only three kinds: a mission's carrier (`Mission: <id>`), and a read-only auditor or a panel (`Mission: none`). A
cloud run or a scheduled task is owned by the mission that launched it.

## Decisions

### D0. Three deliveries, one change for each
An independent judge read the change as one piece and found it too big to solve soon what it was written for. So:

| Change | What he notices | State |
|---|---|---|
| `supervision-hierarchy` (this one) | The root sees and closes everything, does not execute, wakes only to decide; every session has a visible role and an end; dialogs need a reason | Tasks ready to code |
| `supervision-hierarchy-carriers` | The doubtful cases of the root decided with data; the death of a carrier seen at once; a second reader of the questions | Written, tasks not split |
| `supervision-hierarchy-limits` | Budgets, loops, limits of subagents, frozen checks, repeated trials | Written, tasks not split |

**Where each requirement went.**

| Requirement | Where |
|---|---|
| H1, H3 to H9, H11, H13 to H20, H22 to H25, H27, H42 to H44, H51; I1 to I3, I5 to I8, I11, I13, I16 | Here, reduced. I4 is a scenario of I3; I13 is only one item for each expensive resume |
| H2 | Here: the certain cases are denied. New: H37 (the doubtful are counted), H38 (switched on first in one project), H39 (the hook knows who calls) |
| H36, H12, I12, rest of H7, H8 and I13 (H40, H41, I15) | Second delivery |
| H21, H26, H29 to H35, I9, I10, I14 | Third delivery. Here, as tasks: the lint of texts, the log of questions, the case set, three trials with one run each, and the idle share measured by hand |
| H10 (turns granted by the root) | Not built. The exclusion of `integrate` serializes, and the order between two missions is a message. It comes back only with a real collision |
| H28 (successors) | Not a requirement: a fault whose cause is known (F19). Task 7.4 |

H9, H11, H39 and H42 to H44 were meant for later. They came here because the root is denied merging and deploying in this delivery: from
that day somebody else has to be able to do it, also when the developer is away.

### D1. The `feature` role is the mission supervisor
There is no third kind of session. One name avoids two records of the same thing: the steps control (SR10 to SR12) stays as
it is, and the mission adds owner, finish, deadline and the integration and deployment of its own change. It takes no lock:
a lock is what makes a session permanent.

### D2. Modules
Each has one reason to change. The names do not exist today.

| Module | Only does |
|---|---|
| `missions.py` | The record of a mission and its legal transitions. No transcript, git or clock of its own |
| `mission_progress.py` | What a mission changed on disk, as a fingerprint |
| `mission_watch.py` | Findings of a project: `MISSION` and `NOMISSION` lines. The watcher, the census and the end of the turn print the same list |
| `mission_cmd.py` | The `mission` command, with its own function that registers it in a parser |
| `carriers.py` | Which mission a call belongs to: the line of the launch, the record by `tool_use_id`, the chain of parents |
| `root_gate.py` | What the root may not do, and the count of what is doubtful |
| `root_launch.py` | Where the root opens sessions: in its own project, or where he ordered it |
| `kinds.py` | What a session is. Replaces the rules spread over `closing`, `session_roles` and `usage_role`, which call it |
| `interruptions.py` | Whether a question has an admitted reason. `ask_gate` keeps who and where, and calls it; `ask-queue` calls it when an item is added |
| `decisions_page.py` | The page of decisions |

**Contracts between them**, fixed here so that the tracks of `tasks.md` can be written at the same time, each against a
double of the others:

```python
# missions            MissionError carries the exit code and the text. `key` is always the base_key of the repository
all(key) -> list[dict]; get(key, id) -> dict | None
open_(key, *, goal, source, finish, kind, owner, slug=None, scope="main", repo, worktree=None, branch=None, brief=None) -> dict
update(key, id, change) -> dict           # change edits the record in place under the file lock; raising writes nothing
for_session(key, session_id) -> dict | None         # only when carrier.kind is "session"
for_worktree(key, path) -> dict | None
for_launch(key, tool_use_id) -> dict | None         # by the carrier and by the pending launch
set_pending(rec, tool_use_id, host, alive); pending_of(rec) -> dict | None       # exit 3: live carrier, or pending under 60 s
set_carrier(rec, kind, id, host)          # clears pending. missions.py never imports carriers.py: the caller says who is alive
# mission_progress    both find the repository in the record
fingerprint(mission) -> str; waiting(mission, now) -> bool; missing(mission) -> list[str]   # parts of the finish not proved
# mission_watch       Finding(kind, id, state, facts); kind is "MISSION" or "NOMISSION"
findings(key, now, rows) -> list[Finding]; line(finding) -> str
# kinds               Role(name, owner, mission, finish, deadline)
role(row, key) -> Role
gone(session_id, key) -> bool | None      # archived, absent or replaced; None when it cannot be read. Used by ask-queue (I16)
# carriers            ROOT, a mission, or UNKNOWN when the metadata cannot be read
who(event, key) -> dict | str; launch(event, key) -> str | None      # the text of a denial, or nothing
state(mission, now) -> Carrier(alive: bool | None, ended: bool, started: bool, transcript: str | None, agent: str | None)
# root_gate           Verdict(action, cls, sign); action is "pass", "count" or "deny". caller comes from carriers.who
judge(event, caller, settings) -> Verdict; mode(settings, now) -> "count" | "deny"      # the only reader of root_executes
# interruptions
missing(item, read) -> list[str]; judge_dialog(event, queue) -> str | None
```

`mission step` and `mission_watch` ask `carriers.state`, which may reuse `stalls.threads`. A missing mark of having finished is
not proof of life: `alive` is then None unless something else proves it (H44). `integrate` asks who owns it twice, before and
after waiting for its turn: the carrier passes both times by the same single function. `judge` covers `mission open`, `step`,
`done`, `close`, `reopen` and `audit`.

`watch.py`, `hook.py`, `census.py`, `closable.py`, `backlog.py`, `lock.py` and `revival.py` get a call each, not a rewrite.

### D3. The mission record
`<supervisor home>/missions/<project key>/<id>.json`, written under a file lock and replaced atomically, like the role
records:

```json
{"id": "m-…", "goal": "…", "source": {"kind": "order|spec|backlog|finding", "ref": "…"}, "kind": "feature|support|answer",
 "slug": "…", "scope": "main", "owner": "root|<mission id>", "finish": ["…"],
 "repo": "<checkout>", "worktree": "…", "branch": "…", "brief": "<path of the stored copy>",
 "carrier": {"kind": "session|subagent", "id": "<session or tool_use_id>", "host": "<session>"},
 "pending": {"id": "<tool_use_id>", "at": "…", "host": "<session>"},
 "past_carriers": [], "progress": {"print": "…", "at": "…"}, "wait": null, "order": {"at": null, "until": null, "message": null},
 "remaining": null, "state": "open|done|closed|parked", "history": []}
```

`carrier` and `pending` are null when there is none. `mission open --goal … --source … --finish … [--kind …] [--slug …]` is one
line. `mission open` and `mission step` also take `--worktree`, `--branch` and `--brief`, and a launch needs them unless the kind
is `answer`. An installation or a publication has a worktree of its own too, detached at the commit it installs; in a
project without git the worktree is its folder. Roles that a lock states are read from the lock, never copied.

**One register.** This record owns the declared half of each row: owner, mission, finish, deadline. `supervision-inventory`,
still on an open branch, owns the observed half and takes those four from here by the identifier of the mission. It never
writes them. Decided now, so that neither branch builds the other's half.

### D4. The ladder has two steps
Time runs only while the mission owes progress: not during a recorded wait, a pause, a turn of the developer or a limit of
the plan.

| Step | Opens when | The root does | It lasts |
|---|---|---|---|
| Order, unless waking its session needs his approval: then replace from disk (H20) | No progress for `progress_min` (feature 60 min, support 30) | One concrete action, its proof and its hour | Until that hour, `order_max_min` (60) at most |
| Replace or close | The hour passed, or the carrier ended without `done` | Saves the work and gives the mission to another carrier, or closes it with its reason; archives the former | — |

There is no «take over»: the root never ends with the work in its own hands. Progress returns the mission to the start. The
code records each step, refuses one out of order, and takes as given only a message that is in the transcript of the carrier.

### D5. Three ends, not one
A finish proved on disk does not fit everything, and what does not fit would stay open for ever:

- **The rest belongs to somebody else** (H13). `mission done --remaining <what> <who>`: the rest goes to the root with a day
  to look at it, and the session is archived. Accepted only for a third party, a hard limit that is already in the queue, or
  the open mission that will do it (one publication for several missions, for example). The root cannot keep an operation
  for itself: it may not execute it.
- **It was a question** (H4, H14). Kind `answer`: it ends with the reply, nothing on disk and nothing running.
- **The finish is proved and nobody says so** (H14). The root closes it all the same.

### D6. Who carries a mission when the developer is away
`start_session` works only in a turn of his. In such a turn the carrier is a session. Outside it, it is a subagent of the
root with the same brief, its own worktree and its own branch, that commits after each micro-task. If the root's process
dies, the record, the brief and the commits are on disk; in this delivery the mission falls due and is replaced from there,
and in the next one the death is seen at once.

**No race.** A launch returns when the subagent is already working, so recording it afterwards is too late. The line
`Mission: <id>` in the text of the launch is read by the hook *before* it, and the launch is written as pending, with the
identifier of that call. When the subagent acts, the hook has its `agent_id`, reads in its metadata the identifier of the call that
launched it, or that of its parents, and finds the mission (F31). There is no command to record a carrier.

**A launch is not yet a carrier** (H42). Another control can refuse the same call after this one wrote it: 11 launches of a
week never started. A mission with a carrier that never existed would refuse every other launch for ever. So the pending
launch becomes the carrier when the metadata of a subagent names that call. Age alone does not free it: a subagent that only
reads makes no call that the hook receives. Whoever launches again looks for that metadata first and promotes; only a launch of
more than 60 seconds without it counts as none, and then the mission is `due:replace`.

**Alive, gone or unknown** (H44). `alive: None` with its transcript silent for `progress_min`, or with a host in another process
than the one that launched it, is gone: replace, no order before. Any other None counts as alive. So it neither blocks a
mission for ever nor makes two carriers.

**Who calls.** The hook is the authority (H39). `integrate` and `mission` run with the identifier of the parent session and
cannot tell a subagent from it (F30), so their texts do not say that they check it.

### D7. What the root may not do
Reading, messages, supervision commands, its registry, the queue, `git fetch`, its launches: nothing of that is touched.

| Class | Delivery 1 | Recognised by |
|---|---|---|
| Write outside the supervision folder | Denied | The write tools, and the literal targets that `shell_writes` reads. Also allowed: the temporary folder of the session, its memory, and `root_write_dirs` of the configuration (the notes) |
| Merge | Denied | `git merge`, `rebase`, `cherry-pick`; `supervisor-lock integrate` |
| Any other way to move the main branch | Denied when it moves it, counted otherwise | `git pull <branch>`, `am`, `apply`, `revert`, `reset --hard`, `update-ref`, `branch -f`, by the branch named or checked out. A pull from the branch's own upstream is counted: it brings what is already published |
| Push to the main branch | Denied | The reference written, or the branch checked out when none is; a tag too |
| Merge of a pull request | Denied | `gh pr merge` and its form with `gh api` |
| Launch of a workflow | Denied | `gh workflow run`, `gh run rerun`, `actions-launch` without `--dry-run`: its `--check CMD` is the rehearsal it runs before launching |
| Release | Denied | `gh release create`, `upload`, `edit` or `delete`; publishing a package or an app |
| Deployment | Denied | `deploy_commands` of the project, added to the built-in list |
| Installation | Denied | The installer of the toolkit, of plugins and of packages of the machine |
| Shell script run from a file (`bash x.sh`, `./x.sh`) | As the certain command it runs; counted as `script` if it has none | The commands that `shell_writes` reads in it, not comments nor quoted text |
| Command installed in the scripts folder of the machine | By its name and arguments | Never by its text: `actions-launch --dry-run` passes |
| A wrapper (`heavy-job run --`, `flock`, `timeout`) | As the command behind it | It is taken off before judging |
| Program in another language (`python3 x.py`), script that cannot be read | Counted as `script` | The sign its text shows |
| Inline program, command that cannot be parsed | Counted | `-c`, `<<`, `eval`; `shell_writes` has to say «could not read» (F35) |
| Heavy job on this machine | Denied | `heavy-job run` and `hold`, and a test run that `heavy_job_classifier` calls heavy. The root held the only slot for an hour while its own sessions waited 93 minutes. Asking how the queue or the cloud is, and `cloud-tests request`, pass |
| A session in another project (`root_launch.py`, H51) | Denied | `cwd` or `repository` of `start_session`, resolved. His order is quoted in the brief as `Order: <words>` and looked for in what he typed in that session. Counted when nothing says whose the place is |
| Commit, push of another branch, light test, copy to another machine | Counted | Their first words |

**Built-in list of deployments**, always on: targets of `make` or scripts of a package manager that begin with `deploy`,
`release`, `publish` or `prod-`; an executable called `deploy` or that ends in `-deploy` or `-deploy.sh`; `npm publish`,
`twine upload`, `docker push`; the upload commands of the two app stores. `deploy_commands` adds the ones a project has with
another name. None of them names a machine or a project.

**Why the text of a program is only a sign.** Four of the 63 Python programs of this repository have `git push` or a like
command in their text, and all four only mention it or push a branch of results: judged by that text, asking one of them for
its status would be a push to the main branch. That is not a certain case.

**Who is judged** (`judge(event, caller, settings)`):

| Caller | Judged by |
|---|---|
| The root | The table above |
| A subagent with `Mission: none` (a panel or an auditor) | Nothing is denied: it passes and is counted as `unknown`, because only the root itself is stopped |
| The carrier of a mission, or a subagent below it | Only its direct writes to a product file of another worktree or of the main checkout. Not what `integrate` runs, an installation, the temporary folder nor `root_write_dirs`: a literal «only in its worktree» would stop the merge it was told to do |
| Either, on `integrate` and the commands of `mission` | H39 |
| Unknown: its metadata cannot be read | Counted and logged, and a finding of the round. Nothing is denied: an update of the app that renames a field must not leave everybody without hands |

**Why the doubtful only count.** An earlier version refused what it could not read. Measured, that is 72 false denials a day
(F28). The second delivery decides class by class with the count.

**Switched on first in one place.** `root_executes` ships as `count`. This toolkit's own project declares `deny` in its own
override, which needs no approval because it only restricts. Not before these, because each can stop the work while the
developer is away (task 8.4):

| It would stop because | Condition | Case |
|---|---|---|
| A mission keeps a carrier that never existed, a subagent cannot integrate, unreadable metadata makes everybody the root, or an operation is left to a root that may not run it | The cases pass over the installed files | H42, H44; H9 «Integration by a subagent»; H39 «Its metadata cannot be read»; H13 «It leaves the rest to the root» |
| The rules of the machine still say that only the supervisor deploys, and a carrier reads them and refuses | 8.2 and 8.3 are done, and one real merge was made by a subagent that carries a mission | H9, seen in the history of the repository |
| An episode of the reserve mode refuses subagents | The project is exempt, and `mode` is tested with an episode | H38 «A project in reserve mode» |
| A mission waits for the approval to wake an expensive session | Its carrier is replaced from disk first | H20 «Expensive to wake» |

It becomes the value for everybody (task 8.5) when, there:
three days have passed; 50 denials, or all of them if there are fewer, were read by somebody who did not write the control
and none was wrong; and no mission waited more than an hour for a carrier because of it. If after seven days one of the
three fails, the root of this project opens the mission that corrects it. There is a fourth condition, for the change of
value and not for the trial: the **reserve mode** (H38). While an episode lasts in a project subject to it, no subagent can be
launched, so nobody but the root could integrate, and `deny` has to read as `count`. `root_gate.mode` is the only place that
reads the value. The first project is exempt from episodes. Until then the other roots are told by the text,
and their round says how many times they executed.

**Cost.** Some 30 pieces of work a day go to carriers (F28, F29). The filter of the watcher (H25) goes in first to pay
for it: six turns in ten did nothing that can be seen (F16). How many tokens that saves has not been
measured; task 8.7 does. A small order typed in the root is a mission of one line and a subagent.

**If the control fails** it lets the call through, logs it, and the next round says that it does not work.

### D8. Scopes
A subproject stays what it is good for: a partition of paths, branches and changes that says who writes where. It no longer
calls for a supervisor. A supervisor of a scope exists only while an open mission names it, which is justified when the work
is long, can advance in parallel and has disjoint paths. When it ends, the scope is the root's again with no step to take,
because the census of the root always covered it.

### D9. Helpers
- Closing and reports: as `helpers-off-weak-machines` has them; where on, their mission is their task.
- Replaced supervisor or helper: the lock already keeps `reclaimed_from`; from now on it is a finding until it is archived.
- Questions session: archived when nothing is admitted and open, or asked (H19). Bringing the same one back avoids
  `start_session`, the only reason it was kept open. `revival.question_hold` answers «gone» for an archived one: the batch
  waits and the root brings it back. It works in a turn he did not open (F11). If the app refuses, the question waits in the
  queue and on the page. To undo: keep it open and asleep.
- A question lives in the queue, not in the session that showed it. So the queue itself returns it to `open` when that
  session is gone (I16): a step that somebody has to remember is how five of them were lost (F38). It also lets the former
  session be archived, because what was asked there no longer holds it.
  The published requirements of the account switch need no change: they already leave out archived sessions, and this one is
  not archived while something is asked.

### D10. Controls and their switch
`hierarchy` (`on`, `off`) in the piece `supervision`; for one project, only an override its owner approved can turn it off.

| Control | On an error | Why |
|---|---|---|
| Questions (I11) | Denied, written down, the work goes on | A wrong denial costs a default; a wrong dialog parks the session |
| Everything else | Let through and logged; the round says it | Holding a call or a turn on an error repeats it for ever |

The module cannot deny when it crashes or hangs: the wrapper hides its exit code and cuts it at 4 seconds (F33). So the
wrapper itself prints the denial when the module ends badly or says nothing of a question, and stays silent for any other
tool. Not knowing whether he is present is not an error of this kind (F37): the item decides.

### D11. Structure
Mixed responsibilities found: «what is this session» answered in three places; `integration` mixes exclusion with
permission. Those are separated, because this change would otherwise write a fourth copy. `watch`, `revival`, `waits` and
`reports` are large and mixed too, but nothing here needs them split: an earlier restructure of the watcher was rejected,
and its lessons apply to `mission_watch`: a line counts as told only when it was printed, and a state that cannot be
written must not loop.

### D12. Strict and cheap
Strict is what the code looks at, every minute and without tokens; cheap is how often it wakes the root. So the watcher
computes the ladder and stays silent until a step is due, in every phase and not only on guard. The end of a turn says
nothing by itself. What waits for somebody else is recorded with that somebody and is not news until it changes. An approval
of his is work owed to him, so it has an owner and an end that is checked (a turn of the session).

### D13. Interruptions: a reason, not a presence
The test has two halves, and both must hold: it needs his attention, and neither the session nor its subagents can
determine whether they can go on safely. The code cannot judge a doubt, so it asks for what a real one leaves behind:

| Reason | Needs his attention because | Nobody else can determine it because |
|---|---|---|
| `authorization` | A written rule or a control reserves the act to him | No agent can give a permission |
| `datum` | Only he has the fact | It was looked for, and where is written |
| `asked` | He asked to choose | His words |
| `radical` | It would throw away much future work | Unanimous panel, with the cost |
| `undetermined` | Going on could do harm | Sources read, and a panel that mostly could not determine it |
| `cost` | He reserved that spending | The batch `resume-approval` prepared |

An earlier idea was to deny any dialog with a recommended option. The data refused it (F21): it stops more than a third of
the questions that did need him, and deleting the mark evades it. What settles it is the reason; the mark only tells that
an `undetermined` is not one.

What code does not prove: that the sources were read well, or that the datum is nowhere. In this delivery nobody else looks;
the second reader comes in the next one. What a refusal does is name the field that is missing, so a needed question is
completed and shown in the same turn (D15).

The present exceptions, one by one:

| Today | From now on | Why |
|---|---|---|
| A message of his under `fresh_min` allows any dialog | Only decides where an admitted one is shown | Presence says he can answer, not that he has to |
| `dialog_presence_min` | The value he set is not touched. The question control stops taking it as an admission; the message control keeps its use | The declared reason makes it unnecessary: D15 |
| A phrase that asks to be asked | Kept, as `asked`, for that matter only. An invitation to discuss is not one: the answer is a position in the conversation | It is his order; reading more into it was a mistake of a supervisor |
| The dialog another control offers for an order of his | Kept, as `authorization` | Only his answer opens it |
| The questions session passes always, «without changing a word» | Same test | It is where most dialogs open |
| A denied dialog passes when repeated | It does not; an admitted reason is the way through | 23 dialogs reached him like that |
| A confirmation needed to write to another project | Kept | It is a safety gate; loosening it is not in this change |
| Radical course by a unanimous panel | Kept | It is the test, applied by three |
| Partial batch: blocks an order, or has blocked real work for a day, every 12 hours | Kept as he ordered it, for admitted items. The rest is on the page with its default | His order, and the test does not replace it: it says what can be asked, this says when |
| Expensive resume | Kept, as `cost` | He reserved it |
| Final batch: results, decisions to confirm, «anything else?» | Only admitted questions; the rest is told | If it was decided, it could be determined |
| An approval a rule reserves to him (a voice, a poster) | Kept, as `authorization`; the provisional goes on meanwhile | Written by him |
| Sessions without a supervisor, offers, plans, buttons | Same test; a plan only in the plan mode he chose | The philosophy is not only for supervised projects |

A permission to do the work is not touched by any of this: a hard limit is still not done, noted, and the rest goes on.

### Texts that push towards asking
| Text | Change |
|---|---|
| `f5-decisiones.md`, «La tanda final», points 1, 4, 5 and 6, and the default «Confirmar» | Told on the page of decisions. Points 2 and 3 stay |
| `f5-decisiones.md`: the recommendation first, and passing the questions as they came | The reason first |
| `deny.py`, «con las opciones y la que recomiendas» | If you recommend one, apply it and report it |
| `ask_gate` and `deny.py`: «salvo cuando te está escribiendo aquí» and the same in the other two denials | The reason test, in two sentences and with the command that records a decision |
| `ask-queue-prompt`, which puts the stored questions in his next message | Only admitted items; the rest is decided again by the session. That file is in the open branch: after it |
| `desatencion-sin-preguntas.md`, «Si él está escribiendo…» | Presence says where, not whether; the paragraph on what the control does not match goes |
| `supervisor-decide-lo-documentado.md`, `despliegue-y-limites-duros.md` | Their sections on when to ask point to the test |
| `spawn-task-duplicate-gate`, the two denials that say to ask him about a second session | Go on with the existing session and say so |
| `session-nudge` and `handoff-guard` texts about a question without an answer | Apply the default, record it and go on |
| `/cierra-sesion`, phases 2 and 2b | Classify by what is on disk; only an admitted item is asked |
| `/sumario-spec` without an argument | The change worked on most recently, and it says which |
| `/finaliza-spec` on the main branch | Creates the working branch; no question |
| `openspec-propose`, `opsx-propose`, `openspec-e2e-regression-guard`, `openspec-fix-changes-gitignore` | The rule of the project, or the reversible option, recorded |

### D14. The text
`SKILL.md` opens with the principle and the hierarchy. Draft of its first two sections:

> # Supervisa sesiones
>
> ## Para qué estás: lo especificado se resuelve solo
>
> El objetivo es que lo que se especificó quede resuelto sin esperar a nadie. Ante una duda, lees lo escrito; si no basta,
> decide un panel. Aplicas lo decidido, lo anotas y sigues.
>
> Al desarrollador solo se le interrumpe si se cumplen las dos cosas: hace falta su atención, y ni tú ni tus subagentes
> podéis determinar si se puede seguir de forma segura. El miedo a hacerlo mal no es un motivo. Si dudas entre
> opciones y una te parece mejor, esa es la decisión. Lo que no está autorizado no se hace: se apunta, y el resto sigue.
>
> ## Quién manda y quién hace
>
> En cada proyecto hay una supervisora raíz. Es la única sesión permanente y responde de todo lo que pasa en él. No
> ejecuta: audita, pregunta, ordena, reparte y cierra. Si te ves escribiendo código, integrando o desplegando desde la
> raíz, ese trabajo necesita una sesión con cometido.
>
> Las demás sesiones existen para algo. Cada una tiene un cometido, responde ante la raíz, termina cuando el resultado
> está comprobado en disco y entonces se archiva. Nadie más se queda de guardia.
>
> Lo que pasa en el proyecto y nadie pidió también es asunto de la raíz.

Then the table of roles above, in Spanish, and «¿cuál soy?»: `supervisor-lock role` answers it, and each role reads one file.

| File | Who reads it | Comes from | Limit now → third delivery |
|---|---|---|---|
| `SKILL.md` | Everybody | Rewritten | 15 000 (the core limit stays 17 500) |
| `reference/raiz.md` | Root | `f1-f4`, F9, «Guardia», «La escalera», `subproyectos` §2 | 14 000 |
| `reference/cometido.md` | Mission supervisor, support | `f6-f9`, `sesion-supervisada`, `modo-publicar-primero` | 16 000 |
| `reference/arranque.md` | Root, once | itself, `subproyectos` §1, registry of `registro-y-cierre` | 20 000 → 16 000 |
| `reference/f4b-cierre-de-sesiones.md` | Root | itself | 14 000 → 11 000 |
| `reference/f5-decisiones.md` | Root, questions | itself | 15 000 → 14 000 |
| `reference/vigilancia.md` | Root, by signal | itself | 47 000 → 34 000 |
| `reference/registro-y-cierre.md` | Root | itself | 12 000 → merged |
| `reference/informes.md` | Reports session | itself | 13 500 → 12 000 |
| `reference/modo-reserva.md` | Root, in an episode | itself | 14 300 → 11 000 |
| `reference/subsupervision-consumo.md` | Usage role | itself | 5 800 → 4 500 |
| `reference/piezas-opcionales.md` | Installer | itself | 11 700 → 6 000 |
| `reference/cambios.md` | Root, on reload | only steps some live lock has not loaded | 10 000 → 8 000 |
| **Whole skill** | | 248 784 today | **205 000 → 165 000** |

What a role has to read: the root at most 50 000 characters to start; a session with a mission, 32 000.

Deleted: `f1-f4.md`, `f6-f9.md`, `sesion-supervisada.md`, `subproyectos.md`, `anti-patrones.md` and
`modo-publicar-primero.md`. Passages that go or change:

| Passage | What happens |
|---|---|
| `SKILL.md`: title «una supervisora por proyecto», «¿La supervisora es otra sesión?», §0 | Replaced by the hierarchy |
| `SKILL.md`, «Nunca parada» | To `raiz.md`: the four sources open missions, the root does none of them |
| `SKILL.md` and `f6-f9`, F6 to F8 | To `cometido.md`. The root keeps the order between two missions |
| `f6-f9`, F9, points 7 and 8; `anti-patrones` 48 | Guard and a kept lock are for the root alone |
| `subproyectos`, «Una supervisora no censa…», «Supervisoras que faltan», §2 | Deleted: they are the isolation |
| `subproyectos` §1, §4 | Merged in `arranque.md` and `cometido.md` |
| `sesion-supervisada`, «Lo que no eres» | Deleted for a feature; kept for support |
| `f4b` and `f5`, «No se cierra ni se archiva» | Deleted: H14 and H19 replace them |
| `vigilancia`, «La escalera» | Only for a hung session; the one for lack of progress is in `raiz.md` |
| `vigilancia`, «Guardia» | Merged in `raiz.md` |
| `anti-patrones` | The items that a control enforces or a rule already says are deleted; the rest go to the file of their role |
| `cambios` | Entries every live lock has loaded are deleted: git keeps them |

Method texts carry no authorization: a machine's own policy (who may archive, deploy or push without asking) lives in one
private file of its overlay, `reference/politica-de-la-maquina.md`, which `SKILL.md` names if present.

### D15. What the rule does to the questions that were asked
705 questions of two weeks: 407 needed him, 298 did not. Two readers who knew neither the class nor his answer applied the
rule to a sample by strata (125 needed, 90 needless). They stopped 66 % of the needless ones and **8 % of the needed ones**,
11 of the 125.

**Those 11, one by one.** For each, the reason that admits it and what its text lacked:

| What it was | How many | Reason | What was missing | Once completed |
|---|---|---|---|---|
| Sign in to a service; stop the site of a paused project; delete in an account he had closed to them | 3 | `authorization` | The sentence that reserves it | Shown |
| Record a voice again; a public text in his name; put products on sale | 3 | `authorization` | The sentence that reserves it | Shown |
| A minimum and a period of a survey; a commercial name | 2 | `datum` | Where it was looked for | Shown |
| Wake a session; open others after an approval | 2 | `cost` | The batch of `resume-approval` | Shown |
| A logo he had already chosen | 1 | None: it was answered | — | Stopped, rightly |

So 10 of the 11 were good questions badly presented. In this delivery no reader judges: the code refuses, names the field
that is missing, and the same dialog opens in the same turn once it is there (I3, «Completed in the same turn»). The eleventh
was not a needed question. **Needed questions lost for good: none of the 125**; the price is one more command in the turn. The ten patterns are in
`cases/interruptions.json` (Q46 to Q55), each tried without its field and with it. The reasons were assigned by the author
of this change, and that the sentence exists in a file was checked only for the rules, not for each project.

**The other error.** How many needless ones get through is not known. The 66 % is a reading; the code alone stops those
without a reason, without proof, with a confirmation or with a recommended option under `undetermined`. A session that writes
a good reason for a bad question gets its dialog until the second reader exists. Task 8.7 measures both after a week.

The collected questions are private and stay out of the repository. What is versioned are their patterns, rewritten.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Who answers for whom, the ladder, what counts as progress | Domain | — | own |
| Record with atomic write and file lock | Common | this repository: `work_role.change`, `util.write_json_atomic` | reuse; the store class moves to a shared helper |
| Whether a subagent lives | Common | this repository: `stalls.threads`, `reviews.tasks_of` | reuse |
| Steps of the flow read from disk | Common | this repository: `work_steps` | reuse |
| Files a shell command writes | Common | this repository: `shell_writes`, `work_gate` | reuse for the root |
| Known waits | Common | this repository: `waits` | reuse |
| Conditions to archive | Common | this repository: `closable`, `unshown`, `developer` | reuse |
| Mutual exclusion of integrations | Common | this repository: `integration` | reuse |
| Sleeping by order | Common | the change that adds `asleep.py` | reuse once merged |

Patterns of other repositories, read in their code by stars. Patterns only: no code and no text is copied.

| Pattern | Seen in (licence) | Where it is here |
|---|---|---|
| No way to ask when nobody is there, also for subagents; a closed list of causes | deer-flow (MIT), superpowers (MIT) | I2, I3, I11 |
| The one who directs has no tool to write | openclaw (MIT); oh-my-openagent (Sustainable Use: only the idea) | H2 |
| Each role reads its own text. Workers with the text of the one who directs started the whole flow again | orca (MIT), superpowers | H23 |
| The same stopped state is judged once | paperclip (MIT) | H25 |
| Budgets, loops, limits of children, frozen checks, repeated trials | gemini-cli (Apache-2.0), hermes-agent (MIT) and the ones above | Third delivery |

## Other changes

| Change | Taken | Superseded | Collides |
|---|---|---|---|
| `supervised-session-roles` | Records, marker, steps, the gate | SR1 (no integration or deployment), SR13 for the root, SR24 (who is outside) | `work_role`, `work_gate` |
| `supervisor-subprojects` | Declarations, membership, titles, queue scopes, exclusion | Isolation of the root | `census`, `closing`, `subprojects` |
| `unattended-never-blocks` | The «Mientras tanto» line, the order of the test, the three early paths | Presence as a door; decisions confirmed in the final batch | `ask_gate`, `deny`, the rule |
| `developer-question-batches` (published) | Order, a day of age, a batch every 12 hours | That an item without a reason can be due | `ask-queue` |
| `questions-session-top-level` (published) | Where it hangs, `DETACH`, `ANSWERED` | That it is never denied twice, for the reason of its question | `ask_gate` |
| `account-switch-questions-resume` (published) | All of it | Nothing (D9) | None |
| `supervision-inventory` (open branch) | «What is said is not progress», closed list of waits | Nothing: it observes, this declares (D3) | Both add watcher lines |
| `supervision-structure` (rejected) | The lessons of its refutation (D11) | — | None |
| The branch of the account switch (open) | `asleep.holds` and `asleep.lock` as the only test of «asleep by order» | — | Nine files: the tasks marked «after» in `tasks.md` |

## Rules of the machine that contradict this

The repository has the general form of some; the machine has its own. They change with the text (tasks 5.5 and 8.2), because a
root that reads both obeys the older one.

| What it says today | What it has to say |
|---|---|
| In a supervised project only the supervisor deploys (the rule on deployments, the one on closing) | The carrier of the mission deploys its change; the root never does |
| The supervisor integrates and deploys (the rule on what the supervisor decides, the table of roles and models) | It orders and checks; the carrier does |
| The final batch presents each decision to confirm, the links to approve and «anything else?» (three rules) | Only admitted questions; the rest is on the page |
| What blocks real work for over a day is shown, one batch every 12 hours | Stays |
| The root is on guard when there is nothing to do | Stays, for the root alone |
| A new supervisor leaves the former one alone; the questions session is never archived | Both go |
| Nothing says that the root may archive without asking | The written authorization to archive what ended: the app asks for it (F36) |

## Migration

Merging the source is not enough where a private overlay replaces skill files. In this order, by whoever installs:

1. Cut the overlay down to the policy file and the references that exist only there. Install. `skill-lint` measures the
   *installed* skill, so an overlay left in place fails.
2. Change the machine's own rules that say that the supervisor deploys, or that the supervisor and its questions session
   are never archived. The list is above, «Rules of the machine that contradict this».
3. Each live supervisor reloads, as with any change of the skill:
   - **Root:** runs `mission audit`. For each session, scope and lock without a mission it writes one with its finish, or
     closes it. Nothing is stopped to do this. It starts no session that was asleep, paused or waiting for approval.
   - **Supervisor of a scope, awake:** receives its mission from the root. If its work is finished it runs
     `release --handover` and rests; the root verifies and archives it. It does not rearm a watcher for guard.
   - **Asleep by order, or in a paused project:** nothing is sent. The root writes one line saying that it is left out.
   - **Session with a feature in progress:** keeps its role and steps; the root writes its mission from its change.
   - **Replaced supervisors and helpers still open:** hand-over read, his messages there taken over, then archived.
   - **Resumes he approved that nobody delivered:** the root delivers them or gives the mission to another carrier.
4. Costly wakes keep their approval. A supervisor that would be expensive to wake gets its mission written and is not woken:
   the root hands over from disk and asks for approval only if something is not on disk.

## Risks

| Risk | Answer |
|---|---|
| The root, forbidden to act, leaves a project stuck | One project first; the carrier can always be a subagent; a mission without a carrier is due at once |
| In the other projects the root goes on executing until the switch | The round says how many times, and task 8.5 has its condition and its day |
| The count of the doubtful never gets read | It is task 0.2 of the second delivery, and its owner is the root of this project |
| A root ignores the same finding round after round | At the third the control itself tells the developer, in one line |
| Sessions learn to fill in a reason to get their dialog | The proofs that can be checked are checked (file, transcript, batch); the rest shows in the log |
| The control of questions breaks and he hears nothing | The log keeps each question and the round of the root shows them; the message of the turn can still say it |
| A wrong «no progress» replaces good work | Long waits are recorded; an order with an hour comes first; replacing saves the work |
| Archiving loses something | Same conditions as closing today, plus hand-over; archiving is undone with `unarchive_session` |
| Title, role and mission disagree | The title is written from the record, never read as a source |

## Settled from written sources

Nothing is left for the developer. Each choice, its source and how to undo it:

| Choice | Source | To undo |
|---|---|---|
| The root is denied the certain cases and the doubtful are counted | His first point, and the decision of the supervisor after the judgement | `root_executes: count`; `hierarchy: off` |
| Commits, work branches and light tests are counted, not denied; a heavy job is denied | They are not in the list of certain cases of that decision; a commit of its own register is legitimate | Move the class in `root_gate.py` |
| The questions session is archived with nothing to ask | His specification: only the root is permanent | Keep it open and asleep |
| What blocks real work for a day is shown, every 12 hours | His order, which the newer one does not replace | `ask_due_after_h` |
| Work without an order is asked for its reason once, then stopped with everything kept | His specification, point 3, and that nothing is lost | Stop at once |
| Decisions already taken are told, not confirmed | His criterion for interrupting, newer than the rule of the final batch. He changed 21 of 125, so the page is put in front of him | Restore the confirmations of the batch |
| The test also holds without a supervisor | The rule of unattended work: every session, supervised or not | A key per project, approved by its owner |
| His value of `dialog_presence_min` stays | He set it; the declared reason makes it unnecessary | — |
| On an error the dialog is denied, also when he is present | Interrupting needs a reason, and an error is not one | `ASK_GATE=off` |
| `progress_min` 60 and 30, `order_max_min` 60, `round_min` 30 | Nothing written: working values, to adjust with the first weeks | Keys of the configuration |
