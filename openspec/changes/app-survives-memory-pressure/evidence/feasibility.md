# Feasibility evidence — app-survives-memory-pressure

Read and run on the reference machine on 2026-12-20, by hand, on processes the probe started itself. No pid, unit
suffix, account or path of the machine is written here; `<pid>` and `<epoch>` stand for the values seen.

## 0.3 — adopting a throwaway process tree into a transient scope (DONE)

**Setup.** One detached `sh -c 'sleep 300 & sleep 300'` started by the probe (a shell and two `sleep` children). Before
the call, all three processes were in the app's main scope, `app.slice/app-<desktop id>-<pid>.scope`: a process started
from a session's shell lands there, which confirms F1.

**Call (exact argv).**

```
busctl --user call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager \
  StartTransientUnit 'ssa(sv)a(sa(sv))' claude-session-probe-<epoch>.scope fail 5 \
  PIDs au 2 <pid-1> <pid-2> \
  Description s claude-session-probe \
  Slice s app.slice \
  MemoryHigh t 4294967296 \
  CollectMode s inactive-or-failed \
  0
```

The last `0` is the empty `aux` array of the signature. Reply: `o "/org/freedesktop/systemd1/job/<n>"`, exit 0.

**Seen.**

| Check | Result |
|---|---|
| Unit state right after the reply | `ActiveState=active`, `Slice=app.slice`, `CollectMode=inactive-or-failed`, `MemoryHigh=4294967296` |
| `memory.high` of the new cgroup | `4294967296`, the value asked for |
| `/proc/<pid>/cgroup` of the two adopted `sleep` processes, read in the same instant as the reply | still the old app scope |
| the same, read about a second later | `app.slice/claude-session-probe-<epoch>.scope` |
| `cgroup.procs` of the new scope, read in the same instant as the reply | empty; a second later, exactly the two adopted pids |
| the parent `sh`, not in `PIDs` | stayed in the app scope: only the listed pids move |
| a pid that does not exist in `PIDs` (a typo of the probe) | `Call failed: Failed to set unit properties: No such process`, exit 1 |
| `systemctl --user stop claude-session-probe-<epoch>.scope` | exit 0; the scope is `inactive`, no unit and no cgroup directory with that name is listed, both `sleep` processes are gone |

**Consequences for D2.**

1. **The move is asynchronous.** The method returns a job path before the processes are in the new cgroup. Whoever
   verifies the move (the hook, the real-syscall test) polls `/proc/<pid>/cgroup` for up to about two seconds instead of
   reading it once. The hook itself does not have to wait: it can record the unit at once and let `--list` check later.
2. **A missing pid fails the whole call**, and no unit is created. A process that exits between the walk and the call
   makes the call fail; the hook should retry once with the pids that still exist and otherwise fail open (D2).
3. **`PIDs` moves exactly the pids listed**, not their parents: the wrapper, the CLI and every live descendant have to be
   listed, and a descendant started after the call inherits the scope.
4. **Stopping the scope kills what is in it.** `reap` by exact unit name is therefore enough to clean an orphaned
   session (D3); it must never be run on a unit the piece did not create.
5. **`fail` as the mode** makes a second call with the same name an error instead of a replacement, so a repeated hook
   cannot move a session twice into two scopes.

## 0.1 — a live session adopted into a scope keeps working (DONE, 2026-12-21)

Done by hand, on 2026-12-21, on one real throwaway session of the app. Nothing of a project, a supervisor or another
session was touched. As in 0.3, no pid, unit suffix, account, session id or path of the machine is written here.

**Setup.** One throwaway session opened in a scratch folder outside any project (no supervision lock sees it). It
answered once. It had four processes: the per-session wrapper, the CLI and two MCP servers, all in the app's main scope
(`app.slice/app-<desktop id>-<pid>.scope`).

**The move.** The four pids were adopted with the call of 0.3 (`StartTransientUnit`, `Slice=app.slice`,
`MemoryHigh=4294967296`, `CollectMode=inactive-or-failed`): exit 0, the unit `active`, and two seconds later all four
pids were listed in the new scope.

**Seen.**

| Check | Result |
|---|---|
| A message sent about one minute after the move, asking for one Bash command and one MCP tool | the session answered; both calls worked |
| `/proc/self/cgroup` printed by the Bash command's child | the new scope: a process started after the move inherits it |
| The four processes and the unit, eleven minutes after the move | all four alive and still in the scope, unit `active` |
| `memory.current` of the new scope | about 11 MB: only what is charged after the move; what the old cgroup already held stays charged there |
| The session archived in the app | seconds later the four processes were gone and the scope had disappeared by itself: `ActiveState=inactive`, no cgroup directory, and `systemctl --user stop <unit>` answered «not loaded» (exit 5). Nobody stopped the scope by hand |

