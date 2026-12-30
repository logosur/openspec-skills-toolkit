"""The skills every session of a supervised project has to load, and the control that makes it load them.

Why: a session under a supervisor is governed by the supervision skill, whoever opened it. A rule that only says so
reaches nobody: the session does not know that it has a supervisor. So this module detects it, tells it, and holds every
tool that acts until the skills of its role are loaded; reading, loading, asking and stopping are never held.
A skill counts under its exact name, and only once its call is seen to have succeeded. What cannot be read (the note of
what was asked, a lock file of the project) holds: the way out is always to load the skill.

Who is held, and for what:
  a work session     the role `supervised` of session_roles, or an app record that hangs from the owner of a supervising
                     lock, whatever its folder: every skill of the list
  a helper session   questions, closing and reports: only the supervision skill, with the reference of its own role
  without a lock     a project where a session loaded one of the skills counts under that one for 24 hours after the last
                     message or acting tool call of that session: its other sessions are asked for the active one
                     (`skill_without_lock: false` turns this off)
A session is held only for what a message of it was asked: a project that starts to count in the middle of a turn holds
it from the next one. With no record of any message, or one that does not read, it is held.
Never held: the lock owner; the usage role, which only gets one line at its start; a session nobody supervises; a
subagent's call (the payload has `agent_id`); a headless run (`headless`); a project in provider-fallback mode.

The list is config `supervision.supervised_session_skills`, minus the names that a session cannot start here (not
installed, or only for a person): those hold nobody, and the start of a work session and the census say which and why.
An empty list turns the control off. The question dialog is never held: a questions session can always open one, and an
open one is never touched.

Evidence: <supervisor home>/child-skills/<CLI session id>/
  skill.<name>   that skill was started here (the Skill tool once it succeeded, or `/<name>` typed). One file per skill:
                 two calls of the same message run two hooks at once, and a shared file would lose one of them.
  scanned        epoch of the last look at the transcript for loads older than this control (`_seed`)
  pass.json      the last verdict that let the session through, so most calls end after reading one small file
  told           the skills its last message required of it (a JSON list)
  project        the project its loads count for, so that each of its messages renews them
`/clear` empties it; a compaction keeps it.
And <supervisor home>/skill-projects/<project>/<skill>~<CLI session id>: that skill is active in that project; the time
of the file is the last message or acting call of that session. `/clear` leaves it: the project had the skill.

Callers: hooks/supervised-skills-gate (PreToolUse, PostToolUse of Skill, UserPromptSubmit), hook.py (SessionStart, Stop) and census.py (the
SINSKILL mark). The hook runs before the tools of every session of the machine: nothing but the standard library and
`util` is imported until a session has to be judged, and every entry point fails open.
"""
import functools
import hashlib
import json
import os
import re
import shutil
import sys
import time
import traceback
from collections import namedtuple

from . import util

# The list is turned round (SE1): what only reads or is needed to load, to ask or to stop is written down and short, and
# every other tool, also one nobody listed, waits for the skill. The matcher of hooks.supervision.json names the same;
# connector tools reach the hook and are told apart here.
NEVER_HELD = frozenset({
    # reading
    'Read', 'Grep', 'Glob', 'LS', 'LSP', 'NotebookRead', 'WebFetch', 'WebSearch', 'BashOutput', 'TaskOutput',
    'ListMcpResourcesTool', 'ReadMcpResourceTool', 'ListPlugins', 'ListSkills', 'SearchPlugins', 'SearchSkills',
    # loading, asking, plan mode, the to-do list, stopping its own
    # Leaving a parent is not here: a child that detaches itself is nobody's, so it loads the skill first
    'Skill', 'ToolSearch', 'AskUserQuestion', 'EnterPlanMode', 'ExitPlanMode',
    'TodoWrite', 'TaskCreate', 'TaskGet', 'TaskList', 'TaskUpdate', 'TaskStop', 'KillShell', 'KillBash'})
# A connector tool reads when its own name begins with a verb of reading and every other word of it is one of these: what
# a name says is allowed, never what it may not say, so a verb nobody thought of holds it, and so does a second action
# joined with «and» or «or».
READ_VERBS = frozenset('get list read search find status'.split())
READ_WORDS = READ_VERBS | frozenset('''all api app architecture artifact artifacts asset assets browsers calendar calendars
    capabilities code comment comments connected connector connectors console content context declaration doc docs draft
    drafts endpoint event events file files graph group groups label labels layout me message messages metadata navigation
    network order orders outline page permissions profile profiles project projects recent registry requests run runs
    schema scheduled section sections session sessions settings shared snippet storage tab tabs targets task tasks terminal
    text thread threads transcript transcripts type types usage widget window mcp'''.split())
