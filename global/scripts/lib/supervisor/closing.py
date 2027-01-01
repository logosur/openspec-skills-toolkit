"""The closing session: which rows are helpers and what the closer attends."""
import glob
import os
import sys
import time
import traceback

from . import census, closable, cloud, lock as lock_mod, projects, providers, session_roles, settings, subprojects, usage_role, util
from helper_policy import CLOSER, CONFIG_KEYS, REPORTS, active_of, enabled, off_note   # scripts/lib: settings puts it on the path


def is_mailbox_row(row, owner):
    box = (owner or {}).get('mailbox')
    if box and box in (row['id'], row.get('cli')):  # no mailbox and no CLI id must not match: None in (id, None)
        return True
    title = util.fold_text(row.get('title') or '')
    return (any(util.fold_text(m) in title for m in session_roles.ASK_GATE_MAILBOX_TITLES)
            and session_roles.title_in_lock_scope(row.get('title') or '', owner or {}))


# ---------------------------------------------------------------- the closing session
# A supervisor busy with its plan leaves finished sessions open. The closing session is a child of the supervisor,
# recorded in the lock (`beat --closer`), that verifies, closes and archives them. It has its own watcher
# (`wait-closer`); while it is alive the Stop hook gives it the finished sessions instead of the supervisor, and it may
# hold sessions and archive cloud sessions like the owner. It never asks the developer and never decides scope.
# Where closing sessions are off (helper_policy: a low-performance machine, the config or the developer's order) none is
# registered, waited for or counted on, F4b is the supervisor's, and a leftover one is a finished session to archive.
CLOSER_TITLES = settings.CLOSER_TITLES
CLOSER_POLL_S = 60
CLOSER_REANNOUNCE_S = 30 * 60
CLOSER_BLOCK_EVERY_S = 300
CLOSER_ALIVE_S = 45 * 60    # a closer whose record moved this recently, or with a live process, is attending


def _reads_as_closer(row, owner):
    box = (owner or {}).get('closer')
    if box and box in (row['id'], row.get('cli')):
        return True
    title = util.fold_text(row.get('title') or '')
    return (any(m in title for m in CLOSER_TITLES)
            and session_roles.title_in_lock_scope(row.get('title') or '', owner or {}))


def is_closer_row(row, owner):
    """The closing session of a lock that uses one (by id or by title), a helper of the supervision."""
    return _reads_as_closer(row, owner) and enabled(owner, CLOSER)


def _reads_as_reports(row, owner):
    if set(util.reports_ids(owner)) & {row['id'], row.get('cli')}:
        return True
    from . import titles   # lazily: titles imports modules that import this one
    return titles.is_reports_title(row.get('title') or '', owner or {})


def _was_reports(row, owner):
    """An earlier reports session (`reports_previous`): a helper until it is archived, which REPORTARCHIVE asks for."""
    previous = (owner or {}).get('reports_previous')
    return isinstance(previous, list) and bool({row['id'], row.get('cli')} & {i for i in previous if isinstance(i, str)})


def is_reports_row(row, owner):
    """The reports session (or a previous one) of a lock that uses one: by the ids the lock registered first, then by a
    title that is the configured one or the one the child rename leaves (`titles.is_reports_title`, the recogniser
    adoption uses), never by a phrase inside a longer title: a child that only mentions the reports session stays in the
    census."""
    if not settings.REPORTS_ON or not _reads_as_reports(row, owner):
        return False
    return _was_reports(row, owner) or enabled(owner, REPORTS)


RETIRED_WORDS = {CLOSER: 'cierre desactivado', REPORTS: 'informes desactivados'}


def retired_role(row, owner):
    """The role of a helper left over where that role is off (helper_policy): no helper any more, but never work to
    resume either. '' for any other row."""
    if _reads_as_closer(row, owner) and not enabled(owner, CLOSER):
        return CLOSER
    if settings.REPORTS_ON and _reads_as_reports(row, owner) and not _was_reports(row, owner) and not enabled(owner, REPORTS):
        return REPORTS
    return ''


def is_helper_row(row, owner):
    """Rows that are never closed nor counted as a project's work: the supervisor's questions, closing and reports
    sessions, and the machine-wide usage role holder (usage-watch), wherever it runs."""
    return (is_mailbox_row(row, owner) or is_closer_row(row, owner) or is_reports_row(row, owner)
            or usage_role.is_usage_row(row))


