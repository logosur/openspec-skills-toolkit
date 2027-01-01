import atexit
import os
import shutil
import subprocess
import tempfile

# Tests never create real systemd user units: heavy-job's own-scope launcher (`run`/`hold` in a transient user scope)
# stays off in every subprocess a test starts, here and in the cloud, unless a test turns it on with a fake systemd-run.
os.environ.setdefault('HEAVY_JOB_SCOPE_LAUNCHER', 'none')
# Nor do they read the machine's memory pressure or cgroups for heavy-job's admission: a missing file means "no reading"
# (the rule does not hold anything back) unless a test points these at its own synthetic files.
os.environ.setdefault('HEAVY_JOB_USER_PRESSURE', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'memory.pressure'))
os.environ.setdefault('HEAVY_JOB_CGROUP_ROOT', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'cgroup'))
# Nor does what a test sees depend on the machine that runs it: closing sessions are off on a low-performance machine
# (lib/helper_policy.py), so the measures are those of a big one unless a test sets others.
os.environ.setdefault('TOOLKIT_MACHINE_RAM_GIB', '64')
os.environ.setdefault('TOOLKIT_MACHINE_THREADS', '32')
# Nor does `supervisor-lock revive` ask the machine's heavy-job for its memory verdict: the gate is off unless a test
# points SUPERVISOR_MEMORY_GATE at a fake heavy-job.
os.environ.setdefault('SUPERVISOR_MEMORY_GATE', 'off')
# Nor does any supervision code ask the machine's heavy-job for a cold-wake grant: the budget is off unless a test points
# SUPERVISOR_WAKE_BUDGET at a fake heavy-job.
os.environ.setdefault('SUPERVISOR_WAKE_BUDGET', 'off')
# Nor does any supervision code ask the machine's resume-approval whether a stopped session may be woken: it is off unless
# a test points SUPERVISOR_RESUME_APPROVAL at the real script with its own state directory.
os.environ.setdefault('SUPERVISOR_RESUME_APPROVAL', 'off')
# And no test may change a real unit's oomd preference: `heavy-job oom-avoid` talks to a systemctl that does not exist
# unless the test brings a fake one.
os.environ.setdefault('HEAVY_JOB_SYSTEMCTL', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'systemctl'))
# No test starts, stops or asks for a unit of the real user manager through any other code either: the `systemd-run` and the
# `systemctl` found first do nothing (a timer that outlives its test runs the code under test hours later, on the real state).
_UNITS_DIR = tempfile.mkdtemp(prefix='no-real-units-')
atexit.register(shutil.rmtree, _UNITS_DIR, True)
for _name, _code in (('systemd-run', 0), ('systemctl', 1), ('notify-send', 0)):
    with open(os.path.join(_UNITS_DIR, _name), 'w') as _fh:
        _fh.write(f'#!/bin/sh\nexit {_code}\n')
    os.chmod(os.path.join(_UNITS_DIR, _name), 0o755)
os.environ['PATH'] = _UNITS_DIR + os.pathsep + os.environ.get('PATH', os.defpath)
# No test shows anything on the desktop of who runs it. A PATH is not enough: some commands put /usr/bin first and know where
# the session bus is. So there is no bus and no display, also for a process that a test starts with an environment of its own;
# a test that wants a bus says so.
NO_DESKTOP = {'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + os.path.join(os.sep, 'nonexistent', 'no-desktop-in-tests'),
              'DISPLAY': '', 'WAYLAND_DISPLAY': ''}
os.environ.update(NO_DESKTOP)
_TEMPORARY = os.path.join(os.path.realpath(tempfile.gettempdir()), '')   # read now: a test may move `tempfile.tempdir`
_popen = subprocess.Popen.__init__


def _stand_in(args):
    """True for a program a test wrote in the temporary directory and starts directly: it reaches nothing of the machine, and
    what it records has to be exactly the environment the code under test gave it."""
    if not isinstance(args, (list, tuple)) or not args:
        return False
    program = os.fsdecode(args[0])
    return os.path.isabs(program) and os.path.realpath(program).startswith(_TEMPORARY)


def _without_desktop(self, args, *rest, **options):
    if options.get('env') is not None and not _stand_in(args):
        options['env'] = {**NO_DESKTOP, **options['env']}
    _popen(self, args, *rest, **options)


subprocess.Popen.__init__ = _without_desktop
# And no `--detach` starts a real `systemd --user` unit: the detached runner uses plain setsid unless a test says otherwise.
os.environ.setdefault('HEAVY_JOB_DETACH_LAUNCHER', 'setsid')
# No test appends to the machine's real heavy-job history ledger: it points into a throw-away directory that goes away with
# the test process; and none reads the real user journal: the journal file is a path that does not exist, which `report`
# treats as "journal unreadable" unless a test writes its own fake journal there.
_HISTORY_DIR = tempfile.mkdtemp(prefix='heavy-job-history-')
atexit.register(shutil.rmtree, _HISTORY_DIR, True)
os.environ.setdefault('HEAVY_JOB_HISTORY', os.path.join(_HISTORY_DIR, 'history.jsonl'))
os.environ.setdefault('HEAVY_JOB_JOURNAL_FILE', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'journal'))
# Nor does heavy-job's I/O pressure or free-disk admission read the machine's /proc/pressure/io or its disks: a missing
# file means "no reading" (the rule does not hold anything back) unless a test points these at its own synthetic files.
os.environ.setdefault('HEAVY_JOB_IO_PRESSURE', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'io.pressure'))
os.environ.setdefault('HEAVY_JOB_CPU_PRESSURE', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'cpu.pressure'))
os.environ.setdefault('HEAVY_JOB_DISK_FAKE', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'disk.json'))
# Nor does `heavy-job sample` read the machine's user journal for oomd kills: the journalctl it runs does not exist
# unless a test brings a fake one (`HEAVY_JOB_JOURNALCTL`), which leaves the sample's `oomd_kills` out.
os.environ.setdefault('HEAVY_JOB_JOURNALCTL', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'journalctl'))
# Nor does `heavy-job session-scope` ask the machine's user manager to adopt a process: the busctl it runs does not exist
# unless a test brings a fake one (`HEAVY_JOB_BUSCTL`), so no session of the real app can be moved by a test.
os.environ.setdefault('HEAVY_JOB_BUSCTL', os.path.join(os.sep, 'nonexistent', 'heavy-job-tests', 'busctl'))
# Nor does any piece reach the developer's desktop: without its service `notice` sends a decision with the real
# `notify-send`, by absolute path, so a fake one in PATH would not stop it. It does not exist unless a test brings one.
os.environ.setdefault('NOTICES_NOTIFY_SEND', os.path.join(os.sep, 'nonexistent', 'notice-tests', 'notify-send'))
# What a piece posts or resolves in a test goes to a throw-away store, never to the one the developer's desktop shows.
_NOTICES_DIR = tempfile.mkdtemp(prefix='notices-')
atexit.register(shutil.rmtree, _NOTICES_DIR, True)
os.environ.setdefault('NOTICES_HOME', os.path.join(_NOTICES_DIR, 'notices'))