_CONNECTOR_SHAPE = re.compile(r'[A-Za-z0-9_-]+')
_NAME_WORD = re.compile(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+')
TERMINAL_TOOL = re.compile(r'mcp__.+__run_in_terminal')
NO_SKILLS_ENV = 'SUPERVISOR_SELFTEST_NO_SKILLS'   # the self-test switches this control off, as with the titles gate
MARK = 'SINSKILL'
SUPERVISION_SKILL = 'supervisa-sesiones'
REFERENCES = f'~/.claude/skills/{SUPERVISION_SKILL}/reference'
ROLE_REFERENCE = 'sesion-supervisada.md'
RENEW_EVERY_S = 600        # an acting call renews what its session brought to its project, at most this often
LOADED_TTL_S = 3600        # a session that loaded them is judged again after this (the config may ask for another one)
ROLE_TTL_S = 300           # one let through because of its role may change it: shorter, and only for the same locks
KEEP_S = 90 * 86400        # evidence of a session untouched for this long is removed
SEED_BUDGET_S = 2.0        # reading a transcript inside a hook
CENSUS_BUDGET_S = 5.0      # reading the transcripts of a whole project for the census
_SESSION_ID = re.compile(r'[A-Za-z0-9][\w.-]{0,127}')
_SKILL_NAME = re.compile(r'[A-Za-z0-9][\w.:-]{0,79}')
_TYPED = re.compile(r'\s*/([\w.-]+(?::[\w.-]+)*)(?=\s|$)')
_PERSON_ONLY = re.compile(r'^disable-model-invocation:\s*["\']?true\b', re.M | re.I)

# the helper sessions of a supervision: how each one is named to itself, the reference of the skill that governs it, and
# what loading the skill must not disturb
HELPERS = {
    'questions': ('la sesión de preguntas', 'f5-decisiones.md',
                  'No cierres ni repitas por esto un diálogo abierto, y si el desarrollador ya ha contestado, anota su '
                  'respuesta en cuanto la hayas cargado.'),
    'closer': ('la sesión de cierre', 'f4b-cierre-de-sesiones.md', 'Tu encargo no cambia.'),
    'reports': ('la sesión de informes', 'informes.md',
                'Si este turno es de un informe, tu mensaje final sigue siendo exactamente su texto: escríbelo entero, o '
                'repítelo si ya lo habías escrito, después de cargarla.'),
    'usage': ('la subsupervisión de consumo', 'subsupervision-consumo.md', '')}
HELD_HELPERS = ('questions', 'closer', 'reports')

# role: 'work' (under a lock), 'skill' (no lock: `active` are the skills of the project), a key of HELPERS, or None for a
# session not concerned
Verdict = namedtuple('Verdict', 'role lock active', defaults=((),))
EXEMPT = Verdict(None, None)


def _fails_open(default):
    """An entry point that never raises: the error goes to hook-errors.log and the caller gets `default`."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception:
                try:
                    util.hook_log('hook-errors.log', f'child-skills {fn.__name__}\n' + traceback.format_exc().rstrip())
                except Exception:
                    pass
                return default
        return run
    return wrap


# ---------------------------------------------------------------- the evidence of a session

def _root():
    return os.path.join(util.home(), 'child-skills')


def _folder(session):
    """The evidence folder of a CLI session id, or None for an id that is not safe as a folder name."""
    ok = isinstance(session, str) and _SESSION_ID.fullmatch(session)
    return os.path.join(_root(), session) if ok else None


def skill_name(name):
    """The exact name of a skill (`plugin:name` stays whole; `/name` is `name`), or None when it is not a skill name."""
    if not isinstance(name, str):
        return None
    exact = name.strip().lstrip('/')
    return exact if _SKILL_NAME.fullmatch(exact) else None


def typed_skill(prompt):
    """The skill a typed prompt starts (`/name …`), or None."""
    found = _TYPED.match(prompt) if isinstance(prompt, str) else None
    return skill_name(found.group(1)) if found else None


def _open_folder(session):
    """The evidence folder, created when missing (and then the old ones of other sessions go)."""
    folder = _folder(session)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
        _prune()
    return folder


def _prune():
    limit = time.time() - KEEP_S
    for entry in os.scandir(_root()):
        try:
            if entry.is_dir(follow_symlinks=False) and entry.stat(follow_symlinks=False).st_mtime < limit:
                shutil.rmtree(entry.path, ignore_errors=True)
        except OSError:
            continue


def record(session, name):
    """Note that `session` started the skill `name`."""
    bare, folder = skill_name(name), _open_folder(session)
    if bare and folder:
        with open(os.path.join(folder, 'skill.' + bare), 'w') as fh:
            fh.write(util.now_iso() + '\n')


def loaded(session):
    """The names of the skills `session` is known to have started."""
    folder = _folder(session)
    try:
        return {name[len('skill.'):] for name in os.listdir(folder) if name.startswith('skill.')} if folder else set()
    except OSError:
        return set()


@_fails_open(None)
def reset(session):
    """A cleared session starts from nothing: no skill loaded, and what its transcript says from before does not count."""
    folder = _open_folder(session)
    if not folder:
        return
    for name in os.listdir(folder):
        if name.startswith('skill.') or name in ('pass.json', 'told', 'project'):
            os.unlink(os.path.join(folder, name))
    _stamp(folder, time.time())


def _stamp(folder, when):
    with open(os.path.join(folder, 'scanned'), 'w') as fh:
        fh.write(f'{when}\n')


def _scanned(folder):
    try:
        with open(os.path.join(folder, 'scanned')) as fh:
            return float(fh.read())
    except (OSError, ValueError):
        return None


def _seed(session, path, names, budget_s, again=False):
    """Look in the transcript for loads this control did not see (the session is older than it). A hook looks once, and
    notes it before reading, so a slow transcript is not read on every call; the census (`again`) reads what was written
    since the last look. A load of the supervision skill older than its supervised role does not count: that session
    never got the role. True when the transcript was read whole."""
    folder = _open_folder(session)
    if not folder or not isinstance(path, str) or not path:
        return False
    before = _scanned(folder)
    if before is not None and not again:
        return True
    from . import transcripts
    now = time.time()
    if not again:
        _stamp(folder, now)
    try:
        found = transcripts.skill_loads_after(path, names, before or 0, budget_s)
    except (OSError, TimeoutError):
        return False
    for name, when in found.items():
        if name != SUPERVISION_SKILL or when > util.file_mtime(os.path.expanduser(f'{REFERENCES}/{ROLE_REFERENCE}')):
            record(session, name)
    _stamp(folder, now)
    return True


# ---------------------------------------------------------------- the evidence of a project (no lock needed)

def _projects_root():
    return os.path.join(util.home(), 'skill-projects')


def _any_project():
    try:
        return bool(os.listdir(_projects_root()))
    except OSError:
        return False


def _project_key(folder):
    """The same for a repository and its worktrees; a folder that groups projects too; else None."""
    from . import projects
    if not isinstance(folder, str) or not os.path.isdir(folder):
        return None
    folder = os.path.realpath(folder)
    found = projects.common_dir_of(folder)
    if not found and not projects.is_home_or_above(folder) and projects.workspace_marks(folder):
        found = folder
    return hashlib.sha1(found.encode()).hexdigest()[:16] if found else None


def _active_for():
    from .lock import STALE_LOCK_SUPERVISED_S   # as long as a lock without beats still counts
    return STALE_LOCK_SUPERVISED_S


def _count(key, session, names):
    folder = os.path.join(_projects_root(), key)
    os.makedirs(folder, exist_ok=True)
    for name in names:
        path = os.path.join(folder, f'{name}~{session}')
        with open(path, 'a'):
            os.utime(path)


def _forget_old_projects():
    limit = time.time() - _active_for()
    for folder in os.scandir(_projects_root()):
        try:
            for entry in os.scandir(folder.path):
                if entry.stat().st_mtime < limit:
                    os.unlink(entry.path)
            os.rmdir(folder.path)            # only an empty one goes
        except OSError:
            continue


def _note_load(session, cwd, name):
    """A skill that `session` started: its own evidence, and the project's when it is one of the required ones. A run
    nobody talks to and the usage session do not make a project count."""
    bare = skill_name(name)
    if not bare or not _folder(session):
        return
    from . import settings
    counts = bare in filter(None, map(skill_name, settings.SUPERVISED_SESSION_SKILLS)) and not headless()
    if counts or lock_names():
        record(session, bare)
    if not counts:
        return
    from . import usage_role
    row = _row(session, cwd)
    key = None if row['entrypoint'].startswith('sdk') or usage_role.is_usage_row(row) else _project_key(row['cwd'])
    if key:
        _count(key, session, [bare])
        with open(os.path.join(_folder(session), 'project'), 'w') as fh:
            fh.write(key)
        _forget_old_projects()


@_fails_open(None)                        # a damaged note of the project must not stop the message being judged
def _renew(session, cwd):
    """A message of a session that brought a skill to its project: the project counts for 24 hours from now."""
    folder = _folder(session)
    if not folder or not os.path.isfile(os.path.join(folder, 'project')):
        return
    with open(os.path.join(folder, 'project')) as fh:
        key = fh.read().strip()
    if not re.fullmatch(r'[0-9a-f]{16}', key):
        raise ValueError(f'{session}/project does not name a project')
    names = loaded(session) & set(required(cwd))
    if names:
        _count(key, session, names)


@_fails_open(None)
def _renew_by_work(session, cwd):
    """An acting call of a session that brought a skill to its project: the 24 hours run from its work, not only from
    its messages."""
    folder = _folder(session)
    key = folder and os.path.join(folder, 'project')
    if not key or not os.path.isfile(key):
        return
    with open(key) as fh:
        entries = os.path.join(_projects_root(), os.path.basename(fh.read().strip()))
    limit = time.time() - RENEW_EVERY_S
    if any(util.file_mtime(os.path.join(entries, f'{name}~{session}')) < limit for name in loaded(session)):
        _renew(session, cwd)


def active_in(folder):
    """The skills that some session of the project of `folder` loaded and worked or had a message in the last 24 hours."""
    if not _any_project():
        return set()
    from . import settings
    if not settings.project_get('supervision', 'skill_without_lock', folder, settings.SKILL_WITHOUT_LOCK):
        return set()
    key, limit = _project_key(folder), time.time() - _active_for()
    try:
        entries = list(os.scandir(os.path.join(_projects_root(), key))) if key else []
    except OSError:
        return set()
    return {entry.name.split('~', 1)[0] for entry in entries if entry.stat().st_mtime >= limit}


@_fails_open(False)
def project_counts(cwd):
    """True when the project of `cwd` is under one of the skills although no lock supervises it."""
    return bool(active_in(cwd))


def _told(session):
    """What the last message of `session` required of it, or None when there is no record that reads."""
    path = os.path.join(_folder(session), 'told')
    try:
        with open(path) as fh:
            found = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        found = None
    if not isinstance(found, list):
        util.hook_log('hook-errors.log', f'child-skills _told {path} does not read: the session is held')
        return None
    return found


def _tell(session, names):
    """A new message: what it requires now is what the turn may be held for, and an earlier pass says nothing."""
    folder = _open_folder(session)
    util.write_json_atomic(os.path.join(folder, 'told'), sorted(names))
    path = os.path.join(folder, 'pass.json')
    if os.path.exists(path):
        os.unlink(path)


# ---------------------------------------------------------------- the fast path

def lock_names():
    """The lock files there are now (their names only: nothing is opened)."""
    try:
        return sorted(n for n in os.listdir(os.path.join(util.home(), 'locks')) if n.endswith('.json'))
    except OSError:
        return []


def _passes(session, names):
    """True while the last verdict that let `session` through still stands."""
    seen = util.read_json(os.path.join(_folder(session), 'pass.json'))
    if not isinstance(seen, dict) or (util.num(seen.get('until')) or 0) <= time.time():
        return False
    return seen.get('kind') == 'loaded' or seen.get('locks') == names


def _remember(session, kind, names):
    """`loaded`: it has every skill of the list. `role`: what it is asks for nothing more."""
    folder = _open_folder(session)
    ttl = LOADED_TTL_S if kind == 'loaded' else ROLE_TTL_S
    util.write_json_atomic(os.path.join(folder, 'pass.json'), {'kind': kind, 'until': time.time() + ttl, 'locks': names})


def headless():
    """True in a run nobody talks to (`claude -p`, a routine, a reserve run). The entrypoint says so, except in a run
    started from the shell of another session, which inherits that session's entrypoint: its own arguments do."""
    if (os.environ.get('CLAUDE_CODE_ENTRYPOINT') or '').startswith('sdk'):
        return True
    pid = os.environ.get('CLAUDE_PID') or ''
    if not pid.isdigit():
        return False
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as fh:
            return not {b'-p', b'--print'}.isdisjoint(fh.read().split(b'\0'))
    except OSError:
        return False


# ---------------------------------------------------------------- who is held, and for what

def connector_reads(tool):
    """True for a connector tool that only reads. A shape that cannot be told apart acts."""
    parts = tool.split('__')
    if parts[0] != 'mcp' or len(parts) < 3 or not _CONNECTOR_SHAPE.fullmatch(parts[-1]):
        return False
    words = [word.lower() for word in _NAME_WORD.findall(parts[-1])]
    return bool(words) and words[0] in READ_VERBS and READ_WORDS.issuperset(words)


def holds(tool):
    """True for a tool that waits for the skills of a session that lacks them."""
    return isinstance(tool, str) and tool not in NEVER_HELD and not connector_reads(tool)


def required(cwd=None):
    """The skills of the list that a session working in `cwd` can load."""
    return [name for name, reason in _listed(cwd) if not reason]


def _listed(cwd):
    """[(name, why a session in `cwd` cannot load it, or '')] of the configured list."""
    from . import settings
    if os.environ.get(NO_SKILLS_ENV):
        return []
    names = dict.fromkeys(filter(None, map(skill_name, settings.SUPERVISED_SESSION_SKILLS)))
    folders = _claude_folders(cwd) if names else []
    return [(name, _unloadable(name, folders)) for name in names]


def _claude_folders(cwd):
    """Where a session in `cwd` finds skills and commands: its person's folder and those of its checkout."""
    found, folder = [os.path.expanduser('~/.claude')], os.path.abspath(cwd) if isinstance(cwd, str) and cwd else None
    inside = []
    while folder and folder != os.path.dirname(folder):
        inside.append(os.path.join(folder, '.claude'))
        if os.path.exists(os.path.join(folder, '.git')):
            return found + inside
        folder = os.path.dirname(folder)
    return found


def _unloadable(name, folders):
    """Why no session can start `name` by itself, or ''. A skill only a person can start does not hide a command of the
    same name; held for one that cannot be started, a session would never get out."""
    files = [os.path.join(folder, *parts) for folder in folders
             for parts in (('skills', name, 'SKILL.md'), ('commands', name + '.md'))]
    seen = False
    for path in files:
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                text = fh.read(8192)
        except OSError:
            continue
        seen = True
        if not _PERSON_ONLY.search(text.split('\n---', 1)[0] if text.startswith('---') else ''):
            return ''
    return ('solo la puede iniciar una persona (`disable-model-invocation`)' if seen else
            'no está instalada, ni como skill ni como comando')


def unloadable_text(cwd):
    """The line that names the required skills no session can load in `cwd`, or ''."""
    lacking = [f'`{name}`: {reason}' for name, reason in _listed(cwd) if reason]
    return (f'Skills exigidas a las sesiones supervisadas que aquí no se pueden cargar, y por eso no se exigen: '
            f'{"; ".join(lacking)}. Se corrige instalándolas o quitándolas de `supervised_session_skills`.') if lacking else ''


def _needed(role, skills, active=()):
    """Those of `skills` that a session of this role has to load."""
    if role == 'work':
        return list(skills)
    if role == 'skill':
        return [name for name in skills if name in active]
    return [name for name in skills if name == SUPERVISION_SKILL] if role in HELD_HELPERS else []


def _row(session, cwd):
    """What the records say of a CLI session, as a census row plus its folder and its app record. The folder is the one
    the session was opened in: the `cwd` of a payload follows every `cd`. A folder that is gone (a removed worktree) has
    no role, so the first one that still exists counts, down to the checkout the session started from (`originCwd`)."""
    from . import census, session_roles
    app = session_roles.app_record_of_cli(session) or {}
    cli = {}
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if rec.get('sessionId') == session and (util.num(rec.get('updatedAt')) or 0) >= (util.num(cli.get('updatedAt')) or 0):
            cli = rec
    folders = (cli.get('cwd'), app.get('cwd'), cwd, app.get('originCwd'))
    folder = next((f for f in folders if isinstance(f, str) and os.path.isdir(f)), cwd)
    return {'id': cli.get('hostSessionId') or app.get('sessionId'), 'cli': session,
            'title': app.get('title') or cli.get('name') or '', 'cwd': folder,
            'entrypoint': str(cli.get('entrypoint') or ''), 'record': app}


def _helper(row, locks):
    """(role, lock) when the row is a helper session of one of `locks`, else (None, None). The registered ids first; then
    a title that starts as the helper's does and names the lock's project, for a helper not registered yet."""
    from . import closing, session_roles, settings, usage_role
    ids = {row['id'], row['cli']} - {None}
    if usage_role.is_usage_row(row):
        return 'usage', locks[0]
    for lock in locks:
        for role, known in (('questions', [lock.get('mailbox')]), ('closer', [lock.get('closer')]),
                            ('reports', util.reports_ids(lock))):
            if ids & set(known):
                return role, lock
    title = util.fold_text(row['title'] or '').strip()
    for lock in locks:
        if closing.is_reports_row(row, lock):
            return 'reports', lock
        for role, phrases in (('questions', settings.QUESTIONS_TITLES), ('closer', settings.CLOSER_TITLES)):
            if title.startswith(tuple(util.fold_text(p) for p in phrases)) \
                    and session_roles.title_names_lock_scope(row['title'] or '', lock):
                return role, lock
    return None, None


def _damaged_lock(folder):
    """A lock of the project of `folder` whose file is there and does not read: it holds as one that supervises. Only the
    project's own folder can be told: who its supervisor was is what the file no longer says."""
    from . import projects
    if not isinstance(folder, str) or not os.path.isdir(folder):
        return None
    folder = os.path.realpath(folder)
    common = projects.common_dir_of(folder)
    if not common and (projects.is_home_or_above(folder) or not projects.workspace_marks(folder)):
        return None
    checkout = folder if not common else os.path.dirname(common) if os.path.basename(common) == '.git' else common
    name = os.path.basename(checkout)
    key = f'{name}-{hashlib.sha1((common or folder).encode()).hexdigest()[:8]}'
    for found in lock_names():
        if found != f'{key}.json' and not (found.startswith(f'{key}--') and found.endswith('.json')):
            continue
        data = util.read_json(os.path.join(util.home(), 'locks', found))
        if not (isinstance(data, dict) and data.get('session_id') and data.get('heartbeat')):
            return {'key': found[:-5], 'project': name, 'checkout': checkout, 'common_dir': common,
                    'session_id': 'desconocida', 'title': 'cerrojo dañado'}
    return None


def judge(session, cwd):
    """The Verdict of a CLI session: what it is in which supervision, or in a project with an active skill."""
    from . import census, lock as lock_mod, providers, usage_role
    if census.local_owner_of(session, lock_mod.read_locks()) is not None:
        return EXEMPT                      # the owner of a lock, a stale one too: it is the one that takes it up again
    locks = [lock for lock in lock_mod.all_lock_files() if lock_mod.lock_still_supervises(lock)]
    if not lock_names() and not _any_project():
        return EXEMPT
    row = _row(session, cwd)
    if row['entrypoint'].startswith('sdk'):
        return EXEMPT
    verdict = _of_locks(session, row, locks) if locks else None
    if verdict is None and not usage_role.is_usage_row(row):
        broken = _damaged_lock(row['cwd'])
        verdict = Verdict('work', broken) if broken else None
    if verdict is None:                    # no supervision concerns it: what its project has active may
        active = () if usage_role.is_usage_row(row) else tuple(sorted(active_in(row['cwd'])))
        if not active or providers.fallback_of(project=row['cwd']):
            return EXEMPT
        return Verdict('skill', None, active)
    return EXEMPT if providers.fallback_of(project=verdict.lock.get('checkout')) else verdict


def _of_locks(session, row, locks):
    """The Verdict of a row under one of the supervising `locks`, or None when none concerns it."""
    from . import session_roles
    role, lock = session_roles.session_role(session, row['cwd'])
    helper, helped = _helper(row, sorted(locks, key=lambda lk: lock is None or lk.get('key') != lock.get('key')))
    if helper is None and role == 'mailbox':
        if lock is None:
            return None                    # the questions session of a supervision that was released
        helper, helped = 'questions', lock
    if helper is None and role != 'supervised':
        parent = session_roles.hangs_from(row['record'])
        lock = next((lk for lk in locks if parent and lk.get('session_id') == parent), None)
        if lock is None:
            return None
    return Verdict(helper, helped) if helper else Verdict('work', lock)


def pending(payload, message=False):
    """([skills], verdict) the session of a payload still has to load; ([], None) when nothing holds it. `message`: a new
    message of the session, which notes what it is asked and judges it again."""
    session, names = payload.get('session_id'), lock_names()
    if payload.get('agent_id') or not _folder(session) or headless():
        return [], None
    if not names and not _any_project():
        if message:
            _tell(session, ())             # what starts to count during this turn waits for the next message
        return [], None
    if not message and _passes(session, names):
        return [], None
    listed, known = required(payload.get('cwd')), loaded(session)
    if listed and known.issuperset(listed):
        _remember(session, 'loaded', names)
        return [], None
    verdict = judge(session, payload.get('cwd')) if listed else EXEMPT
    needed = _needed(verdict.role, listed, verdict.active)
    missing = [name for name in needed if name not in known]
    if missing:
        _seed(session, payload.get('transcript_path'), listed, SEED_BUDGET_S)   # the whole list: it looks only once
        known = loaded(session)
        missing = [name for name in missing if name not in known]
    if message:
        _tell(session, needed)
    elif missing:
        told = _told(session)
        if told is not None:
            missing = [name for name in missing if name in told]
    if missing:
        return missing, verdict
    _remember(session, 'role', names)
    return [], None


# ---------------------------------------------------------------- what the session is told

def _reference(name):
    return f'`{REFERENCES}/{name}`'


def _helper_name(verdict):
    what = HELPERS[verdict.role][0]
    return what if verdict.role == 'usage' else f'{what} de la supervisión de {verdict.lock.get("project")}'


def _helper_off(verdict):
    """What a leftover helper is told instead of going on, where its role is off (helper_policy); else ''."""
    from . import settings   # lazily, and first: it puts scripts/lib on the path
    from helper_policy import CONFIG_KEYS, enabled, off_note
    off = verdict.role in CONFIG_KEYS and not enabled(verdict.lock, verdict.role)
    return off_note(verdict.lock, verdict.role) if off else ''


def _instruction(missing, verdict):
    skills = ' y '.join(f'`{name}`' for name in missing)
    if verdict.role == 'skill':
        role = (f' Después lee {_reference(ROLE_REFERENCE)}: tu papel es el de sesión supervisada.'
                if SUPERVISION_SKILL in missing else '')
        return (f'En este proyecto hay trabajo con {skills} activa desde hace menos de un día y ninguna supervisora tiene '
                f'el cerrojo. Carga ahora, con la herramienta Skill, {skills}. Es para tu propio encargo.{role} Cargarla no '
                f'cambia tu encargo: no tomes el cerrojo de supervisión ni recojas trabajo pendiente del proyecto.')
    if verdict.role != 'work':
        _, reference, undisturbed = HELPERS[verdict.role]
        undisturbed = _helper_off(verdict) or undisturbed
        return (f'Esta sesión es {_helper_name(verdict)}, y la rige la skill de supervisión en ese papel. Carga ahora, con '
                f'la herramienta Skill, {skills}. Después sigue {_reference(reference)}. No tomes el cerrojo de '
                f'supervisión. {undisturbed}')
    lock = verdict.lock
    return (f'Esta sesión trabaja bajo supervisión: la supervisora de {lock.get("project")} es otra sesión, '
            f'«{lock.get("title") or lock.get("session_id")}» ({lock.get("session_id")}). Carga ahora, con la herramienta '
            f'Skill, {skills}. Después lee {_reference(ROLE_REFERENCE)}: tu papel es el de sesión supervisada. '
            f'Cargarlas no cambia tu encargo ni te da el del proyecto. No tomes el cerrojo de supervisión; solo se releva '
            f'a la supervisora si el desarrollador lo ha ordenado en esta sesión.')


@_fails_open('')
def _helper_refused(payload):
    from . import closing
    return closing.open_refusal(payload)


def _deny(reason):
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                              'permissionDecisionReason': reason}})