def other_supervision(project):
    """What marks a session as supervision of another scope, for a repository with declared scopes: (ids, titles).

    `ids`: sessions that own or ever owned a lock of another scope, with their helpers (a supervisor opened at the
    repository root reads as main by directory, but its lock says whose it is). `titles`: the folded supervisor titles
    of every OTHER scope of the repository (main and each declared label, never the caller's own): a session titled so
    that no lock registers cannot have its scope resolved, and the scope it is titled for is the one that may close it.
    A superseded supervisor of the caller's own scope stays a close candidate, or `release` would count it as open for
    ever. Both empty without declared scopes."""
    if 'subproject' not in project:
        return set(), set()
    own = project['subproject']
    scopes = {None: None, **{key: spec['label'] for key, spec in subprojects.declarations(project).items()}}
    titles = {util.fold_text(' '.join(settings.supervisor_title(project['name'], label).split()))
              for key, label in scopes.items() if key != own}
    return subprojects.sibling_session_ids(project), titles


def is_other_supervision_row(row, found):
    """True for a census row that `other_supervision` (its result `found`) marks as supervision, never project work."""
    ids, titles = found
    if row['id'] in ids or row.get('cli') in ids:
        return True
    return util.fold_text(' '.join((row.get('title') or '').split())) in titles


def acts_for(owner, session):
    """True when `session` may act on the lock's finished sessions: its owner or its closing session."""
    return bool(owner) and session in (owner.get('session_id'), owner.get('closer'))


def closer_attending(owner):
    """True when the lock has a closing session with a live process: the finished sessions are hers, not the owner's."""
    closer = active_of(owner, CLOSER)
    if not closer:
        return False
    try:
        for row in census.collect_sessions(projects.project_of_lock(owner), False, {}):
            if closer in (row['id'], row.get('cli')):
                return bool(row.get('live'))
    except Exception:
        util.hook_log('hook-errors.log', 'closer-attending\n' + traceback.format_exc().rstrip())
    return False


def closer_lock_of(session, locks):
    """(local id, lock) when the CLI session `session` is the closing session of one of `locks`, else (None, None)."""
    closers = {lock.get('closer'): lock for lock in locks.values() if lock.get('closer')}
    if not closers:
        return None, None
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if rec.get('sessionId') == session and rec.get('hostSessionId') in closers:
            return rec['hostSessionId'], closers[rec['hostSessionId']]
    app_base = os.path.dirname(census.app_glob())
    for closer_id, lock in closers.items():
        for rec in census.read_json_files(os.path.join(app_base, glob.escape(closer_id) + '.json')):
            if rec.get('cliSessionId') == session:
                return closer_id, lock
    return None, None


def closer_pending(project, owner, budget_s=None):
    """Finished sessions the closing session must deal with now: [(pair, line)] from `closable_report`."""
    candidates, _, _, _ = closable.closable_report(project, owner, budget_s=budget_s)
    return [(f'{e["id"]}:{e["reason"]}', f'CLOSABLE {e["id"]} {e["reason"]} {util.hours(e["idle_s"])} | {e["title"]}')
            for e in candidates]


def cmd_wait_closer(args):
    """The closing session's watcher: exits with the finished sessions of the project (each announced once every
    CLOSER_REANNOUNCE_S while still open), or TIMEOUT. Sleeps while the project is paused. It ends at once, and says so,
    where closing sessions are off, also when they are turned off while it waits."""
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    deadline = time.monotonic() + args.timeout
    while True:
        with lock_mod.Store() as store:
            owner = store.read(project['key'])
        if owner is None:
            print('NO LOCK: nadie supervisa el proyecto; no hay nada que cerrar por encargo')
            return 0
        if not enabled(owner, CLOSER):
            print(f'CLOSER OFF {project["key"]}: {off_note(owner, CLOSER)}')
            return 0
        if owner.get('closer') != args.session:
            print(f'NOT CLOSER {project["key"]}', file=sys.stderr)
            return 5
        if not providers.pause_of(project.get('checkout')) and not providers.fallback_of(project=project.get('checkout')):
            try:
                found = closer_pending(project, owner)
                with lock_mod.Store() as store:
                    now = store.read(project['key'])
                if not now or not enabled(now, CLOSER):     # turned off while it looked: the list would name this very session
                    continue
                lines = cloud.announce_once(project['key'], 'closer', found, CLOSER_REANNOUNCE_S)
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
                lines = []
            if lines:
                print('\n'.join(lines))
                return 0
        if time.monotonic() >= deadline:
            print(f'TIMEOUT {int(args.timeout)}s')
            return 0
        time.sleep(max(1.0, min(args.interval, deadline - time.monotonic() + 0.01)))