**Consequences for D2.**

1. **D2 goes ahead.** The moved session answers, its MCP and Bash tools work, its processes stay in the scope for at
   least eleven minutes and the app does not move them back. H1 holds for this case.
2. **The move should happen as early as possible** (the `SessionStart` hook), because memory already charged to the old
   cgroup is not moved: only new pages are charged to the new one. A ceiling (`MemoryHigh`) therefore does not count
   what the session allocated before the move, and the size shown for the scope is a lower bound.
3. **The app's own cleanup works with a moved session** (observed for archive): the app ends the processes, the scope
   becomes empty and `CollectMode=inactive-or-failed` removes the unit with nobody calling `stop`. Not observed: closing
   a session without archiving it, and the app dying with a moved session alive.
4. **`--reap` must treat «not loaded» as already done** (exit 5, or the words «not loaded» in the answer): the record is
   forgotten without an error, because a scope can vanish before the reaper arrives.
5. **A record of an archived session outlives its scope**: it is forgotten when its CLI is gone, not when someone stops
   a unit.

**Not observed.** A session under real memory pressure (none is generated, by rule), and a session moved in the middle of
a turn (this one was idle). Both stay open and are judged from the samples (D10) once the owner turns the option on.

## 0.5 — see `design.md` D7, «The claim window of a resume»

## 0.2 — what lives in a `leftover` cgroup today (read-only; both parts DONE)

D1 rule applied by hand with `/proc` (a process named `claude-desktop` by `exe` or `argv[0]`; role `main` for the cgroup
that holds the process without `--type=`; every other cgroup that holds a descendant of that process is `helpers`).

| Cgroup | App processes by name | Role by the D1 rule |
|---|---|---|
| `app.slice/app-<desktop id>-<live pid>.scope` | main process, utility processes | `main` |
| `app.slice/app-relaunch-<desktop id>-<epoch>.scope` | zygotes, GPU, network, renderer; all children of the live main and started after it | `helpers` |
| `app.slice/app-<desktop id>-<old pid>.scope` | none | not found by name; found by the glob |
| `app.slice/app-gnome-claude\x2ddesktop-<old pid>.scope` | none | not found by name, not by the glob |

What the two old cgroups hold:

- the old main scope: one process, the browsing tool's server (`browse serve`), whose parent is the user manager, so its
  app is gone and it was reparented. It is alive and counts as memory of nobody;
- the old dock scope: one `chrome_crashpad_handler` of the previous instance, also reparented to the user manager.

Neither holds a process named `claude-desktop`. The crash handler of the **live** instance is in the launcher scope and
is also not named `claude-desktop` and not a descendant (its parent is the user manager), so a rule that counts only
named processes would never see it as part of the app.

**Reading.**

- With the default `app_process_names` (`["claude-desktop"]`) the by-process rule finds no `leftover` today. The old main
  scope is found only by the existing glob, and it is `leftover` only if a cgroup that matches a glob and holds no
  process of the live instance counts as one. The old dock scope is found by neither.
- So the spec's scenario («an older scope holding one process that started before the live main process») is only
  reachable if the leftover rule also covers glob matches and the crash handler's name is in `app_process_names`.
  See the discrepancy list in the report of this change: D1 and the default of D12 need one sentence each.
- Orphans after an app instance are therefore common but small: two cgroups, two processes, neither a session CLI.

**PART 2 — after a real death of the app (2026-12-22, read-only).** systemd-oomd killed the app's main scope for memory
pressure (the first candidate of 69, with the highest pressure and by far the largest scan count), and the app was back
some three minutes later. The list was taken about forty-five minutes after the death, not in the minutes the app was
missing; nothing had reaped anything in between, because no session scope was recorded.

| Looked for | Found |
|---|---|
| cgroups of the dead instance (`app_cgroups()`: `leftover`) | none |
| session CLIs whose app main is gone (reparented to the user manager) | none |
| MCP servers of a session of the dead instance | none |

**Reading.** With the sessions inside the app's scope, the kill takes every CLI and MCP server with it: no orphan was left
to reap. The two orphans of part 1 came from ends of the app that were not such a kill. H2 is about a session that lives
in a scope of its own, which did not exist yet, so it stays a HYPOTHESIS until a death with `session_scopes` on. A process
that ended by itself within those forty-five minutes would not show here.
