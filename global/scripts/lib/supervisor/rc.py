"""Remote Control always on for the sessions of a supervision (option `remote_control_always`).

The sessions of a supervision (its supervisor, questions session, closing session and the children the supervisor
opened) of an active project keep Remote Control switched on, so the developer can reach any of them from his phone.
Only the app can switch it on (`set_remote_control`) and only the app lists its state (`list_sessions`), and neither is
reachable from a script, so the work is shared out like the session titles:

* `supervisor-lock rc --json` lists the sessions that must have it (never those of a paused project);
* the scheduled task of the app reads the state of each, calls `set_remote_control` on the ones that are off and reports
  what it found with `rc --report <id> --state on|off` (`--wake` when the app answered that the session needs a process
  first) and `rc --declined <id>` when the app refused (left alone for 24 h);
* a session that stays off longer than `rc_off_grace_min` is signalled to its supervisor (`RCOFF <n> <ids>` in `wait`)
  and blocks the end of its turn at most twice per set, because watching the sessions of the project is the supervisor's
  responsibility and the task may not be running.

A script never learns the state by itself: it only knows what the app tool reported. With the option off (the toolkit's
default) nothing here lists, signals or blocks.
"""
import contextlib
import fcntl
import hashlib
import json
import os
import sys
import time

from . import lock as lock_mod, providers, settings, subprojects, titles, util


STOP_BLOCKS_MAX = 2                   # Stop blocks per distinct set of sessions that stay off
RC_POLL_S = 120                       # how often `wait` re-reads the reported states
DECLINED_WAIT_S = 24 * 3600           # after the app refused, nobody insists this long
ANNOUNCE_ONCE_S = 10 ** 9             # a set is announced once (the 48 h memory of announce_once forgets it later)
NO_RC_ENV = 'SUPERVISOR_SELFTEST_NO_RC'   # the self-test switches the Stop gate off, as with the titles gate

ROLE_WORDS = {'supervisor': 'tu propia sesión (session_id "self")', 'questions': 'la sesión de preguntas',
              'closer': 'la sesión de cierre', titles.CHILD_ROLE: 'una sesión hija'}


def state_path():
    return os.path.join(util.home(), 'rc.json')