def _context(event, text):
    return json.dumps({'hookSpecificOutput': {'hookEventName': event, 'additionalContext': text}})


@_fails_open('')
def gate(payload):
    """What hooks/supervised-skills-gate prints for a PreToolUse, a PostToolUse or a UserPromptSubmit payload."""
    if payload.get('agent_id'):
        return ''                          # a subagent: neither held nor counted as its session
    event, session = payload.get('hook_event_name'), payload.get('session_id')
    if event == 'UserPromptSubmit':
        name = typed_skill(payload.get('prompt'))
        if name:
            _note_load(session, payload.get('cwd'), name)
        _renew(session, payload.get('cwd'))
        missing, verdict = pending(payload, message=True)
        return _context(event, _instruction(missing, verdict)) if missing else ''
    tool = payload.get('tool_name')
    if event == 'PostToolUse':             # it succeeded: only now does the skill count
        response = payload.get('tool_response')
        if tool == 'Skill' and not (isinstance(response, dict) and response.get('success') is False):
            _note_load(session, payload.get('cwd'), (payload.get('tool_input') or {}).get('skill'))
        return ''
    if event != 'PreToolUse':
        return ''
    if isinstance(tool, str) and tool.endswith('__start_session'):
        refused = _helper_refused(payload)
        if refused:
            util.hook_log('hook.log', f'child-skills deny {session} opening a helper whose role is off')
            return _deny(refused)
    if holds(tool) and tool != 'Skill':
        _renew_by_work(session, payload.get('cwd'))
    if not holds(tool):
        return ''
    missing, verdict = pending(payload)
    if not missing:
        return ''
    util.hook_log('hook.log', f'child-skills deny {session} ({verdict.role}) {tool} missing={",".join(missing)} '
                              f'lock={(verdict.lock or {}).get("key")}')
    return _deny(_instruction(missing, verdict) + ' Luego repite esta llamada.')


