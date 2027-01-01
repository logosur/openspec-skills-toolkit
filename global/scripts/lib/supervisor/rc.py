"""Remote Control always on for the sessions of a supervision (option `remote_control_always`).

The sessions of a supervision (its supervisor, questions session, closing session and the children the supervisor
opened) of an active project keep Remote Control switched on, so the developer can reach any of them from his phone.
Only the app can switch it on (`set_remote_control`) and only the app lists its state (`list_sessions`), and neither is
reachable from a script, so the work is shared out:

* `supervisor-lock rc --json` lists the sessions that must have it (never those of a paused project);
* the scheduled task of the app only observes: it reads the state of each with `list_sessions` and records it with
  `rc --report <id> --state on|off`. It never switches Remote Control on and never records a refusal, because in a
  session started by a schedule the app asks the developer before `set_remote_control`, and a scheduled task cannot
  tell a refusal from a dialog nobody answered;
* the supervisor switches it on: a session that stays off longer than `rc_off_grace_min` is signalled to it (`RCOFF
  <n> <ids>` in `wait`) and blocks the end of its turn, naming each session at most twice per
  `rc_block_window_min` minutes. From the supervisor the tool asks nothing. `RCOFF` is one signal per episode of
  loss (`signaled_at` of the session, cleared when it is seen recovered: on and with a process), repeated while the
  episode stays open at most once per `rc_resignal_min` minutes; a second loss signals again at once.
  `rc --declined <id>` records a real refusal the supervisor received (left alone for 24 h).

What the script computes by itself, from the CLI process files (the census column `live`): whether a session has a
process, so whether it needs a wake first (`needs_wake`; the task's `--wake` is still accepted and changes nothing).
Remote Control lives only while the session has a process, so a reported session (`on` or `off`) without a process is
`lost`: off at once, without the grace, whatever the task writes on it afterwards (after an app restart the task writes
`off` on every session, and that restarts nothing). A lost session keeps `lost_at` until an `on` report, so once woken
it still has no grace. The grace is only for a session that has a process and is off (switched off by hand).

Waking a session to give it Remote Control starts a local process, so a wake passes the machine's memory admission
(`heavy-job memory --need <rc_wake_need_pct x wakes>`) and at most `rc_wakes_per_pass` wakes are proposed in each
`rc_wake_pass_min` minutes, machine-wide: the questions session first, then the closing session, then the other
children. A session left out is `deferred` (`memory`, `cap`, `priority` or `settle`): `rc`, the census and `status`
show it, and it is neither signalled nor blocking. Sessions that have a process never wait for memory. A pass takes a
grant only for a session that will be named in that same pass, in an `RCOFF` or in an end-of-turn block: a silent pass
never uses a place of the cap.

A script never learns the Remote Control state by itself: it only knows what the app tool reported, and what the loss of
a process implies. With the option off (the toolkit's default) nothing here lists, signals or blocks.
"""
import contextlib
import fcntl
import json
import os
import shlex
import shutil
import subprocess
import sys
import time

from . import asleep, census, cold_wake, lock as lock_mod, providers, resume_admit, settings, subprojects, titles, util, wake_budget
from helper_policy import CONFIG_KEYS as OPTIONAL_HELPERS, retired_of   # scripts/lib: settings puts it on the path


STOP_BLOCKS_MAX = 2                   # Stop blocks naming one session within `rc_block_window_min` minutes
RC_POLL_S = 120                       # how often `wait` re-reads the reported states
DECLINED_WAIT_S = 24 * 3600           # after the app refused, nobody insists this long
NO_RC_ENV = 'SUPERVISOR_SELFTEST_NO_RC'   # the self-test switches the Stop gate off, as with the titles gate

ROLE_ORDER = {'supervisor': 0, 'questions': 1, 'closer': 2}   # wakes are granted in this order, children last
MEMORY_CACHE_S = RC_POLL_S           # a verdict is reused this long (one watcher poll), so the end-of-turn hook finds it
MEMORY_TIMEOUT_S = 15                 # outside a hook, `heavy-job memory` slower than this is no verdict (UNKNOWN)
HOOK_APPROVAL_TIMEOUT_S = 1.5         # the same hook asks the resume approval: no answer in time is a wait, never a grant
HOOK_MEMORY_TIMEOUT_S = 1             # in the end-of-turn hook (cut at 4 s): no fresh cache and slower than this, UNKNOWN
DEFERRED_KINDS = {'memory': 'aplazada por memoria', 'approval': 'aplazada: espera la aprobación de la reanudación',
                  'cap': 'aplazada: cupo de despertares de esta pasada',
                  'priority': 'aplazada: antes va la sesión de preguntas de otra supervisión',
                  'settle': 'aplazada: una pasada de espera a que las demás supervisiones apunten sus sesiones de preguntas'}
