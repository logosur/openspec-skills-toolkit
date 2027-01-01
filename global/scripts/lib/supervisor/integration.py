"""`integrate`: run one authorized command while holding the repository's integration mutex (design D7).

Shared branches and deploys are a resource of the repository, not of a subproject: two supervisors of one repository
(each with its own lock) wait for each other here, while supervisors of unrelated repositories never do. The wrapper
adds a guarantee and no permission: it does not parse the command, it never decides whether it may run, and holding the
mutex authorizes nothing (the project rules and the hard limits still decide that before it is invoked).

Who may use it is the owner of the lock of the scope, from a worktree of its scope, or the session that carries an open mission
or hosts its carrier, from the worktree of that mission. It runs with the identifier of the session, so it cannot tell a
subagent from who launched it: the hook does (`root_gate`)."""
import fcntl
import os
import signal
import subprocess
import sys
import time

from . import census, lock as lock_mod, mission_progress, missions, projects, subprojects, util


INTEGRATE_TIMEOUT_S = 3600     # the same patience as the repository-wide `flock -w 3600` deploy convention
INTEGRATE_POLL_S = 0.2
TIMED_OUT = 10                 # exit code when the mutex was not free in time (the command did not start)
WRONG_SCOPE = 2
TERM_GRACE_S = 10              # a signalled command gets this long to leave before its process group is killed
FORWARDED = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
PREFIX = 'supervisor-lock integrate:'   # every failure that comes from the wrapper (not from the command) carries it


def integration_lock_path(project):
    """The mutex file of a repository: named by its `base_key`, so every scope of one repository shares it and no
    other repository does."""
    return os.path.join(util.home(), 'integration', (project.get('base_key') or project['key']) + '.lock')


def _owns(project, session):
    with lock_mod.Store() as store:
        owner = store.read(project['key'])
    return owner is not None and owner.get('session_id') == session


def _invocation_scope_error(project, directory):
    """Why `directory` may not run a command for this scope, or '' when it may (D3 membership by directory and branch;
    without declared subprojects every directory of the repository does)."""
    if 'subproject' not in project:
        return ''
    try:
        relative, branch = subprojects._locate(project, directory)
    except ValueError as exc:
        return str(exc)
    member = subprojects.resolve_membership(subprojects.declarations(project), relative, branch, None)
    if member == project['subproject']:
        return ''
    return (f'{directory} belongs to {member or "main"}, not to {project["subproject"] or "main"}: run the command '
            f'from a worktree of your own subproject (--dir)')


def _mission_at(project, directory):
    """The open mission whose worktree holds `directory`, or None."""
    try:
        found = missions.for_worktree(project.get('base_key') or project['key'], directory)
    except missions.MissionError as exc:
        print(f'MISSION NOT READ {project["key"]}: {exc.text}', file=sys.stderr)
        return None
    return found if found and found.get('state') == missions.OPEN else None


def _carries(mission, session):
    """True when the carrier of the mission is this session, or a subagent of it: recorded, or launched and not yet seen."""
    one = missions.carrier_of(mission) or missions.pending_of(mission) or {}
    who = one.get('id') if one.get('kind') == 'session' else one.get('host')
    return bool(who) and (who == session or who in census.session_aliases(session))


def _refusal(project, session, directory):
    """None when `session` may run a command from `directory`; otherwise (the line for the log, why, exit code). It is asked
    before the wait for the mutex and again after it, so that both answers come from the same rule."""
    owns, mission = _owns(project, session), _mission_at(project, directory)
    wrong = _invocation_scope_error(project, directory) if owns else ''
    if owns and not wrong or mission and _carries(mission, session):
        return None
    if owns:
        return f'WRONG SCOPE {project["key"]}: {wrong}', f'wrong scope for {project["key"]}', WRONG_SCOPE
    if mission:
        return (f'NOT OWNER {project["key"]}', f'{session} neither owns the supervision lock of {project["key"]} nor carries '
                f'{mission["id"]}, the mission of {directory}', 5)
    try:
        key = project.get('base_key') or project['key']
        other = next(filter(None, (missions.for_session(key, one) for one in census.session_aliases(session))), None)
    except missions.MissionError:
        other = None
    if other and other.get('state') == missions.OPEN:
        return (f'WRONG SCOPE {project["key"]}: {directory} is not the worktree of {other["id"]}',
                f'the mission of {session} is integrated from its worktree, {other.get("worktree")} (--dir)', WRONG_SCOPE)
    return (f'NOT OWNER {project["key"]}', f'{session} does not own the supervision lock of {project["key"]} and carries no '
            f'open mission whose worktree is {directory}: this work needs a mission, which its supervisor opens', 5)