@_fails_open('')
def start_context(payload, helper_told=False):
    """The SessionStart text of a session that owns no lock: what it has to load or, for a helper session with nothing
    to load, which role of the skill governs it (not when the recycling text already told it). A work session is also
    told which required skills cannot be loaded, so that it says so."""
    cwd, (missing, verdict) = payload.get('cwd'), pending(payload)
    if missing:
        lacking = unloadable_text(cwd) if verdict.role == 'work' else ''
        return '\n'.join(filter(None, (_instruction(missing, verdict), lacking)))
    session = payload.get('session_id')
    if helper_told or payload.get('agent_id') or not lock_names() or not _folder(session) or headless() or not _listed(cwd):
        return ''
    verdict = judge(session, cwd)
    if verdict.role == 'work':
        return unloadable_text(cwd)
    if verdict.role not in HELPERS or not required(cwd):
        return ''
    return (f'Esta sesión es {_helper_name(verdict)}: la rige la skill `{SUPERVISION_SKILL}` en ese papel. Sigue '
            f'{_reference(HELPERS[verdict.role][1])} y no tomes el cerrojo de supervisión. {_helper_off(verdict)}'.rstrip())


@_fails_open('')
def stop_reason(payload):
    """Why a session may not end its turn yet, once per turn, else ''."""
    if payload.get('stop_hook_active'):
        return ''
    missing, verdict = pending(payload)
    return _instruction(missing, verdict) + ' Hazlo antes de terminar el turno.' if missing else ''