TOP_ROLES = ('supervisor', 'questions')   # never held back for another supervision's questions session
PENDING_WINDOWS = 3                   # a supervision's note of a pending questions session holds others back this many windows

ROLE_WORDS = {'supervisor': 'tu propia sesión (session_id "self")', 'questions': 'la sesión de preguntas',
              'closer': 'la sesión de cierre', 'reports': 'la sesión de informes',
              titles.CHILD_ROLE: 'una sesión hija'}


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
    for field in ('sessions', 'blocks', 'wakes', 'pending', 'noted'):
        if not isinstance(data.get(field), dict):
            data[field] = {}
    return data


def eligible(lock):
    """A lock whose sessions must have Remote Control: the option is on and its project is neither paused nor in
    fallback mode (a paused project is left still, Remote Control included)."""
    return bool(settings.RC_ALWAYS and lock.get('session_id') and lock.get('project')
                and not providers.pause_of(lock.get('checkout')) and not providers.fallback_of(project=lock.get('checkout')))


def sessions_of(lock, records):
    """[(role, local id)] of the supervision of `lock` that have a live app record: its supervisor, questions and closing
    session, and the children the supervisor opened (a scheduled run and an archived session are not)."""
    # a leftover helper is no child either: nothing wakes it
    out, seen = [], {retired_of(lock, role) for role in OPTIONAL_HELPERS}
    for role, sid, _ in titles.expected_titles(lock):
        if sid in records and sid not in seen:
            seen.add(sid)
            if role != titles.PREVIOUS_REPORTS_ROLE:   # an earlier reports session is only archived, never given Remote Control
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


def live_ids():
    """Local ids of the sessions that have a live CLI process: the same source and key as the census column `live`."""
    out = set()
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        sid = rec.get('hostSessionId') or rec.get('sessionId')
        if sid and census.process_alive(rec):
            out.add(sid)
    return out


def deferred_of(entry, has_process):
    """`memory`, `cap` or `priority` when the last admission left this session out and it is still without Remote
    Control: no process (a wake still to come) and no `on` report since. The mark has no expiry; a grant or an `on`
    report clears it (`admit`, `record`), and a session that has a process again is not deferred."""
    entry = entry if isinstance(entry, dict) else {}
    if has_process or entry.get('deferred') not in DEFERRED_KINDS or util.num(entry.get('deferred_at')) is None:
        return None
    return entry['deferred']


def is_lost(entry, has_process):
    """A reported session (on or off) without a process, or one that lost its process since its last `on` report
    (`lost_at`, kept until the next `on`): Remote Control lives only while the session has a process, so it is off
    whatever was reported, and the grace never applies. Writing `off` on it changes nothing."""
    entry = entry if isinstance(entry, dict) else {}
    if entry.get('state') not in ('on', 'off'):
        return False
    return not has_process or util.num(entry.get('lost_at')) is not None


def effective(entry, has_process):
    """(state, lost) of a session from what was reported and whether it has a process (`is_lost`)."""
    state = entry.get('state') if entry.get('state') in ('on', 'off') else 'unknown'
    if is_lost(entry, has_process):
        return 'off', True
    return state, False


def mark_lost(sids, now):
    """Persist `lost_at` on the reported sessions in `sids` that have no process yet, so a session woken again keeps
    counting as lost (no grace) until an `on` report clears the mark."""
    known = state_load()['sessions']
    todo = [s for s in sids if isinstance(known.get(s), dict) and known[s].get('state') in ('on', 'off')
            and util.num(known[s].get('lost_at')) is None]
    if not todo:
        return
    with state_locked() as data:
        for sid in todo:
            entry = data['sessions'].get(sid)
            if isinstance(entry, dict) and util.num(entry.get('lost_at')) is None:
                entry['lost_at'] = now


