"""A session of a supervised project has a mission with an end, also the ones the developer opens.

  own_line / held   `NOMISSION` of a session he opened says what is to be done, and the turn of the root is held with the
                    `mission open` line written until the session has a mission
  refused_finish    a result that is already there is no finish
  refused_close     a mission is not closed while its carrier works or has a newer message of his
  excluded_work     `--exclude` of the watcher leaves out helpers, never a session that works
  refused_hold      a wait to close a session does not lean on his approval unless it names the question
  hold_fell         a wait falls when he writes there, or answers its question, after it was set
  with_children     what a session of the project launched in another folder is looked at and closed by its mother

It imports none of the modules that call it: what it needs of them comes in as a parameter (`Ports`), so that no
cycle of imports goes through here.
"""
import glob
import os
import re
import shlex
import time
from typing import NamedTuple

from . import missions, settings, util

OWN = 'own'
OWN_WORDS = 'abierta por él: escríbele su final y archívala cuando esté cumplido; «es suya» no la resuelve'
REF_CHARS = 80
MOTHERS = 5             # how far up a chain of sessions that launched each other is followed


class Ports(NamedTuple):
    """The modules of the caller that this one needs and does not import."""
    census: object
    lock: object
    projects: object
    closing: object
    human_turns: object = None


def opener_of(record):
    """The local id of the session that opened this app record (`spawnedFrom.sessionId`, else `parentSessionId`), or
    None. Unlike session_roles.hangs_from, a child moved to the top level (`lineageDetached`) still has its opener: it
    is still a session of the supervision."""
    if not isinstance(record, dict):
        return None
    spawned = record.get('spawnedFrom')
    parent = spawned.get('sessionId') if isinstance(spawned, dict) else None
    if not (isinstance(parent, str) and parent):
        parent = record.get('parentSessionId')
    return parent if isinstance(parent, str) and parent else None


def replaced(locks):
    """The supervisors and reports sessions that those locks have replaced."""
    out = set()
    for owner in locks:
        former = util.reclaimed_id(owner)
        out.update([former] if former else [])
        out.update(one for one in owner.get('reports_previous') or [] if isinstance(one, str))
    return out


def record_of(census, local):
    """The newest app record of a session, archived or not; None without one."""
    pattern = os.path.join(os.path.dirname(census.app_glob()), glob.escape(str(local)) + '.json')
    found = list(census.read_json_files(pattern))
    return max(found, key=lambda rec: util.num(rec.get('lastActivityAt')) or 0) if found else None


def typed_by_him(human_turns, transcript, since=0):
    """(time, text) of the newest message he typed there at or after `since`, else None; None too when it cannot be read."""
    if not transcript:
        return None
    try:
        for at, rec in human_turns.typed_records(transcript, since):
            return at, human_turns.human_text(rec)
    except (TimeoutError, OSError, ValueError):
        pass
    return None


# ------------------------------------------------------------------------------------------------- A: no mission, no dismissal

def _state_path(key):
    return os.path.join(util.home(), 'own-sessions', f'{key}.json')


def _first_seen(key):
    found = util.read_json(_state_path(key), {})
    return found if isinstance(found, dict) else {}


def own_line(finding, key, row, now, ports, checkout, propose):
    """The `NOMISSION session` finding of a row, with its words when he opened it: no session opened it and it has a
    message he typed. The first time is kept, with the `mission open` line that `propose()` writes for it."""
    if opener_of(record_of(ports.census, row['id'])) or not typed_by_him(ports.human_turns, row.get('transcript')):
        return finding
    try:
        with ports.lock.Store():
            seen = _first_seen(key)
            if row['id'] not in seen:
                util.write_json_atomic(_state_path(key), {**seen, row['id']: {
                    'first': now, 'command': propose(), 'checkout': checkout, 'transcript': row.get('transcript')}})
    except OSError:
        util.hook_log('hook-errors.log', f'own-sessions: the first signal of {row["id"]} was not kept')
    return finding._replace(facts=(OWN,), text=f'{finding.text} {OWN_WORDS}')


def _command(human_turns, local, kept):
    """The `mission open` line of a session of his, with it as carrier and his last message there as the source."""
    argv = shlex.split(kept['command'])
    argv[argv.index('--source') + 1] = f'order:{util.clip((typed_by_him(human_turns, kept.get("transcript")) or (0, ""))[1], REF_CHARS)}'
    return shlex.join([*argv, '--carrier', local, '--dir', kept['checkout']])