def with_reason(decision, reason):
    """A Stop decision (its json, or '') that also carries `reason`: a turn gets one block, with everything in it."""
    if not reason:
        return decision
    data = json.loads(decision) if decision else {}
    reason = f'{reason}\n\n{data.get("reason") or ""}'.rstrip()
    return json.dumps({**data, 'decision': 'block', 'reason': reason})


# ---------------------------------------------------------------- the census

@_fails_open(frozenset())
def unloaded(project, rows):
    """The ids of the census rows of `project` whose session lacks a skill of its role. One whose transcript could not be
    read in time is left out: a doubt is not a finding."""
    from . import closing, lock as lock_mod, providers
    listed = required(project.get('checkout'))
    locks = {lock.get('subproject'): lock for lock in lock_mod.all_lock_files()
             if lock_mod.lock_still_supervises(lock) and lock_mod.base_key_of(lock) == project.get('base_key', project['key'])}
    if not listed or not locks:
        return frozenset()
    owners, others = {lock.get('session_id') for lock in locks.values()}, closing.other_supervision(project)
    deadline, found = time.monotonic() + CENSUS_BUDGET_S, set()
    for row in rows:
        lock = locks.get(row.get('subproject'))
        if lock is None or not row.get('app') or not _folder(row.get('cli')) or row['id'] in owners \
                or closing.is_other_supervision_row(row, others) \
                or providers.fallback_of(project=lock.get('checkout')):
            continue
        role = _helper(row, [lock])[0] or ('questions' if closing.is_mailbox_row(row, lock) else 'work')
        missing = set(_needed(role, listed)) - loaded(row['cli'])
        if missing and row.get('transcript'):
            if not _seed(row['cli'], row['transcript'], listed, deadline - time.monotonic(), again=True):
                continue
            missing -= loaded(row['cli'])
        if missing:
            found.add(row['id'])
    return frozenset(found)


@_fails_open(None)
def warn_unloadable(project):
    """Say on stderr which required skills no session of a supervised `project` can load."""
    from . import lock as lock_mod
    base = project.get('base_key', project['key'])
    if any(lock_mod.lock_still_supervises(lock) and lock_mod.base_key_of(lock) == base for lock in lock_mod.all_lock_files()):
        text = unloadable_text(project.get('checkout'))
        if text:
            print(f'AVISO {text}', file=sys.stderr)