def wanted(now=None, ids=None):
    """[row] for every session that must have Remote Control, with what the app last reported about it and what the
    script knows by itself (a live process, Remote Control lost with it, a deferred wake). `ids` limits the rows, and the
    read of the app's records, to those sessions."""
    now = time.time() if now is None else now
    records = titles.app_records(sorted(set(ids)) if ids is not None else None)
    known = state_load()['sessions']
    live = live_ids()
    rows = []
    for lock in lock_mod.all_lock_files():
        if not eligible(lock):
            continue
        for role, sid in sessions_of(lock, records):
            entry = known.get(sid) or {}
            state, lost = effective(entry, sid in live)
            rows.append({'session_id': sid, 'role': role, 'lock': lock.get('key'),
                         'project': settings.scoped_project(lock.get('project'), subprojects.lock_label(lock)),
                         'state': state, 'live': sid in live, 'needs_wake': sid not in live, 'lost': lost,
                         'off_since': None if lost else entry.get('off_since'), 'declined': declined(entry, now),
                         'deferred': deferred_of(entry, sid in live)})
    return rows


def row_line(row):
    extra = ((' wake' if row['needs_wake'] else '') + (' lost' if row.get('lost') else '')
             + (' declined' if row['declined'] else '')
             + (f' deferred={row["deferred"]} ({DEFERRED_KINDS[row["deferred"]]})' if row.get('deferred') else ''))
    return f'RC {row["session_id"]} {row["role"]} {row["lock"]} state={row["state"]}{extra}'


def record(data, sid, state, row, now, args):
    """Write one report (`state` on|off) or, with state None, a refusal the supervisor received, under the caller's lock."""
    entry = data['sessions'].get(sid) if isinstance(data['sessions'].get(sid), dict) else {}
    entry.update(role=row['role'], lock=row['lock'], project=row['project'], checked_at=now)
    if state is None:
        entry['declined_at'] = now
    elif state == 'on':
        entry.update(state='on', off_since=None)
        for field in ('declined_at', 'needs_wake', 'wake_reported', 'deferred', 'deferred_at', 'lost_at'):
            entry.pop(field, None)
        if row['live']:   # on and with a process: recovered, the episode of loss is over (a later loss signals again)
            entry.pop('signaled_at', None)
    else:
        # whether it needs a wake is computed from its process (`wanted`); the task's --wake is only kept.
        # Off on a session without a process restarts nothing: it is lost (`lost_at`), with no grace.
        entry.pop('needs_wake', None)
        entry.update(state='off', wake_reported=bool(args.wake))
        if not util.num(entry.get('off_since')):
            entry['off_since'] = now
        if not row['live'] and util.num(entry.get('lost_at')) is None:
            entry['lost_at'] = now
    data['sessions'][sid] = entry


def report_items(args):
    """[(id, state)] from `--report ID [ID ...] --state on|off` or `--report ID=on ID=off ...` (both may mix); dies
    with 2 when an id has no state."""
    out = []
    for item in args.report or []:
        sid, _, state = item.partition('=')
        state = state or args.state
        if not sid or state not in ('on', 'off'):
            util.die(f'rc --report {item}: needs a state (ID=on|off, or --state on|off)', 2)
        out.append((sid, state))
    return out


def cmd_rc(args):
    """`rc [--json]`, `rc --report ID [ID ...] --state on|off [--wake]`, `rc --report ID=on|off [ID=on|off ...]`,
    `rc --declined ID`. One call reads the app's records once, only for the sessions it names."""
    now = time.time()
    if args.report and args.declined:
        util.die('rc: --report and --declined are two different calls', 2)
    if args.report or args.declined:
        items = report_items(args) if args.report else [(args.declined, None)]
        rows = {row['session_id']: row for row in wanted(now, [sid for sid, _ in items])}
        missing = [sid for sid, _ in items if sid not in rows]
        for sid in missing:
            print(f'NOT-WANTED {sid}: not a session of a supervision that must have Remote Control (the option '
                  'remote_control_always is off, its project is paused, or the session is archived)', file=sys.stderr)
        with state_locked() as data:
            for sid, state in items:
                if sid not in missing:
                    record(data, sid, state, rows[sid], now, args)
        for sid, _ in items:
            if sid not in missing:
                print(f'recorded {sid}')
        return 1 if missing else 0
    rows = wanted(now)
    with state_locked() as data:   # a session that is no longer wanted (archived, project paused, option off) is forgotten
        live = {r['session_id'] for r in rows}
        for sid in [s for s in data['sessions'] if s not in live]:
            del data['sessions'][sid]
            data['wakes'].pop(sid, None)
        for row in rows:   # lost without a process: keep counting it lost after a wake, until an `on` report
            entry = data['sessions'].get(row['session_id'])
            if row['lost'] and not row['live'] and isinstance(entry, dict) and util.num(entry.get('lost_at')) is None:
                entry['lost_at'] = now
    notes = [] if settings.RC_ALWAYS else ['remote_control_always is off (config piece supervision): nothing is wanted']
    if settings.RC_WAKES_NOTE:
        notes.append(settings.RC_WAKES_NOTE)
    if args.json:
        print(json.dumps({'enabled': settings.RC_ALWAYS, 'off_grace_min': settings.RC_OFF_GRACE_MIN,
                          'wakes_per_pass': settings.RC_WAKES_PER_PASS, 'wake_pass_min': settings.RC_WAKE_PASS_MIN,
                          'wake_need_pct': settings.RC_WAKE_NEED_PCT, 'sessions': rows, 'notes': notes},
                         ensure_ascii=False, indent=1))
        return 0
    for row in rows:
        print(row_line(row))
    for note in notes:
        print(f'NOTE {note}')
    if not rows:
        print('NONE no session needs Remote Control')
    return 0


