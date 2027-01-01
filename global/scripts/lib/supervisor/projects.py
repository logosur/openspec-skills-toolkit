"""Which project a directory belongs to: repository, workspace, names, matcher."""
import hashlib
import json
import os
import subprocess
import sys

from . import util


GIT_WAIT_S = 5


class GitSilent(Exception):
    """git did not answer in time: what was asked is not known, which is not the same as «there is none»."""


def git(args, cwd):
    try:
        out = subprocess.run(['git', '-C', cwd, *args], capture_output=True, text=True, timeout=GIT_WAIT_S)
    except subprocess.TimeoutExpired:
        raise GitSilent(f'git {args[0]} did not answer in {GIT_WAIT_S} s in {cwd}') from None
    return out.stdout.strip() if out.returncode == 0 else None


def common_dir_of(directory):
    """Absolute git common dir of a directory, or None when it is not inside a git repo."""
    if not os.path.isdir(directory):
        return None
    common = git(['rev-parse', '--path-format=absolute', '--git-common-dir'], directory)
    return os.path.realpath(common) if common else None


def is_home_or_above(directory):
    """True for $HOME and every folder that contains it (/, /home): never a workspace."""
    home_dir = os.path.realpath(os.path.expanduser('~'))
    return directory == home_dir or home_dir.startswith(directory.rstrip('/') + '/')


def workspace_marks(directory):
    """A non-git folder that groups projects: CLAUDE.md, openspec/, or a subfolder that is a git repo."""
    if os.path.exists(os.path.join(directory, 'CLAUDE.md')) or os.path.isdir(os.path.join(directory, 'openspec')):
        return True
    try:
        return any(os.path.exists(os.path.join(entry.path, '.git')) for entry in os.scandir(directory) if entry.is_dir())
    except OSError:
        return False


def resolve(directory):
    directory = os.path.realpath(directory or os.getcwd())
    common = common_dir_of(directory)
    if common:
        checkout = os.path.dirname(common) if os.path.basename(common) == '.git' else common
        name = os.path.basename(checkout)
        digest = hashlib.sha1(common.encode()).hexdigest()[:8]
        return {
            'kind': 'git',
            'key': f'{name}-{digest}',
            'name': name,
            'checkout': checkout,
            'common_dir': common,
            'registry_dir': os.path.join(checkout, '.claude', 'context', 'supervisor'),
        }
    if os.path.isdir(directory) and not is_home_or_above(directory) and workspace_marks(directory):
        name = os.path.basename(directory)
        return {
            'kind': 'workspace',
            'key': f'{name}-{hashlib.sha1(directory.encode()).hexdigest()[:8]}',
            'name': name,
            'checkout': directory,
            'common_dir': None,
            'registry_dir': os.path.join(directory, '.claude', 'context', 'supervisor'),
        }
    util.die(f'NOT A GIT REPOSITORY: {directory}')


def _registered_subproject(project, session):
    """The scope whose live record names this owner/helper, else None; consulted only with valid declarations."""
    if not session:
        return None
    from . import census, lock as lock_mod  # local: lock imports this module

    aliases = census.session_aliases(session)
    for owner in lock_mod.all_lock_files():
        if owner.get('common_dir') != project.get('common_dir') or owner.get('checkout') != project.get('checkout'):
            continue
        if any(alias in (owner.get('session_id'), owner.get('mailbox'), owner.get('closer')) for alias in aliases):
            return owner.get('subproject') or 'main'
    return None


def resolve_supervision(directory, subproject=None, session=None):
    """Resolve the repository and its selected supervision scope without changing the legacy resolve() result."""
    from . import subprojects  # local: the resolver calls back into this module's git helpers

    project = resolve(directory)
    declared = subprojects.declarations(project)
    if subproject is not None and subproject != 'main' and subproject not in declared:
        choices = ', '.join(['main', *sorted(declared)])
        util.die(f'UNKNOWN SUBPROJECT {subproject}; valid scopes: {choices}', 2)
    if not declared:
        return project
    if subproject is not None:
        selected = None if subproject == 'main' else subproject
    else:
        assigned = subprojects.read_assignment(project, session)
        registered = _registered_subproject(project, session) if assigned is None else None
        if assigned is not None:
            selected = assigned if assigned in declared and assigned != 'main' else None
        elif registered is not None:
            selected = registered if registered in declared and registered != 'main' else None
        else:
            selected = subprojects.session_subproject(project, session, directory or os.getcwd())
    scoped = dict(project, base_key=project['key'], subproject=selected)
    if selected is not None:
        scoped['key'] = f'{project["key"]}--{selected}'
        scoped['registry_dir'] = os.path.join(project['registry_dir'], selected)
    return scoped


