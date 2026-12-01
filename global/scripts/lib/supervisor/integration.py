"""`integrate`: run one authorized command while holding the repository's integration mutex (design D7).

Shared branches and deploys are a resource of the repository, not of a subproject: two supervisors of one repository
(each with its own lock) wait for each other here, while supervisors of unrelated repositories never do. The wrapper
adds a guarantee and no permission: it does not parse the command, it never decides whether it may run, and holding the
mutex authorizes nothing (the project rules and the hard limits still decide that before it is invoked)."""
import fcntl
import os
import subprocess
import sys
import time

from . import lock as lock_mod, projects, subprojects, util


INTEGRATE_TIMEOUT_S = 3600     # the same patience as the repository-wide `flock -w 3600` deploy convention
INTEGRATE_POLL_S = 0.2
TIMED_OUT = 10                 # exit code when the mutex was not free in time (the command did not start)
WRONG_SCOPE = 2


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


def cmd_integrate(args):
    command = list(args.command or [])
    if command and command[0] == '--':
        command = command[1:]
    if not command:
        print('USAGE: supervisor-lock integrate --session ID [--dir WORKTREE] [--subproject ID] [--timeout S] -- '
              '<command> [args...]', file=sys.stderr)
        return 2
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    directory = os.path.realpath(args.dir or os.getcwd())
    if not _owns(project, args.session):
        return lock_mod.not_owner(project['key'])
    wrong = _invocation_scope_error(project, directory)
    if wrong:
        print(f'WRONG SCOPE {project["key"]}: {wrong}', file=sys.stderr)
        return WRONG_SCOPE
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
                    return TIMED_OUT
                if not announced:
                    print(f'INTEGRATE WAIT {project["key"]}: another supervisor of this repository is integrating',
                          file=sys.stderr)
                    announced = True
                time.sleep(INTEGRATE_POLL_S)
        try:
            # the wait can be long: the lock may have changed hands meanwhile
            if not _owns(project, args.session):
                return lock_mod.not_owner(project['key'])
            try:
                code = subprocess.run(command, cwd=directory).returncode
            except OSError as exc:
                print(f'INTEGRATE COULD NOT START {command[0]}: {exc}', file=sys.stderr)
                return 127
            return 128 - code if code < 0 else code
        finally:
            fcntl.flock(mutex, fcntl.LOCK_UN)