def previous_reports_ids(key):
    """The ids in `reports_previous` of lock `key`: sessions that Remote Control never covers."""
    out = set()
    for lock in lock_mod.all_lock_files():
        if lock.get('key') == key and isinstance(lock.get('reports_previous'), list):
            out.update(i for i in lock['reports_previous'] if isinstance(i, str))
    return out


def off_rows(key, now=None, live=None):
    """The sessions of lock `key` that must get Remote Control back, before the admission of wakes: lost (no process,
    whatever was reported, or woken again since it lost it: `is_lost`, no grace), or live and reported off for longer
    than the grace (someone switched it off by hand); still wanted (a live app record), not refused in the last 24 h and, without a
    process, not left asleep by his order.
    Each row says whether it needs a wake (no live process)."""
    now = time.time() if now is None else now
    live = live_ids() if live is None else live
    entries = {}
    for sid, e in state_load()['sessions'].items():
        if not isinstance(e, dict) or e.get('lock') != key or declined(e, now):
            continue
        since = util.num(e.get('off_since'))
        if is_lost(e, sid in live):
            entries[sid] = e
        elif e.get('state') == 'off' and since is not None and now - since > settings.RC_OFF_GRACE_MIN * 60:
            entries[sid] = e
    if not entries:
        return []
    previous = previous_reports_ids(key)   # a stale entry of a session that was the reports one before the rotation
    entries = {sid: e for sid, e in entries.items() if sid not in previous}
    if not entries:
        return []
    records = titles.app_records(sorted(entries))
    rows = [{'session_id': sid, 'role': e.get('role') or titles.CHILD_ROLE, 'needs_wake': sid not in live,
             'lost': is_lost(e, sid in live)}
            for sid, e in sorted(entries.items())
            if sid in records and not records[sid].get('isArchived') and not recycle_handover(sid, now)]
    mark_lost([r['session_id'] for r in rows if r['needs_wake']], now)   # also one left asleep: it counts once he opens it
    return [r for r in rows if not (r['needs_wake'] and asleep.holds(r['session_id'], records[r['session_id']].get('cwd')))]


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


def wake_order(row):
    return (ROLE_ORDER.get(row['role'], len(ROLE_ORDER)), row['session_id'])


def heavy_job_argv():
    """The argv of `heavy-job`, or None when the memory admission is not installed ($SUPERVISOR_HEAVY_JOB empty, or no
    such program): the module `heavy-jobs` is optional, and without it there is no admission to pass."""
    cmd = os.environ.get('SUPERVISOR_HEAVY_JOB', '~/.claude/scripts/heavy-job')
    if not cmd.strip():
        return None
    argv = [os.path.expanduser(part) for part in shlex.split(cmd)]
    if not (os.path.isfile(argv[0]) or shutil.which(argv[0])):
        return None
    return argv


def cached_verdict(need, now):
    """A fresh cached verdict that answers `need`: a GO asked for at least as much, a WAIT for at most as much, or the
    same need; else None."""
    cached = state_load().get('memory')
    if not isinstance(cached, dict) or util.num(cached.get('at')) is None or util.num(cached.get('need')) is None:
        return None
    if not 0 <= now - cached['at'] < MEMORY_CACHE_S:
        return None
    verdict, asked = cached.get('verdict'), cached['need']
    if (verdict == 'GO' and asked >= need) or (verdict == 'WAIT' and asked <= need) or (
            verdict == 'UNKNOWN' and asked == need):
        return verdict
    return None