def closer_stop(closer, owner, payload):
    """Stop-hook reason for the closing session of a live lock, or ''."""
    if providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout')) or lock_mod.is_stale(owner):
        return ''
    if not enabled(owner, CLOSER):
        return ''   # off here: it ends without a watcher, and the finished sessions are the supervisor's
    tasks = payload.get('background_tasks')
    armed = not isinstance(tasks, list)
    for task in tasks if isinstance(tasks, list) else []:
        if isinstance(task, dict) and str(task.get('status') or 'running').lower() in ('running', 'pending') and any(
                'supervisor-lock wait-closer' in str(task.get(f) or '') for f in ('command', 'description')):
            armed = True
    if not armed:
        return (f'Eres la sesión de cierre de {owner.get("project")} y vas a terminar el turno sin vigilante: nada te '
                f'despertaría cuando una sesión termine. Arma en segundo plano (run_in_background: true): '
                f'~/.claude/scripts/supervisor-lock wait-closer --session {closer} --timeout 14400.')
    stamp = os.path.join(util.home(), 'closable', (owner.get('key') or 'lock') + '.closer-blocked')
    if time.time() - util.file_mtime(stamp) < CLOSER_BLOCK_EVERY_S:
        return ''
    from . import waits   # the turn end of the closing session classifies under the same budget as any other
    pending = closer_pending(projects.project_of_lock(owner), owner, waits.END_OF_TURN_BUDGET_S)
    if not pending:
        return ''
    os.makedirs(os.path.dirname(stamp), exist_ok=True)
    open(stamp, 'w').close()
    listed = '; '.join(line for _, line in pending[:5])
    archive = ('archive_session' if settings.ARCHIVE_PREAUTHORISED else
               'el archivado solo con autorización escrita del desarrollador o de una regla del proyecto (si no consta, '
               'la decisión va a ask-queue y la sesión se aparca con hold --reason "ask-queue <id>")')
    more = f' y {len(pending) - 5} más' if len(pending) > 5 else ''
    return (f'Antes de terminar el turno: {owner.get("project")} tiene {len(pending)} sesión(es) terminadas sin cerrar: '
            f'{listed}{more}. Es tu encargo: para cada una, las comprobaciones en disco, `/cierra-sesion`, la '
            f'comprobación de después y {archive}, como dice «La sesión de cierre» de '
            f'~/.claude/skills/supervisa-sesiones/reference/f4b-cierre-de-sesiones.md. La que no pase la verificación no '
            f'se archiva: le dices a la supervisora en una línea qué le queda. Una por una, sin ráfagas.')


# ---------------------------------------------------------------- on and off
START_SESSION = 'mcp__ccd_session__start_session'
OFF_WORDS = {
    CLOSER: ('Las sesiones de cierre', 'closer', 'El cierre de las sesiones terminadas lo hace la supervisora (F4b), con '
             'subagentes si son muchas.'),
    REPORTS: ('Las sesiones de informes', 'reports-session', 'El informe de estado sale igual a sus horas y lo enseña la '
              'supervisora en su propia sesión, cuando el hook de fin de turno se lo pide.')}


def open_refusal(payload):
    """PreToolUse reason that stops `start_session` from opening a helper session where its role is off, else ''. Only a
    title that reads as one, in the project of a lock (the caller's own first), is looked at."""
    title = (payload.get('tool_input') or {}).get('title')
    if payload.get('tool_name') != START_SESSION or not isinstance(title, str) or not title.strip():
        return ''
    locks = lock_mod.read_locks()
    owner = (locks.get(census.local_owner_of(payload.get('session_id'), locks))
             or lock_mod.lock_containing(payload.get('cwd'), list(locks.values()), payload.get('session_id')))
    role = retired_role({'id': None, 'title': title}, owner) if owner else ''
    if not role:
        return ''
    name, command, instead = OFF_WORDS[role]
    return (f'{name} están desactivadas en {owner.get("project")} (`~/.claude/scripts/supervisor-lock {command}` dice por '
            f'qué): no se abre ninguna. {instead} Solo se activan por orden del desarrollador escrita en esta sesión: '
            f'`supervisor-lock {command} on --order "<sus palabras>"`.')


def leftover_hint(owner):
    """The lines `beat` prints while a lock still has a helper registered whose role is off, else ''."""
    lines = []
    for role in CONFIG_KEYS:
        sid = (owner or {}).get(role)
        if not sid or enabled(owner, role) or (role == REPORTS and not settings.REPORTS_ON):
            continue
        none = f'`supervisor-lock beat --session {owner.get("session_id")} --{role} none`'
        if role == CLOSER:
            lines.append(f'CLOSER OFF {owner.get("key")}: la sesión de cierre {sid} sigue registrada y aquí están '
                         f'desactivadas. Deja que acabe lo que esté cerrando, ciérrala y archívala como a cualquier sesión '
                         f'terminada, y quítala con {none}. F4b es tuyo.')
        else:
            lines.append(f'REPORTS OFF {owner.get("key")}: la sesión de informes {sid} sigue registrada y aquí están '
                         f'desactivadas. Quítala con {none} y archívala. El informe lo enseñas tú cuando el hook de fin de '
                         f'turno te lo pida.')
    return '\n'.join(lines)