def held(owner, local, reason, find, ports, now=None):
    """`reason`, the block of the missions at the end of a turn of the root, with what holds every turn: the sessions he
    opened that have had no mission for `round_min` since the first signal. `find(key, now)` gives the findings."""
    if owner.get('subproject') or owner.get('session_id') != local:
        return reason
    now = time.time() if now is None else now
    key = owner.get('key')
    first = _first_seen(key)
    if not first:
        return reason
    try:
        limit = settings.round_min(owner['checkout']) * 60
        due = [one.subject.split()[-1] for one in find(key, now) if one.facts == (OWN,)]
        lines = [f'- {sid}: `~/.claude/scripts/supervisor-lock {_command(ports.human_turns, sid, first[sid])}`' for sid in due
                 if sid in first and now - first[sid]['first'] >= limit]
    except Exception:       # pylint: disable=broad-except  # a hook never fails the session
        util.hook_log('hook-errors.log', f'own-sessions: held failed for {key}')
        return reason
    if not lines:
        return reason
    text = '\n'.join(['Antes de terminar el turno: estas sesiones las abrió él y siguen sin cometido. «Es suya» no lo resuelve; '
                      'se repite en cada fin de turno hasta que lo tengan.', *lines,
                      'Escribe su final en `--finish`, ábrelo, mándale la línea «Mission: <id>» y archívala cuando esté '
                      'cumplido.'])
    return f'{reason}\n\n{text}' if reason else text


# ------------------------------------------------------------------------------------------------------ B: what a finish is

def refused_finish(census, finish, trees, carrier):
    """Why one of the parts of a finish is none: a file that is already there and that the carrier has not written since its
    session began. '' when all are fine."""
    created = (util.num((record_of(census, carrier) or {}).get('createdAt')) or 0) / 1000 if carrier else 0
    for part in finish:
        if not part.startswith(missions.FILE_PART):
            continue
        name = part[len(missions.FILE_PART):]
        for path in [name] if os.path.isabs(name) else [os.path.join(tree, name) for tree in trees if tree]:
            if os.path.isfile(path) and os.path.getsize(path) and not (created and os.path.getmtime(path) > created):
                return (f'finish: «{part}» is already there, and what is already there is no finish. Name a result that does '
                        'not exist yet, or another part')
    return ''


def _busy(census, ids):
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if {rec.get('hostSessionId'), rec.get('sessionId')} & ids and rec.get('status') == 'busy' and census.process_alive(rec):
            return True
    return False


def refused_close(ports, key, rec, args, callers):
    """Why a mission is not closed yet: its carrier, a session, still works, or he wrote there after it was opened and
    nothing records what that asked. '' when it may be closed."""
    carrier = missions.carrier_of(rec) or {}
    if carrier.get('kind') != 'session':
        return ''
    ids = set(ports.census.session_aliases(carrier['id']))
    if ids & set(callers):
        return ''
    if _busy(ports.census, ids):
        return 'its carrier is still working: close it when it has stopped'
    opened = util.parse_ts(rec.get('opened')) or time.time()
    newest = max(filter(None, (typed_by_him(ports.human_turns, ports.census.transcripts.session_files(one, '')[0], opened) for one in ids
                               if not one.startswith('local_'))), default=None)
    if not newest or getattr(args, 'no_work', None):
        return ''
    at, text = newest
    text = ' '.join(text.split())
    quoted = [getattr(args, 'his_words', None)]
    quoted += [(one.get('source') or {}).get('ref') for one in missions.all(key)
               if one['id'] != rec['id'] and (util.parse_ts(one.get('opened')) or 0) >= at - 1]
    if any(words and ' '.join(words.split()).rstrip('…') in text for words in quoted):
        return ''
    return (f'he wrote in its carrier after it was opened («{util.clip(text, 120)}») and no mission carries that. Open it '
            '(`mission open --source order:<his words>`), or say why it asks for nothing: --no-work "<why>"')


# ------------------------------------------------------------------------------------------------------- C: what is excluded

def excluded_work(ports, project, owner, rows, excluded):
    """The ids of `excluded` that are sessions that work for the project: not a helper, not a supervisor."""
    base = project.get('base_key', project['key'])
    locks = [one for one in ports.lock.all_lock_files() if ports.lock.base_key_of(one) == base]
    supervision = {one.get(field) for one in locks for field in ('session_id', 'mailbox', 'closer', 'reports')} | {owner}
    supervision |= replaced(locks)
    return {sid for sid in excluded if sid in rows and not {sid, rows[sid].get('cli')} & (supervision - {None})
            and not any(ports.closing.is_helper_row(rows[sid], one) for one in locks)}


# ------------------------------------------------------------------------------------------------- D: a wait to close one

_APPROVAL = re.compile(
    r'(?i)\baprueb|\baprobaci[oó]n|\baprobar|\bvisto bueno|\bapprov|\bsign[- ]?off'
    r'|(\bespera|\bpendiente|\bwaiting|\bawaiting)\b.{0,60}?(\bdesarrollador|\busuario|\bél\b|\bdeveloper\b|\bhis\b'
    r'|\bsu (respuesta|ok|confirmaci))')
_QUESTION = re.compile(r'(?i)(?:ask-queue|\bask:)\s*([A-Za-z0-9_-]+)')


def _queued(providers, ids):
    if not ids:
        return {}
    try:
        return providers.ask_queue_module().find_items(ids)
    except Exception:       # pylint: disable=broad-except  # a queue that cannot be read names nothing
        return {}