def memory_verdict(need, now=None, hook=False):
    """GO, WAIT or UNKNOWN for `need` % of the RAM, from `heavy-job memory --need`; GO without heavy-job (nothing to
    pass). A fresh cached verdict is used first (`cached_verdict`). In the end-of-turn hook (`hook`) a query without a
    fresh cache gets HOOK_MEMORY_TIMEOUT_S, and an UNKNOWN from that short query is not cached (the watcher asks again
    with the long timeout). Never raises."""
    now = time.time() if now is None else now
    argv = heavy_job_argv()
    if argv is None:
        return 'GO'
    cached = cached_verdict(need, now)
    if cached:
        return cached
    try:
        code = subprocess.run(argv + ['memory', '--need', f'{need:g}'], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=HOOK_MEMORY_TIMEOUT_S if hook else MEMORY_TIMEOUT_S).returncode
        verdict = {0: 'GO', 75: 'WAIT'}.get(code, 'UNKNOWN')
        if code == 2:   # a usage error is a setting to fix, never a silent UNKNOWN
            util.hook_log('rc.log', f'heavy-job memory --need {need:g}: usage error (exit 2); '
                          + (settings.RC_WAKES_NOTE or 'check rc_wake_need_pct and the heavy-job reserve'))
    except (OSError, subprocess.SubprocessError):
        verdict = 'UNKNOWN'
    if hook and verdict == 'UNKNOWN':
        return verdict
    with state_locked() as data:
        data['memory'] = {'at': now, 'need': need, 'verdict': verdict}
    return verdict


def live_grants(data, now, window):
    """The wakes granted in the current pass, pruned in place (never replaced by a copy): a grant counts while
    `now - stamp < window`, so a stamp a little ahead of `now` (another process took it a moment later) counts too; one
    more than a window ahead is invalid (a clock that stepped back, a bad write) and would fill a place of the cap."""
    wakes = data['wakes']
    for sid in [s for s, t in wakes.items()
                if util.num(t) is None or now - util.num(t) >= window or util.num(t) - now >= window]:
        del wakes[sid]
    return wakes


def pending_notes(data, now, window):
    """{lock key: {role: stamp}} of what each supervision still waits to wake, pruned in place: a note older than
    PENDING_WINDOWS windows, or dated in the future (a clock that stepped back, a bad write), is dropped, so a
    supervisor that died or a wrong stamp cannot hold the others back. `noted` keeps, for each supervision that has a
    note, when it first noted something to wake (kept while the notes are refreshed, dropped with them)."""
    pending, noted = data['pending'], data.setdefault('noted', {})
    for key in list(pending):
        roles = pending[key] if isinstance(pending[key], dict) else {}
        roles = {role: t for role, t in roles.items()
                 if util.num(t) is not None and 0 <= now - util.num(t) < PENDING_WINDOWS * window}
        if roles:
            pending[key] = roles
        else:
            del pending[key]
    for key in list(noted):
        if key not in pending or util.num(noted[key]) is None or util.num(noted[key]) > now:
            del noted[key]
    return pending


def decide(data, wake, now, verdict, covered, cap, window, key=None):
    """The admission itself, a pure function of the state `data` (changed in place; the caller holds the lock): {sid:
    None (granted, now or earlier in the pass) | 'memory' | 'cap' | 'priority' | 'settle'} for the rows `wake` of the
    supervision `key` (already in wake_order). At most `cap` grants live in a window machine-wide, and at most `covered`
    new ones, the number the memory verdict was asked for.

    Priority across the machine: each call notes, under the same lock, which roles of its supervision are still waiting
    (`pending`, and in `noted` since when). A wake of a lower role (closing session, children) is not granted while
    another supervision has a questions session waiting, noted less than PENDING_WINDOWS windows ago, nor while this
    supervision's own note is less than a window old (`settle`): on the first pass of the machine the others have not
    noted their questions sessions yet, and that wait gives them the time."""
    wakes = live_grants(data, now, window)
    pending = pending_notes(data, now, window)
    noted = data['noted']
    questions_elsewhere = any(k != key and 'questions' in roles for k, roles in pending.items())
    settling = key is not None and now - noted.get(key, now) < window
    room = max(0, cap - len(wakes))
    budget = min(room, covered) if verdict == 'GO' else 0
    decided = {}
    for row in wake:
        sid = row['session_id']
        if sid in wakes:
            decided[sid] = None
        elif budget and row['role'] not in TOP_ROLES and (questions_elsewhere or settling):
            decided[sid] = 'priority' if questions_elsewhere else 'settle'
        elif budget:
            wakes[sid] = now
            budget -= 1
            room -= 1
            decided[sid] = None
        else:
            decided[sid] = 'memory' if room and verdict in ('WAIT', 'UNKNOWN') else 'cap'
    if key is not None:
        waiting = {row['role']: now for row in wake if decided[row['session_id']] is not None}
        if waiting:
            pending[key] = waiting
            noted.setdefault(key, now)
        else:
            pending.pop(key, None)
            noted.pop(key, None)
    return decided


