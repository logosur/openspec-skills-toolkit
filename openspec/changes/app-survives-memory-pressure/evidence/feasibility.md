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