def refused_hold(providers, reason):
    """Why a wait is not set: it leans on his approval and names no question of the queue that is still waiting."""
    if not _APPROVAL.search(reason):
        return ''
    if any(item.get('status') in ('open', 'asked') for item in _queued(providers, _QUESTION.findall(reason)).values()):
        return ''
    return ('Una espera de cierre no se apoya en un visto bueno suyo que nadie le ha pedido: nombra la pregunta que lo '
            'pide (--reason "ask-queue <id>: …") o archiva la sesión ahora con archive_session (archivar se deshace).')


def hold_fell(providers, human_turns, row, hold):
    """Why a wait holds no more: since it was set he wrote in that session, or answered the question it names."""
    since = util.num(hold.get('at_epoch')) or util.num(hold.get('first_epoch')) or 0
    if since and typed_by_him(human_turns, row.get('transcript'), since + 1):
        return 'él escribió después de la espera'
    asked = _QUESTION.findall(hold.get('reason') or '')
    if any(item.get('status') in ('answered', 'closed') for item in _queued(providers, asked).values()):
        return 'la pregunta de la espera ya está contestada'
    return ''


# -------------------------------------------------------------------------------------------- E: launched in another folder

def _supervised(ports, locks, cwd):
    """True when a living supervisor answers for that folder."""
    real, common = os.path.realpath(cwd), ports.projects.common_dir_of(cwd)
    for lock in locks:
        top = lock.get('checkout')
        if not top or not ports.lock.lock_still_supervises(lock):
            continue
        if real == top or real.startswith(top + '/') or common and common == ports.projects.common_dir_of(top):
            return True
    return False


def _of_project(ports, cwd, project, cache):
    if not isinstance(cwd, str):
        return False
    if project['kind'] == 'workspace' and os.path.realpath(cwd).startswith(project['checkout'] + '/'):
        return True
    if cwd == project['checkout']:
        return True
    if cwd not in cache:
        cache[cwd] = ports.projects.common_dir_of(cwd)
    return bool(cache[cwd]) and cache[cwd] == project.get('common_dir')


def _mother_here(ports, opener, known, project, cache):
    for _ in range(MOTHERS):
        if not opener:
            return False
        if opener in known:
            return True
        rec = record_of(ports.census, opener)
        if not rec:
            return False
        if _of_project(ports, rec.get('cwd'), project, cache):
            return True
        opener = opener_of(rec)
    return False


def _row(census, rec, opener):
    sid, cwd = rec['sessionId'], rec.get('cwd')
    own = [one for one in census.read_json_files(os.path.join(census.cli_dir(), '*.json')) if one.get('hostSessionId') == sid]
    live = next((one for one in own if census.process_alive(one)), None)
    cli = (live or {}).get('sessionId') or rec.get('cliSessionId')
    main, subs = census.transcripts.session_files(cli, cwd)
    newest = max([(util.num(rec.get('lastActivityAt')) or 0) / 1000]
                 + [util.file_mtime(path) for path in ([main] if main else []) + subs])
    return {'id': sid, 'live': bool(live), 'status': (live or {}).get('status'), 'cwd': cwd, 'cli': cli,
            'title': rec.get('title'), 'app': True, 'model': rec.get('model'), 'effort': rec.get('effort'),
            'mode': rec.get('permissionMode'), 'awaiting': bool(rec.get('interruptedAwaitingPerson')), 'crashes': 0,
            'turns': rec.get('completedTurns'), 'transcript': main, 'child_of': opener,
            'idle_s': max(0, int(time.time() - newest)) if newest else None}


def with_children(ports, project, rows):
    """`rows` plus the open sessions that a session of the project launched in another folder, unless that folder has a
    living supervisor. They are looked at and closed; nobody writes to them past the control between projects."""
    if project.get('subproject') or not settings.hierarchy_on(project['checkout']):
        return rows
    known = {row['id'] for row in rows} | {row.get('cli') for row in rows}
    census, newest = ports.census, {}
    for rec in census.read_json_files(census.app_glob(), live_only=True):
        sid = rec.get('sessionId')
        if sid and sid not in known and opener_of(rec) and not rec.get('isArchived') and (
                sid not in newest or (util.num(rec.get('lastActivityAt')) or 0) >= (util.num(newest[sid].get('lastActivityAt')) or 0)):
            newest[sid] = rec
    if not newest:
        return rows
    cache, found, locks = {}, [], ports.lock.all_lock_files()
    supervision = {one.get('session_id') for one in locks} | {sid for one in locks for sid in util.reports_ids(one)}
    for sid, rec in sorted(newest.items()):
        cwd, opener = rec.get('cwd'), opener_of(rec)
        if sid in supervision or not isinstance(cwd, str) or _of_project(ports, cwd, project, cache) \
                or not _mother_here(ports, opener, known, project, cache) \
                or os.path.isdir(cwd) and _supervised(ports, locks, cwd):
            continue
        row = _row(census, rec, opener)
        if not any(ports.closing.is_helper_row(row, one) for one in locks):
            found.append(row)
    return type(rows)([*rows, *found]) if found else rows