def admit(rows, now=None, key=None, hook=False):
    """The rows to propose now. A row with a process always goes. A row that needs a wake goes only when it was granted
    in the current pass, or there is room under `rc_wakes_per_pass` machine-wide and `heavy-job memory` answers GO for
    the new grants, in the order supervisor, questions, closer, children. The others are marked deferred (`memory` or
    `cap`) and left out: not a failure, not a refusal.

    `heavy-job` is asked outside the lock (it takes up to its timeout, and the verdict cache has a lock of its own), for
    the room seen without the lock; reading, deciding and writing the grants happen under one lock, with the clock read
    inside it, and never grant more than the verdict covered."""
    ready = [r for r in rows if not r['needs_wake']]
    wake = sorted((r for r in rows if r['needs_wake']), key=wake_order)
    if not wake:
        if key is not None and key in state_load()['pending']:
            with state_locked() as data:   # nothing left to wake: this supervision holds nobody back any more
                data['pending'].pop(key, None)
                data['noted'].pop(key, None)
        return rows
    window = settings.RC_WAKE_PASS_MIN * 60
    cap = int(settings.RC_WAKES_PER_PASS)
    seen = live_grants(state_load(), time.time() if now is None else now, window)
    covered = min(max(0, cap - len(seen)), len([r for r in wake if r['session_id'] not in seen]))
    verdict = memory_verdict(settings.RC_WAKE_NEED_PCT * covered, hook=hook) if covered else None
    with state_locked() as data:
        stamp = time.time() if now is None else now   # read under the lock
        first_noted = data['noted'].get(key) if key is not None and isinstance(data.get('noted'), dict) else None
        decided = decide(data, wake, stamp, verdict, covered, cap, window, key)
        for sid, kind in decided.items():
            entry = data['sessions'].get(sid)
            if not isinstance(entry, dict):
                continue
            if kind:
                entry.update(deferred=kind, deferred_at=stamp)
            else:
                entry.pop('deferred', None)
                entry.pop('deferred_at', None)
    granted = [r for r in wake if decided.get(r['session_id']) is None]
    if granted:
        # the resume approval (change resume-cost-approval) comes before the wake budget, so that a wake he has not
        # approved never spends a grant of the budget: the wake is delivered as a message, which the sender gate checks
        # again and spends, so this only looks (`--peek`); a wake it does not grant is deferred as `approval` and gives
        # its place in the pass back, exactly like a refusal of the wake budget. In the end-of-turn hook (cut at 4 s) it
        # asks with a short timeout and fails closed: an answer that does not come in time defers the wake to the next
        # pass, so the hook never names a stopped session whose resume he has not approved
        answer = resume_admit.admit('rc', [r['session_id'] for r in granted], peek=True,
                                    timeout=HOOK_APPROVAL_TIMEOUT_S if hook else None,
                                    retry_each=not hook)
        waiting = {sid for sid, verdict in (answer or {}).items() if verdict}
        if waiting:
            with state_locked() as data:
                stamp = time.time() if now is None else now
                for row in granted:
                    sid = row['session_id']
                    if sid not in waiting:
                        continue
                    data['wakes'].pop(sid, None)
                    decided[sid] = 'approval'
                    entry = data['sessions'].get(sid)
                    if isinstance(entry, dict):
                        entry.update(deferred='approval', deferred_at=stamp)
                    if key is not None:
                        data['pending'].setdefault(key, {})[row['role']] = stamp
                        data['noted'].setdefault(key, first_noted if util.num(first_noted) is not None else stamp)
            util.hook_log('rc.log', 'deferred by the resume approval ' + ','.join(sorted(waiting)))
            granted = [r for r in granted if r['session_id'] not in waiting]
    if granted:
        # then the cold-wake budget of the machine (heavy-job wake-admit): a wake it does not grant is deferred as
        # `memory` and gives its place in the pass back, so the next pass asks again and nothing is refused
        # only a cold start spends the budget: a session that got a process since the census asks for nothing
        cold = set(cold_wake.cold_only([r['session_id'] for r in granted]))
        answer = wake_budget.admit('rc', [r['session_id'] for r in granted if r['session_id'] in cold],
                                   timeout=HOOK_MEMORY_TIMEOUT_S if hook else None)
        refused = {sid for sid, reason in (answer or {}).items() if reason}
        if refused:
            with state_locked() as data:
                stamp = time.time() if now is None else now
                for row in granted:
                    sid = row['session_id']
                    if sid not in refused:
                        continue
                    data['wakes'].pop(sid, None)
                    decided[sid] = 'memory'
                    entry = data['sessions'].get(sid)
                    if isinstance(entry, dict):
                        entry.update(deferred='memory', deferred_at=stamp)
                    if key is not None:
                        data['pending'].setdefault(key, {})[row['role']] = stamp
                        # the supervision keeps the note it had: refusing a wake must not restart its first window
                        data['noted'].setdefault(key, first_noted if util.num(first_noted) is not None else stamp)
            util.hook_log('rc.log', 'deferred by the wake budget ' + ','.join(sorted(refused)))
            granted = [r for r in granted if r['session_id'] not in refused]
    if wake and not granted:
        util.hook_log('rc.log', 'deferred ' + ','.join(f'{r["session_id"]}={decided[r["session_id"]]}' for r in wake))
    return sorted(ready + granted, key=wake_order)


