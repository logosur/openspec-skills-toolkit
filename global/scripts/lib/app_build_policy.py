"""Policy for local app builds, shared by heavy-job-gate and heavy-job: apps are built in the cloud, never here.

Whether a project may still build locally is decided by the cloud-tests config piece: `excluded_names`,
`excluded_owners` and `excluded_paths` (real paths; a project whose git top level, or whose main checkout, is one
of them or inside one). What to tell a session that is refused comes from the project's own recipe
(`.claude/cloud-tests.json`, section `builds`).

Pure helpers over files; no state. Callers fail open: an error here must never stop a command.
"""
import json
import os
import re

BUILD_EXIT = 77
RECIPE = os.path.join('.claude', 'cloud-tests.json')
DEFAULTS = {'excluded_names': [], 'excluded_owners': [], 'excluded_paths': []}
CLOUD_TESTS = '~/.claude/scripts/cloud-tests'
SLUG_RE = re.compile(r'(?:git@github(?:\.com|-[\w.-]+):|ssh://git@github\.com/|https://github\.com/)([\w.-]+)/'
                     r'([\w.-]+?)(?:\.git)?/?$')


def config():
    """The cloud-tests config piece, checked (a wrong value keeps the default); never raises."""
    try:
        from toolkit_config import load_checked
        return load_checked('cloud-tests', dict(DEFAULTS, runner_session_title='x'))
    except Exception:
        return dict(DEFAULTS)


def checkout_of(cwd):
    """(git top level of cwd, main checkout it belongs to); both equal to cwd's real path outside a repository."""
    start = os.path.realpath(cwd or os.getcwd())
    cursor = start
    top = None
    for _ in range(40):
        if os.path.exists(os.path.join(cursor, '.git')):
            top = cursor
            break
        parent = os.path.dirname(cursor)
        if parent == cursor:
            break
        cursor = parent
    if top is None:
        return start, start
    main = top
    git = os.path.join(top, '.git')
    if os.path.isfile(git):                       # a linked worktree: .git is `gitdir: <main>/.git/worktrees/<n>`
        try:
            with open(git) as handle:
                text = handle.read().strip()
            if text.startswith('gitdir:'):
                gitdir = os.path.realpath(os.path.join(top, text[len('gitdir:'):].strip()))
                common = os.path.join(gitdir, 'commondir')
                if os.path.isfile(common):
                    with open(common) as handle:
                        gitdir = os.path.realpath(os.path.join(gitdir, handle.read().strip()))
                if os.path.basename(gitdir) == '.git':
                    main = os.path.dirname(gitdir)
        except OSError:
            pass
    return top, main


def origin_slug(main):
    """owner/name of the origin remote of the checkout, read from .git/config, or None."""
    try:
        with open(os.path.join(main, '.git', 'config')) as handle:
            text = handle.read()
    except OSError:
        return None
    match = re.search(r'\[remote "origin"\][^\[]*?\burl\s*=\s*(\S+)', text)
    slug = SLUG_RE.match(match.group(1)) if match else None
    return f'{slug.group(1)}/{slug.group(2)}' if slug else None


def _inside(path, base):
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)


def excluded(cwd, cfg=None):
    """True when the project of `cwd` is excluded from the cloud, so it may build apps locally."""
    cfg = cfg if cfg is not None else config()
    top, main = checkout_of(cwd)
    slug = origin_slug(main) or ''
    names = {os.path.basename(main).lower(), os.path.basename(top).lower(), slug.split('/')[-1].lower()} - {''}
    owner = slug.split('/')[0].lower()
    if names & {n.strip().lower() for n in cfg.get('excluded_names') or []}:
        return True
    if owner and owner in {o.strip().lower() for o in cfg.get('excluded_owners') or []}:
        return True
    for entry in cfg.get('excluded_paths') or []:
        base = os.path.realpath(os.path.expanduser(entry))
        if _inside(top, base) or _inside(main, base):
            return True
    return False


def builds_of(cwd):
    """{target: spec} the project's cloud recipe declares under `builds` (working tree, then the main checkout)."""
    top, main = checkout_of(cwd)
    for base in dict.fromkeys((top, main)):
        try:
            with open(os.path.join(base, RECIPE)) as handle:
                builds = (json.load(handle) or {}).get('builds')
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(builds, dict):
            return {k: v for k, v in builds.items() if isinstance(v, dict)}
    return {}


def refusal(cwd, why):
    """The text for a session whose local app build is refused: how to get the build from the cloud, or to park."""
    head = ('Las apps no se compilan en este equipo, ni con heavy-job: se compilan en la nube '
            '(~/.claude/rules/trabajos-pesados.md). Aquí: %s. ' % why)
    builds = builds_of(cwd)
    if builds:
        targets = ', '.join(sorted(builds))
        return (head + 'Este proyecto declara su compilación en la nube (workflow de GitHub Actions; destinos: %s). '
                'Pídela con: %s build <destino>; espera con: %s build-wait <id> (en segundo plano); baja el '
                'resultado con: %s build-fetch <id> --target <destino>. La firma, si hace falta, se hace en local '
                'sobre el fichero descargado.' % ((targets,) + (CLOUD_TESTS,) * 3))
    return (head + 'Este proyecto todavía no declara una compilación en la nube (falta la sección "builds" de '
            '.claude/cloud-tests.json y su workflow). No compiles en local: aparca ese paso, sigue con lo demás y '
            'avisa a la supervisora del proyecto de que necesita un workflow de compilación en la nube.')