@contextlib.contextmanager
def state_locked():
    """The reported states under their own flock, for the whole read-modify-write; yields the data to change in place."""
    os.makedirs(util.home(), exist_ok=True)
    with open(state_path() + '.lock', 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            data = state_load()
            before = json.dumps(data, sort_keys=True)
            yield data
            if json.dumps(data, sort_keys=True) != before:
                util.write_json_atomic(state_path(), data)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def state_load():
    data = util.read_json(state_path(), {})
    data = data if isinstance(data, dict) else {}
    for field in ('sessions', 'blocks'):
        if not isinstance(data.get(field), dict):
            data[field] = {}
    return data


def eligible(lock):
    """A lock whose sessions must have Remote Control: the option is on and its project is neither paused nor in
    fallback mode (a paused project is left still, Remote Control included)."""
    return bool(settings.RC_ALWAYS and lock.get('session_id') and lock.get('project')
                and not providers.pause_of(lock.get('checkout')) and not providers.fallback_of())


def sessions_of(lock, records):
    """[(role, local id)] of the supervision of `lock` that have a live app record: its supervisor, questions and closing
    session, and the children the supervisor opened (a scheduled run and an archived session are not)."""
    out, seen = [], set()
    for role, sid, _ in titles.expected_titles(lock):
        if sid in records and sid not in seen:
            seen.add(sid)
            out.append((role, sid))
    owner = lock.get('session_id')
    for sid in sorted(records):
        rec = records[sid]
        if sid in seen or titles.opener_of(rec) != owner or rec.get('scheduledTaskId') or rec.get('isArchived'):
            continue
        seen.add(sid)
        out.append((titles.CHILD_ROLE, sid))
    return out


def declined(entry, now):
    stamp = util.num((entry or {}).get('declined_at'))
    return stamp is not None and 0 <= now - stamp < DECLINED_WAIT_S


def wanted(now=None):
    """[row] for every session that must have Remote Control, with what the app last reported about it."""
    now = time.time() if now is None else now
    records = titles.app_records()
    known = state_load()['sessions']
    rows = []
    for lock in lock_mod.all_lock_files():
        if not eligible(lock):
            continue
        for role, sid in sessions_of(lock, records):
            entry = known.get(sid) or {}
            rows.append({'session_id': sid, 'role': role, 'lock': lock.get('key'),
                         'project': settings.scoped_project(lock.get('project'), subprojects.lock_label(lock)),
                         'state': entry.get('state') if entry.get('state') in ('on', 'off') else 'unknown',
                         'needs_wake': bool(entry.get('needs_wake')), 'off_since': entry.get('off_since'),
                         'declined': declined(entry, now)})
    return rows


def row_line(row):
    extra = (' wake' if row['needs_wake'] else '') + (' declined' if row['declined'] else '')
    return f'RC {row["session_id"]} {row["role"]} {row["lock"]} state={row["state"]}{extra}'


def cmd_rc(args):
    """`rc [--json]`, `rc --report ID --state on|off [--wake]`, `rc --declined ID`."""
    now = time.time()
    if args.report and args.declined:
        util.die('rc: --report and --declined are two different calls', 2)
    if args.report or args.declined:
        sid = args.report or args.declined
        rows = {row['session_id']: row for row in wanted(now)}
        if sid not in rows:
            print(f'NOT-WANTED {sid}: not a session of a supervision that must have Remote Control (the option '
                  'remote_control_always is off, its project is paused, or the session is archived)', file=sys.stderr)
            return 1
        if args.report and args.state not in ('on', 'off'):
            util.die('rc --report <id> needs --state on|off', 2)
        with state_locked() as data:
            entry = data['sessions'].get(sid) if isinstance(data['sessions'].get(sid), dict) else {}
            entry.update(role=rows[sid]['role'], lock=rows[sid]['lock'], project=rows[sid]['project'], checked_at=now)
            if args.declined:
                entry['declined_at'] = now
            elif args.state == 'on':
                entry.update(state='on', off_since=None, needs_wake=False)
                entry.pop('declined_at', None)
            else:
                entry.update(state='off', needs_wake=bool(args.wake))
                if not util.num(entry.get('off_since')):
                    entry['off_since'] = now
            data['sessions'][sid] = entry
        print(f'recorded {sid}')
        return 0
    rows = wanted(now)
    with state_locked() as data:   # a session that is no longer wanted (archived, project paused, option off) is forgotten
        live = {r['session_id'] for r in rows}
        for sid in [s for s in data['sessions'] if s not in live]:
            del data['sessions'][sid]
    notes = [] if settings.RC_ALWAYS else ['remote_control_always is off (config piece supervision): nothing is wanted']
    if args.json:
        print(json.dumps({'enabled': settings.RC_ALWAYS, 'off_grace_min': settings.RC_OFF_GRACE_MIN, 'sessions': rows,
                          'notes': notes}, ensure_ascii=False, indent=1))
        return 0
    for row in rows:
        print(row_line(row))
    for note in notes:
        print(f'NOTE {note}')
    if not rows:
        print('NONE no session needs Remote Control')
    return 0


def off_rows(key, now=None):
    """The reported-off sessions of lock `key` that stayed off longer than the grace, are still wanted (a live app record)
    and were not refused by the app in the last 24 h."""
    now = time.time() if now is None else now
    entries = {sid: e for sid, e in state_load()['sessions'].items()
               if isinstance(e, dict) and e.get('lock') == key and e.get('state') == 'off'
               and (util.num(e.get('off_since')) is not None and now - util.num(e['off_since']) > settings.RC_OFF_GRACE_MIN * 60)
               and not declined(e, now)}
    if not entries:
        return []
    live = titles.app_records(sorted(entries))
    return [{'session_id': sid, 'role': e.get('role') or titles.CHILD_ROLE, 'needs_wake': bool(e.get('needs_wake'))}
            for sid, e in sorted(entries.items())
            if sid in live and not live[sid].get('isArchived') and not recycle_handover(sid, now)]


def recycle_handover(sid, now):
    """True between the observed clear of a recycled session and its pick-up (or the pick-up deadline): Remote Control is
    off then because the clear switched it off, and the pick-up text itself switches it on again. Never raises."""
    try:
        from . import recycle  # lazily: recycle imports this module
        if not recycle.enabled():
            return False
        marker = recycle.read_marker(sid)
        cleared = util.num(marker.get('cleared_at'))
        return (cleared is not None and util.num(marker.get('picked_up_at')) is None and marker.get('declined_at') is None
                and not marker.get('error') and 0 <= now - cleared < settings.RECYCLE['pickup_deadline_min'] * 60)
    except Exception:
        return False


def digest(rows):
    return hashlib.sha256(','.join(r['session_id'] for r in rows).encode()).hexdigest()[:16]


def events(project):
    """[`RCOFF <n> <ids>`] once per distinct set of sessions that stay off; [] when there is none, the option is off or the
    project is paused. Never raises."""
    try:
        from . import cloud  # lazily: cloud imports this package's lock module
        if not settings.RC_ALWAYS or providers.pause_of(project.get('checkout')) or providers.fallback_of():
            return []
        lock = lock_mod.Store().read(project['key'])
        if not lock or not eligible(lock):
            return []
        rows = off_rows(project['key'])
        if not rows:
            return []
        ids = ','.join(r['session_id'] for r in rows)
        return cloud.announce_once(project['key'], 'rcoff', [(digest(rows), f'RCOFF {len(rows)} {ids}')], ANNOUNCE_ONCE_S)
    except Exception:
        util.hook_log('wait-errors.log', 'rc.events failed: ' + repr(sys.exc_info()[1])[:300])
        return []


def stop_block(owner, local):
    """Stop-hook reason for a lock owner whose project has sessions that stay without Remote Control, or ''. Each
    distinct set blocks at most STOP_BLOCKS_MAX times, so an app that refuses never loops the supervisor. A paused project
    is skipped. Never raises."""
    try:
        if not settings.RC_ALWAYS or os.environ.get(NO_RC_ENV) or not eligible(owner):
            return ''
        rows = off_rows(owner.get('key'))
        if not rows:
            return ''
        key, sig = owner.get('key'), digest(rows)
        with state_locked() as data:
            block = data['blocks'].get(key)
            count = block.get('count', 0) if isinstance(block, dict) and block.get('digest') == sig else 0
            if count >= STOP_BLOCKS_MAX:
                return ''
            data['blocks'][key] = {'digest': sig, 'count': count + 1}
        lines = '\n'.join(f'- {ROLE_WORDS.get(r["role"], r["role"])}, id {r["session_id"]}'
                          + (' (sin proceso: antes hay que despertarla)' if r['needs_wake'] else '') for r in rows)
        return (f'Vigilar a las sesiones de tu proyecto es responsabilidad tuya, y estas sesiones de la supervisión de '
                f'{owner.get("project")} siguen sin Remote Control más de {settings.RC_OFF_GRACE_MIN:g} minutos:\n{lines}\n'
                'Actívalo con la herramienta de la app set_remote_control (mcp__ccd_session_mgmt__set_remote_control) con '
                'enabled en true. Si la app contesta que necesita una sesión activa, escríbele esta línea exacta (la sesión es de tu '
                f'proyecto, no hace falta diálogo): «{settings.RC_WAKE_MARKER} Espera sin hacer nada; solo hace falta un '
                'proceso activo.», y repite la llamada: con proceso ya lo acepta. La marca del principio hace que su '
                'turno no se tome por una respuesta del desarrollador. '
                'Cuando lo consigas, `~/.claude/scripts/supervisor-lock rc --report <id> --state on`; si la '
                'app se niega, `~/.claude/scripts/supervisor-lock rc --declined <id>` y sigue con tu trabajo '
                f'(la tarea programada lo vuelve a intentar). Este aviso sale como mucho {STOP_BLOCKS_MAX} veces por '
                'conjunto de sesiones.')
    except Exception:
        util.hook_log('hook-errors.log', 'rc.stop_block failed: ' + repr(sys.exc_info()[1])[:300])
        return ''