def deferred_rows(key, now=None):
    """[{session_id, role, deferred}] of the sessions of lock `key` whose wake the last admission deferred and that are
    still without a process (`deferred_of`)."""
    live = live_ids()
    out = []
    for sid, e in sorted(state_load()['sessions'].items()):
        if isinstance(e, dict) and e.get('lock') == key and deferred_of(e, sid in live):
            out.append({'session_id': sid, 'role': e.get('role') or titles.CHILD_ROLE, 'deferred': e['deferred']})
    return out


def signal_due(entry, now):
    """Whether the session of this entry is to be named in an `RCOFF` now: its episode of loss was not signalled yet,
    or the last signal is older than `rc_resignal_min` minutes (0 never repeats it). A stamp from the future is no
    signal."""
    stamp = util.num((entry or {}).get('signaled_at'))
    if stamp is None or now < stamp:
        return True
    return settings.RC_RESIGNAL_MIN > 0 and now - stamp >= settings.RC_RESIGNAL_MIN * 60


def close_episodes(key, live):
    """A session of lock `key` seen recovered (on, with a process, no loss mark) ends its episode: its signal is
    forgotten, so a second loss is signalled at once."""
    sessions = state_load()['sessions']
    todo = [sid for sid, e in sessions.items() if isinstance(e, dict) and e.get('lock') == key and sid in live
            and e.get('signaled_at') is not None and e.get('state') == 'on' and util.num(e.get('lost_at')) is None]
    if todo:
        with state_locked() as data:
            for sid in todo:
                entry = data['sessions'].get(sid)
                if isinstance(entry, dict) and entry.get('state') == 'on' and util.num(entry.get('lost_at')) is None:
                    entry.pop('signaled_at', None)


def events(project):
    """[`RCOFF <n> <ids>`] when a session of the supervision stays without Remote Control and its episode of loss was not
    signalled yet, or its last signal is older than `rc_resignal_min`; [] when there is nothing to say, the option is off
    or the project is paused. Only the sessions to signal take part in the admission of wakes (a grant is taken only
    for a session this line names); sessions already signalled that have a process are named again in the line, but
    never one that still waits for its wake. Never raises."""
    try:
        if not settings.RC_ALWAYS or providers.pause_of(project.get('checkout')) or providers.fallback_of(project=project.get('checkout')):
            return []
        key = project['key']
        lock = lock_mod.Store().read(key)
        if not lock or not eligible(lock):
            return []
        live = live_ids()
        close_episodes(key, live)
        now = time.time()
        rows = off_rows(key, now, live)
        sessions = state_load()['sessions']
        due = [r for r in rows if signal_due(sessions.get(r['session_id']), now)]
        if not due:
            return []
        granted = admit(due, key=key)
        if not granted:
            return []
        quiet = [r for r in rows if r not in due and not r['needs_wake']]   # already signalled, with a process
        with state_locked() as data:
            stamp = time.time()
            if not any(signal_due(data['sessions'].get(r['session_id']), stamp) for r in granted):
                return []   # another call signalled them a moment ago
            named = sorted(granted + quiet, key=lambda r: r['session_id'])
            for row in named:
                entry = data['sessions'].get(row['session_id'])
                if isinstance(entry, dict):
                    entry['signaled_at'] = stamp
        return [f'RCOFF {len(named)} ' + ','.join(r['session_id'] for r in named)]
    except Exception:
        util.hook_log('wait-errors.log', 'rc.events failed: ' + repr(sys.exc_info()[1])[:300])
        return []