def _fail(message, code):
    """A failure of the wrapper itself. The numeric codes (2, 5, 10, 127) can also be the command's own, so the one
    stderr line that starts with PREFIX is what tells the two apart."""
    print(f'{PREFIX} {message}', file=sys.stderr)
    return code


def _alive(group):
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _signal_group(group, signum):
    try:
        os.killpg(group, signum)
    except (ProcessLookupError, PermissionError):
        pass


def _run_guarded(command, directory):
    """Run `command` in a process group of its own and return `(exit code, signal received or None)`.

    The mutex must never be released while the command (or anything it started in its group) is alive: a signal sent
    to the wrapper is forwarded to the whole group, the group is waited for, and only then does the caller release the
    mutex. A command that ignores the signal is killed after TERM_GRACE_S."""
    received = []
    child = []

    def handler(signum, frame):
        received.append(signum)
        if child:
            _signal_group(child[0].pid, signum)

    previous = {sig: signal.signal(sig, handler) for sig in FORWARDED}
    try:
        proc = subprocess.Popen(command, cwd=directory, start_new_session=True)
        child.append(proc)
        if received:                      # a signal that arrived between acquiring the mutex and starting the command
            _signal_group(proc.pid, received[0])
        deadline = None
        while True:
            try:
                code = proc.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if received and deadline is None:
                    deadline = time.monotonic() + TERM_GRACE_S
                if deadline is not None and time.monotonic() >= deadline:
                    _signal_group(proc.pid, signal.SIGKILL)
        if received:
            # the leader is gone; whatever it started in its group goes too before the mutex is released
            deadline = deadline or time.monotonic() + TERM_GRACE_S
            while _alive(proc.pid):
                if time.monotonic() >= deadline:
                    _signal_group(proc.pid, signal.SIGKILL)
                time.sleep(0.05)
        return code, (received[0] if received else None)
    finally:
        for sig, old in previous.items():
            signal.signal(sig, old)


def cmd_integrate(args):
    command = list(args.command or [])
    if command and command[0] == '--':
        command = command[1:]
    if not command:
        print('USAGE: supervisor-lock integrate --session ID [--dir WORKTREE] [--subproject ID] [--timeout S] -- '
              '<command> [args...]', file=sys.stderr)
        return _fail('no command given after `--`', 2)
    try:
        project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    except SystemExit as exit_:
        code = exit_.code if isinstance(exit_.code, int) else 1
        return _fail(f'the repository or the scope could not be resolved (see the line above); the command did not '
                     f'start', code)
    directory = os.path.realpath(args.dir or os.getcwd())
    refused = _refusal(project, args.session, directory)
    if refused:
        print(refused[0], file=sys.stderr)
        return _fail(f'{refused[1]}; the command did not start', refused[2])
    path = integration_lock_path(project)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    deadline = time.monotonic() + args.timeout
    with open(path, 'a+') as mutex:
        announced = False
        while True:
            try:
                fcntl.flock(mutex, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    print(f'INTEGRATE TIMEOUT {project["key"]}: another supervisor of this repository held the '
                          f'integration lock for {args.timeout:g} s; the command did not start', file=sys.stderr)
                    return _fail(f'timed out waiting for the integration lock of {project["key"]}; the command did '
                                 f'not start', TIMED_OUT)
                if not announced:
                    print(f'INTEGRATE WAIT {project["key"]}: another supervisor of this repository is integrating',
                          file=sys.stderr)
                    announced = True
                time.sleep(INTEGRATE_POLL_S)
        try:
            # the wait can be long: the lock or the mission may have changed hands meanwhile
            refused = _refusal(project, args.session, directory)
            if refused:
                print(refused[0], file=sys.stderr)
                return _fail(f'{args.session} lost its right to integrate while waiting: {refused[1]}; the command did not '
                             f'start', refused[2])
            mission = _mission_at(project, directory)
            if mission:
                mission_progress.fingerprint(mission)       # it keeps the tip of the branch, which the command may delete
            try:
                code, signum = _run_guarded(command, directory)
            except OSError as exc:
                print(f'INTEGRATE COULD NOT START {command[0]}: {exc}', file=sys.stderr)
                return _fail(f'could not start {command[0]}: {exc}', 127)
            if signum is not None:
                # the wrapper was signalled: the command's group is gone, the mutex is released just below
                _fail(f'received signal {signum}; the command was stopped', 128 + signum)
                return 128 + signum
            return 128 - code if code < 0 else code
        finally:
            fcntl.flock(mutex, fcntl.LOCK_UN)