def project_of_lock(owner):
    """The scoped project view of a lock record: its checkout and the scope the lock was taken for.

    A legacy record with no scope field is main. A scope that is no longer declared falls back to main, like any
    resolver failure (it never grants another supervisor)."""
    checkout = owner.get('checkout')
    try:
        return resolve_supervision(checkout, owner.get('subproject') or 'main')
    except SystemExit as exit_:
        if exit_.code != 2:
            raise
        return resolve_supervision(checkout, 'main')


# ---------------------------------------------------------------- subcommands

def cmd_project(args):
    project = resolve_supervision(args.dir, getattr(args, 'subproject', None), getattr(args, 'session', None))
    if args.json:
        print(json.dumps(project, indent=2, sort_keys=True))
    else:
        fields = ['kind', 'key']
        if 'subproject' in project:
            fields.extend(('base_key', 'subproject'))
        fields.extend(('name', 'checkout', 'common_dir', 'registry_dir'))
        for field in fields:
            print(f'{field}={project[field] if project[field] is not None else "-"}')
    return 0


def cmd_registry_dir(args):
    project = resolve_supervision(args.dir, getattr(args, 'subproject', None))
    os.makedirs(project['registry_dir'], exist_ok=True)
    if project['kind'] == 'workspace':
        print(f'supervisor-lock: {project["checkout"]} is a workspace (not a git repo): nothing to git-exclude',
              file=sys.stderr)
        print(project['registry_dir'])
        return 0
    probe = '.claude/context/supervisor/probe.md'
    ignored = subprocess.run(['git', '-C', project['checkout'], 'check-ignore', '-q', probe]).returncode == 0
    if not ignored:
        exclude = os.path.join(project['common_dir'], 'info', 'exclude')
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        line = '/.claude/context/supervisor/'
        existing = open(exclude).read() if os.path.exists(exclude) else ''
        if line not in existing.splitlines():
            with open(exclude, 'a') as fh:
                fh.write(('' if not existing or existing.endswith('\n') else '\n') + line + '\n')
            print(f'supervisor-lock: added {line} to {exclude}', file=sys.stderr)
    print(project['registry_dir'])
    return 0


def project_names(project):
    """Project name plus the folder names of all its worktrees: what heavy-job slot lines mention."""
    names = {project['name']}
    repos = [project['checkout']]
    if project['kind'] == 'workspace':
        try:
            repos = [e.path for e in os.scandir(project['checkout']) if e.is_dir() and os.path.exists(os.path.join(e.path, '.git'))]
        except OSError:
            repos = []
        names.update(os.path.basename(path) for path in repos)
    for repo in repos:
        listing = git(['worktree', 'list', '--porcelain'], repo) or ''
        names.update(os.path.basename(line[9:].rstrip('/')) for line in listing.splitlines() if line.startswith('worktree '))
    return {n for n in names if n}


def project_dir_matcher(project):
    """cwd -> True when it is the project's checkout, one of its worktrees or a folder inside them."""
    cache = {}
    root = project['checkout']

    def inside(path):
        return path == root or path.startswith(root + '/')

    def match(cwd):
        if not isinstance(cwd, str) or not cwd:
            return False
        real = os.path.realpath(cwd)
        if inside(real):
            return True
        if real not in cache:
            cache[real] = common_dir_of(real) if os.path.isdir(real) else None
        common = cache[real]
        if not common:
            return False
        return inside(common) if project.get('kind') == 'workspace' else common == project.get('common_dir')
    return match