def recent_blocks(kept, sid, now, window):
    return [t for t in (kept.get(sid) or []) if util.num(t) is not None and 0 <= now - t < window]


def block_kept(data, key):
    kept = data['blocks'].get(key)
    return kept if isinstance(kept, dict) and 'digest' not in kept else {}   # 'digest': the count per set, before


def budget_left(data, key, rows, now, window):
    """The rows that may still block the end of the turn (each session names at most STOP_BLOCKS_MAX blocks within
    `window` seconds), without recording anything: the admission of wakes is asked only for these."""
    kept = block_kept(data, key)
    return [r for r in rows if len(recent_blocks(kept, r['session_id'], now, window)) < STOP_BLOCKS_MAX]


def budget_rows(data, key, rows, now, window):
    """The rows that may still block the end of the turn, recorded as blocked now (in place, under the caller's lock):
    each session names at most STOP_BLOCKS_MAX blocks within `window` seconds, whatever the set it comes in, so a set
    that changes (memory that goes GO and WAIT, a pass that grants and defers) never restarts the count."""
    kept = block_kept(data, key)
    stamps = {sid: recent_blocks(kept, sid, now, window) for sid, ts in kept.items() if isinstance(ts, list)}
    named = [r for r in rows if len(stamps.get(r['session_id'], [])) < STOP_BLOCKS_MAX]
    for row in named:
        stamps.setdefault(row['session_id'], []).append(now)
    data['blocks'][key] = {sid: ts for sid, ts in stamps.items() if ts}
    return named


def stop_block(owner, local):
    """Stop-hook reason for a lock owner whose project has sessions that stay without Remote Control, or ''. Each
    session is named at most STOP_BLOCKS_MAX times within `rc_block_window_min` minutes (`budget_rows`), so an app that
    refuses never loops the supervisor. A paused project is skipped. Never raises."""
    try:
        if not settings.RC_ALWAYS or os.environ.get(NO_RC_ENV) or not eligible(owner):
            return ''
        key, window, now = owner.get('key'), settings.RC_BLOCK_WINDOW_MIN * 60, time.time()
        rows = off_rows(key, now)
        rows = budget_left(state_load(), key, rows, now, window)   # a session that used its blocks takes no grant
        rows = admit(rows, key=key, hook=True) if rows else []
        if not rows:
            return ''
        with state_locked() as data:
            rows = budget_rows(data, key, rows, time.time(), window)
        if not rows:
            return ''
        lines = '\n'.join(f'- {ROLE_WORDS.get(r["role"], r["role"])}, id {r["session_id"]}'
                          + (' (sin proceso: antes hay que despertarla; ya pasó la admisión de memoria y la aprobación de la reanudación)' if r['needs_wake']
                             else '') for r in rows)
        return (f'Vigilar a las sesiones de tu proyecto es responsabilidad tuya, y estas sesiones de la supervisión de '
                f'{owner.get("project")} siguen sin Remote Control (más de {settings.RC_OFF_GRACE_MIN:g} minutos, o lo '
                f'perdieron con su proceso):\n{lines}\n'
                'Actívalo tú con la herramienta de la app set_remote_control (mcp__ccd_session_mgmt__set_remote_control) con '
                'enabled en true: desde tu sesión no pide permiso. La tarea programada de reanimación solo lo observa y '
                'nunca lo activa. Si la app contesta que necesita una sesión activa, escríbele esta línea exacta (la sesión es de tu '
                f'proyecto, no hace falta diálogo): «{settings.RC_WAKE_MARKER} Espera sin hacer nada; solo hace falta un '
                'proceso activo.», y repite la llamada: con proceso ya lo acepta. La marca del principio hace que su '
                'turno no se tome por una respuesta del desarrollador. Despierta solo las que salen aquí: las demás '
                'esperan a que haya memoria o a la siguiente pasada (`supervisor-lock rc` las muestra como aplazadas). '
                'Cuando lo consigas, `~/.claude/scripts/supervisor-lock rc --report <id> --state on`; si la '
                'app te lo niega a ti, `~/.claude/scripts/supervisor-lock rc --declined <id>` y sigue con tu trabajo. '
                f'Este aviso nombra cada sesión como mucho {STOP_BLOCKS_MAX} veces cada '
                f'{settings.RC_BLOCK_WINDOW_MIN:g} minutos.')
    except Exception:
        util.hook_log('hook-errors.log', 'rc.stop_block failed: ' + repr(sys.exc_info()[1])[:300])
        return ''
