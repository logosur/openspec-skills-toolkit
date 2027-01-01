"""Status reports of a supervision: slots, snapshots, delivery state and the checks around them.

Three times a day (by default) the machine writes, for every live supervision of an active project, a short report in
plain words: a snapshot of the real state (`<slot>.json`) and its fixed rendering (`<slot>.md`, `report_render.py`),
under `<home>/reports/<key>/`. No session writes it and none can rewrite it: a reports session is only woken with the
stored text and its answer is compared with the file (`hook.py`, `revival.py`). This module holds everything that reads
the clock, the disk and the other tools; `report_render.py` is the pure half.

Every public function is safe to call from a watcher, a heartbeat or a timer: callers go through `ensure_quietly`,
which sends any error to `report-errors.log` and never changes what they print or return.
"""
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import time
import traceback
import unicodedata
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:   # Python without zoneinfo: only the machine's zone
    ZoneInfo = None

from . import (
    app_death, backlog, census, lock as lock_mod, projects, providers, report_render, session_roles, settings,
    subprojects, titles, unshown, util,
)
from helper_policy import REPORTS, active_of, enabled as helper_on   # scripts/lib: settings puts it on the path

RAISE_ENV = 'SUPERVISOR_REPORTS_RAISE'   # tests only: makes the collector raise, to prove no caller breaks
NOW_ENV = 'SUPERVISOR_REPORTS_NOW'       # tests only: an ISO time that replaces the clock of every generator
STATE_VERSION = 1
SUPERVISED_STATES = ('running', 'paused')


# ---------------------------------------------------------------- folders and state

def reports_dir(key):
    return os.path.join(util.home(), 'reports', key)


def slot_stem(slot):
    """File stem of a slot id: `2026-11-30T10:00` -> `2026-11-30T1000`."""
    return slot.replace(':', '')


def slot_path(key, slot, ext):
    return os.path.join(reports_dir(key), slot_stem(slot) + '.' + ext)


def read_slot_text(key, slot):
    try:
        with open(slot_path(key, slot, 'md'), encoding='utf-8') as fh:
            return fh.read()
    except OSError:
        return None


def read_slot_snapshot(key, slot):
    return util.read_json(slot_path(key, slot, 'json'), None)


class _FileLock:
    """An flock on `<reports dir>/<name>`; blocking by default."""

    def __init__(self, key, name, blocking=True):
        self.key, self.name, self.blocking = key, name, blocking
        self.fh = None
        self.held = False

    def __enter__(self):
        os.makedirs(reports_dir(self.key), exist_ok=True)
        self.fh = open(os.path.join(reports_dir(self.key), self.name), 'w')
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | (0 if self.blocking else fcntl.LOCK_NB))
            self.held = True
        except OSError:
            self.fh.close()
            self.fh = None
        return self

    def __exit__(self, *exc):
        if self.fh is not None:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()


def state_read(key):
    """The delivery state of a lock's reports: {'slots': {slot id: entry}}; empty when nothing was generated."""
    data = util.read_json(os.path.join(reports_dir(key), 'state.json'), None)
    if not isinstance(data, dict) or not isinstance(data.get('slots'), dict):
        return {'version': STATE_VERSION, 'slots': {}}
    return data


def state_update(key, change):
    """Read-modify-write of the state under its own short lock; `change(state)` mutates it. Returns its result."""
    with _FileLock(key, '.state.lock'):
        state = state_read(key)
        result = change(state)
        util.write_json_atomic(os.path.join(reports_dir(key), 'state.json'), state)
        return result


def log_error(text):
    try:
        util.hook_log('report-errors.log', text.rstrip())
    except OSError:
        pass


def ensure_quietly(func, *args, **kwargs):
    """Run `func` and swallow everything: a report must never change what its caller prints, returns or exits with."""
    try:
        return func(*args, **kwargs)
    except BaseException as err:   # SystemExit of a helper included: the caller's contract wins
        if isinstance(err, KeyboardInterrupt):
            raise
        log_error(traceback.format_exc())
        return None


# ---------------------------------------------------------------- slots and time

def zone():
    """The configured time zone (a `ZoneInfo`), or None for the machine's own."""
    name = settings.REPORTS['timezone']
    if name and ZoneInfo is not None:
        try:
            return ZoneInfo(name)
        except Exception:
            log_error(f'unknown reports.timezone {name!r}: the machine zone is used')
    return None


def to_epoch(naive, tz):
    """Epoch of the wall time `naive` in `tz` (None: the machine's zone). A time that does not exist (the clock jumped
    over it) becomes the first minute that does; a repeated one is its first occurrence."""
    probe = naive
    for _ in range(24 * 60):
        aware = probe.replace(tzinfo=tz) if tz is not None else probe.astimezone()
        stamp = aware.timestamp()
        if datetime.fromtimestamp(stamp, tz).replace(tzinfo=None) == probe:
            return stamp
        probe += timedelta(minutes=1)
    return naive.replace(tzinfo=timezone.utc).timestamp()


def wall(epoch, tz):
    return datetime.fromtimestamp(epoch, tz)


def slot_id(epoch, tz):
    return wall(epoch, tz).strftime('%Y-%m-%dT%H:%M')


def slots_of_day(day, tz, slots=None):
    """[(epoch, id)] of the slots of the calendar day `day` (a date), in time order, without repeats."""
    found = {}
    for text in (slots or settings.REPORTS['slots']):
        hour, minute = int(text[:2]), int(text[3:])
        epoch = to_epoch(datetime(day.year, day.month, day.day, hour, minute), tz)
        found[epoch] = slot_id(epoch, tz)
    return sorted(found.items())


def slots_around(now, tz, back_days=1, forward_days=1):
    """Every slot from `back_days` before the day of `now` to `forward_days` after it."""
    today = wall(now, tz).date()
    out = []
    for offset in range(-back_days, forward_days + 1):
        out += slots_of_day(today + timedelta(days=offset), tz)
    return sorted(set(out))


def due_slot(now, tz=None):
    """{'epoch', 'id', 'next_epoch', 'next_id'} of the newest slot whose instant has passed (`now` is epoch seconds),
    None when there is none within the last two days."""
    tz = zone() if tz is None else tz
    around = slots_around(now, tz, back_days=2, forward_days=1)
    past = [s for s in around if s[0] <= now]
    future = [s for s in around if s[0] > now]
    if not past:
        return None
    nxt = future[0] if future else (past[-1][0] + 86400, '')
    return {'epoch': past[-1][0], 'id': past[-1][1], 'next_epoch': nxt[0],
            'next_id': nxt[1] or slot_id(nxt[0], tz)}


def previous_slots(epoch, count, tz):
    """The `count` slots before the instant `epoch`, newest first."""
    around = slots_around(epoch, tz, back_days=3, forward_days=0)
    return [s for s in reversed(around) if s[0] < epoch][:count]


def clock():
    """Now, as epoch seconds; `SUPERVISOR_REPORTS_NOW` (tests only) fixes it."""
    return parse_now(os.environ.get(NOW_ENV))


def parse_now(text):
    """Epoch of a `--now` ISO time (a naive one is read in the reports zone); the real clock when absent."""
    if not text:
        return time.time()
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        util.die(f'--now: not an ISO time: {text!r}', 2)
    if moment.tzinfo is None:
        return to_epoch(moment, zone())
    return moment.timestamp()


# ---------------------------------------------------------------- what a lock is, and whether it is covered

def hold_state(owner):
    """(the pause marker of the lock's project, the provider-fallback state): both stop the wakes, never the files."""
    return providers.pause_of(owner.get('checkout')), providers.fallback_of(project=owner.get('checkout'))


def covered(owner):
    """True when reports are made for this lock at all: the option on, a lock of a live supervision. A paused project
    and a standby machine make nothing (`generating`)."""
    return bool(settings.REPORTS_ON and isinstance(owner, dict) and owner.get('key')
                and owner.get('state') in SUPERVISED_STATES)


def generating(owner):
    """True when slots are written for this lock now: covered, project not paused, machine not on standby."""
    return covered(owner) and not hold_state(owner)[0] and not providers.machine_standby()


def reports_record(owner):
    """The non-archived app record of the lock's reports session, or None."""
    sid = (owner or {}).get('reports')
    if not isinstance(sid, str) or not sid:
        return None
    try:
        return titles.app_records([sid]).get(sid)
    except Exception:
        return None


def unarchived_previous(owner):
    """The ids of `reports_previous` whose app record is still there and not archived, in order and without repeats:
    the earlier reports sessions that are left to archive. Never raises."""
    try:
        ids = []
        for sid in (owner or {}).get('reports_previous') or []:
            if isinstance(sid, str) and sid and sid not in ids:
                ids.append(sid)
        if not ids:
            return []
        records = titles.app_records(ids)
        return [sid for sid in ids if sid in records]
    except Exception:
        return []


def lacks_reports(owner, now=None):
    """True for a supervision that should have a reports session and has none: option on, lock running (any phase,
    the guard included), project not paused, no provider-fallback episode, started more than `no_reports_grace_min`
    ago, and no `reports` field or its record archived or missing. Never where the reports session is off (helper_policy):
    there nothing is missing, the supervisor shows the report."""
    if not (settings.REPORTS_ON and isinstance(owner, dict) and owner.get('state') == 'running') \
            or not helper_on(owner, REPORTS):
        return False
    paused, fallback = hold_state(owner)
    if paused or fallback:
        return False
    started = util.parse_ts(owner.get('started'))
    now = clock() if now is None else now
    if started is None or now - started <= settings.REPORTS['no_reports_grace_min'] * 60:
        return False
    return reports_record(owner) is None


reports_ids = util.reports_ids


def candidates(owner):
    """[(local id, title)] of the non-archived app sessions of the lock's scope whose title is the reports title
    (`titles.is_reports_title`: the configured one, alone or with the prefix the child rename puts in front), leaving
    out the lock's own sessions (supervisor, questions, closing) and the ones already registered. The app keeps a
    record of one session in every account folder it was synced to, so one id is one candidate. The most recently
    active first (then by id): the one adoption takes."""
    root = os.path.realpath(owner.get('checkout') or '')
    skip = {owner.get('session_id'), owner.get('mailbox'), owner.get('closer')} | set(reports_ids(owner))
    found = {}
    for rec in census.read_json_files(census.app_glob(), live_only=True):
        title, cwd, sid = rec.get('title'), rec.get('cwd'), rec.get('sessionId')
        if rec.get('isArchived') or not isinstance(title, str) or not isinstance(cwd, str) or not sid or sid in skip:
            continue
        real = os.path.realpath(cwd)
        if not root or not (real == root or real.startswith(root + os.sep) or real.startswith(root + '/')):
            continue
        if not titles.is_reports_title(title, owner) or not session_roles.title_in_lock_scope(title, owner):
            continue
        active = -(util.num(rec.get('lastActivityAt')) or 0)
        if sid not in found or (active, title) < found[sid]:
            found[sid] = (active, title)
    return [(sid, title) for sid, (active, title) in sorted(found.items(), key=lambda item: (item[1][0], item[0]))]


def hint_text(owner):
    """The text of the SIN SESIÓN DE INFORMES hint (stderr of `beat`)."""
    owner_id = owner.get('session_id')
    register = f'supervisor-lock beat --session {owner_id} --reports <local_id>'
    found = candidates(owner)
    head = ('SIN SESIÓN DE INFORMES: los informes de las 3 franjas del día no tienen sesión donde mostrarse; '
            'se generan igual y salen en la sesión supervisora hasta que exista')
    if len(found) == 1:
        sid, title = found[0]
        return f'{head}. Ya existe «{title}» ({sid}): regístrala con `{register.replace("<local_id>", sid)}`.'
    if len(found) > 1:
        sid = found[0][0]
        others = ', '.join(f'{other}' for other, _ in found[1:])
        return (f'{head}. Hay varias con ese título: la de actividad más reciente es {sid}; regístrala con '
                f'`{register.replace("<local_id>", sid)}`. Las demás ({others}) no se tocan.')
    return (f'{head}. Ábrela como sesión de nivel superior con el título «{reports_session_title(owner)}», el modelo y '
            f'el esfuerzo de la fila Messenger de la regla de modelo por rol, y regístrala con `{register}`.')


# ---------------------------------------------------------------- a full reports session (D11)

def reports_transcript(owner):
    """The main transcript of the current conversation of the reports session, else None."""
    from . import transcripts   # lazily: transcripts imports modules that import this one
    record = reports_record(owner)
    if not record or not record.get('cliSessionId'):
        return None
    return transcripts.session_files(record['cliSessionId'], record.get('cwd'))[0] or None


def context_tokens(owner):
    """Prompt tokens (input, cache read and cache creation) of the newest assistant record of the reports session, as
    the usage of that record says; None when the session, its transcript or its usage cannot be read. Never raises."""
    try:
        from . import transcripts   # lazily: transcripts imports modules that import this one
        main = reports_transcript(owner)
        if not main:
            return None
        for rec in reversed(transcripts.conv_records(main)):
            if rec.get('type') != 'assistant' or rec.get('isSidechain'):
                continue
            usage = (rec.get('message') or {}).get('usage')
            if not isinstance(usage, dict):
                continue
            total = sum(util.num(usage.get(k)) or 0 for k in
                        ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))
            return int(total) if total > 0 else None
        return None
    except Exception:
        log_error('context_tokens\n' + traceback.format_exc())
        return None


def full_session(owner):
    """(local id, prompt tokens) when the reports session is full and nobody else will clear it; None otherwise, also
    for a paused project, a standby machine, the option off and a supervision that uses no reports session. Never raises.

    Full: it has reached `full_tokens` and has also grown by `full_growth_tokens` over what it held after its first
    turn. A fresh session can be over the limit once it has loaded what it needs, and rotating that one would only open
    another just as big; so it is not full while its first turn runs either. When the first turn cannot be read the
    limit alone decides."""
    # session-recycling has no `reports` role, so a full reports session always rotates here (REPORTFULL), never there.
    try:
        if not generating(owner) or not active_of(owner, REPORTS):
            return None
        tokens = context_tokens(owner)
        if tokens is None or tokens < settings.REPORTS['full_tokens']:
            return None
        from . import ctxread   # lazily, for the same reason as transcripts
        first, running = ctxread.first_turn_state(reports_transcript(owner))
        if running or (first is not None and tokens < first + settings.REPORTS['full_growth_tokens']):
            return None
        return owner['reports'], tokens
    except Exception:
        return None


def full_hint(owner):
    """`REPORTFULL <key> <id> <ctx>` for a full reports session (stderr of `beat`); '' when it is not."""
    found = full_session(owner)
    return f'REPORTFULL {owner["key"]} {found[0]} ctx={found[1]}' if found else ''


def archive_hint(owner):
    """`REPORTARCHIVE <key> <ids>: ...` on one line when earlier reports sessions are still not archived (stderr of
    `beat`, so the supervisor that has just registered a new one archives the old ones in that same turn); '' when none
    is left. Only reads; never raises."""
    try:
        ids = unarchived_previous(owner) if generating(owner) else []
        if not ids:
            return ''
        return (f'REPORTARCHIVE {owner["key"]} {",".join(ids)}: sesiones de informes antiguas sin archivar; archívalas ya '
                f'con archive_session, sin preguntar (si la app dice «still has live work», antes set_remote_control en '
                f'false)')
    except Exception:
        return ''


def section_hint(owner):
    """`REPORTCMD <reason> <key> <slot>` for the newest slot whose project section did not come out (stderr of `beat`);
    '' when the newest slot has none. Only reads; never raises."""
    try:
        slots = state_read(owner['key'])['slots']
        newest = max(slots) if slots else None
        reason = (slots.get(newest) or {}).get('section_reason') if newest else None
        return f'REPORTCMD {reason} {owner["key"]} {newest}' if reason else ''
    except Exception:
        return ''


def adopt_one(owner):
    """The adoption (watchdog, `beat`, the watcher, the owner's developer turn): when `auto_adopt` is on and the lock
    lacks a reports session, register the candidate of `candidates` with the most recent activity under the lock's
    flock. Returns (id, title, [ids of the other candidates, left untouched]) or None."""
    if not settings.REPORTS['auto_adopt'] or not lacks_reports(owner):
        return None
    found = candidates(owner)
    if not found:
        return None
    sid, title = found[0]
    with lock_mod.Store() as store:
        current = store.read(owner['key'])
        if not current or current.get('session_id') != owner.get('session_id') or not lacks_reports(current):
            return None
        lock_mod.register_reports(current, sid)
        store.write(owner['key'], current)
    owner['reports'] = sid
    return sid, title, [other for other, _ in found[1:]]


def adoption_lines(key, adopted):
    """`REPORTS-ADOPTED <key> <id> «title»` and, with other candidates, `REPORTS-OTHERS <key> <ids>`."""
    if not adopted:
        return []
    lines = [f'REPORTS-ADOPTED {key} {adopted[0]} «{adopted[1]}»']
    if adopted[2]:
        lines.append(f'REPORTS-OTHERS {key} {" ".join(adopted[2])}')
    return lines


def project_name(owner):
    return subprojects.lock_project_name(owner, owner.get('key'))


def reports_session_title(owner):
    return settings.reports_title(owner.get('project') or owner.get('key'), subprojects.lock_label(owner))


# ---------------------------------------------------------------- the registry

def registry_file(owner):
    """The file of the lock's registry: the file itself, or the newest `SUPERVISOR-*.md` of its folder."""
    path = os.path.expanduser(str((owner or {}).get('registry') or ''))
    if not path:
        return ''
    if os.path.isdir(path):
        files = glob.glob(os.path.join(glob.escape(path), 'SUPERVISOR-*.md'))
        return max(files, key=util.file_mtime, default='')
    return path


def registry_text(owner):
    path = registry_file(owner)
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read(2_000_000)
    except OSError:
        return ''


def registry_sha(owner):
    import hashlib
    return hashlib.sha256(registry_text(owner).encode('utf-8')).hexdigest()[:16]


def _sections(text):
    """{folded heading words: [lines]} of a registry, by its `## ` headings."""
    out, name = {}, None
    for line in re.sub(r'<!--.*?-->', '', text, flags=re.S).split('\n'):
        if line.startswith('## '):
            name = report_render.fold(line[3:])
            out[name] = []
        elif name is not None:
            out[name].append(line)
    return out


def _find(sections, prefix):
    for name, lines in sections.items():
        if name.startswith(prefix):
            return lines
    return None


def _table(lines):
    """(header cells, [row cells]) of the first markdown table of `lines`; rows without a visible cell are dropped."""
    header, rows = None, []
    for line in lines or []:
        line = line.strip()
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if all(re.fullmatch(r':?-{2,}:?', c) or not c for c in cells) and any(cells):
            continue
        if header is None:
            header = cells
            continue
        if any(cells) and not all(re.fullmatch(r'<[^>]*>', c) or not c for c in cells):
            rows.append(cells)
    return header, rows


def _column(header, rows, *names):
    folded = [report_render.fold(h) for h in (header or [])]
    for name in names:
        for i, h in enumerate(folded):
            if h.startswith(name):
                return [r[i] if i < len(r) else '' for r in rows]
    return [''] * len(rows)


def parse_registry(text):
    """{'goal', 'objectives': [{objective, criterion, state}], 'in_flight': [{unit, state}], 'steps': [str],
    'has_table': bool} read from the registry text; every part may be empty."""
    sections = _sections(text or '')
    meta = ' '.join(l.strip() for l in (_find(sections, 'meta') or []) if l.strip() and not l.strip().startswith('|'))
    header, rows = _table(_find(sections, 'objetivos'))
    objectives = [{'objective': o, 'criterion': c, 'state': s}
                  for o, c, s in zip(_column(header, rows, 'objetivo'), _column(header, rows, 'criterio'),
                                     _column(header, rows, 'estado')) if o]
    fheader, frows = _table(_find(sections, 'trabajo en vuelo'))
    flight = [{'unit': u, 'state': s}
              for u, s in zip(_column(fheader, frows, 'unidad'), _column(fheader, frows, 'estado')) if u
              and not report_render.fold(s).startswith(('hecho', 'terminad', 'cerrad', 'archivad'))]
    iheader, irows = _table(_find(sections, 'integracion y despliegue'))
    steps = []
    for step, result in zip(_column(iheader, irows, 'paso'), _column(iheader, irows, 'resultado')):
        if step:
            steps.append(f'{step} — {result}' if result else step)
    return {'goal': meta, 'objectives': objectives, 'in_flight': flight, 'steps': steps,
            'has_table': header is not None}


NO_UNIT_WORDS = 'trabajo anotado sin descripción en palabras'


def composed_registry(parsed, limit):
    """The registry cells as the report prints them (the composer's half of D6): every printed cell through
    `report_render.readable` (loose codes omitted, long text cut with sense); a canonical state kept raw, because the
    renderer replaces it by fixed words; the work in flight without its ids. Returns (goal, objective rows, in-flight
    rows, [(where, raw, shown)] of each printed objective cell). Collect and lint both read it, so the lint judges
    exactly what he will read."""
    cells = []
    goal = report_render.readable(parsed['goal'], limit) if parsed['goal'] else ''
    if parsed['goal']:
        cells.append(('goal', parsed['goal'], goal))
    rows = []
    for i, row in enumerate(parsed['objectives'], 1):
        objective = report_render.readable(row['objective'], limit)
        criterion = report_render.readable(row['criterion'], limit)
        canonical = report_render.state_is_canonical(row['state'])
        state = row['state'] if canonical else report_render.readable(row['state'], limit)
        rows.append({'objective': objective, 'criterion': criterion, 'state': state})
        cells.append((f'objective {i}', row['objective'], objective))
        if not report_render.objective_state(row['state'])[1]:   # a done objective does not print its criterion
            cells.append((f'criterion {i}', row['criterion'], criterion))
        if not canonical:
            cells.append((f'state {i}', row['state'], state))
    flight = []
    for f in parsed['in_flight']:
        unit, state = report_render.readable(f['unit'], 120), report_render.readable(f['state'], 80)
        if not unit:
            unit, state = state or NO_UNIT_WORDS, ''
        flight.append({'unit': unit, 'state': state})
    return goal, rows, flight, cells


# ---------------------------------------------------------------- collecting the snapshot

def _app_deaths(due, now, tz):
    """The deaths of the app (the record `app-relaunch` keeps) since the previous slot, as the plain values the report
    prints: [{'at', 'back', 'cause', 'by'}] with the times as HH:MM in the report's zone. [] when there are none or
    nothing records them."""
    before = previous_slots(due['epoch'], 1, tz)
    start = before[0][0] if before else due['epoch'] - 86400
    return [app_death.facts(death, tz) for death in app_death.between(start, now)]


def _heavy_items(project):
    """[{'kind', 'label', 'place', 'minutes'}] of the project's jobs, or None when heavy-job cannot be read."""
    from . import machine_queue
    state = providers.heavy_job_state()
    if not isinstance(state, dict):
        return None
    queued, holders, _, waiting = machine_queue.heavy_job_items(project, state)
    order = [id(q) for q, _ in waiting]
    out = [{'kind': 'queued', 'label': report_render.plain(q.get('label') or 'trabajo sin nombre'),
            'place': order.index(id(q)) + 1 if id(q) in order else 1, 'minutes': int(waited // 60)}
           for q, waited in queued]
    out += [{'kind': 'holding', 'label': report_render.plain(j.get('label') or 'trabajo sin nombre'),
             'place': None, 'minutes': int(held // 60)} for j, held in holders]
    return out


CLOUD_WORDS = {'RUNNER': 'trabajando', 'WORKING': 'trabajando', 'RECENT': 'con actividad reciente',
               'HUNG': 'sin dar señales', 'WAITING': 'esperando una respuesta', 'CHECK': 'parada', 'HOLD': 'parada'}


def _justified(owner, now):
    """Long work that goes on until an hour that somebody gave, with the reason (`bounded/owner.py`)."""
    from .bounded import owner as bounded
    return [{'title': report_render.clip(report_render.plain(w['title']), 90), 'until': time.strftime('%H:%M', time.localtime(w['until'])),
             'reason': report_render.clip(report_render.plain(w['reason']), 160),
             **({'order': report_render.clip(report_render.plain(w['order']['text']), 300),
                 'ordered': time.strftime('%H:%M', time.localtime(w['order']['at']))} if w['order'] else {})}
            for w in bounded.justified(owner['key'], now)]


def _unstopped(owner, now):
    """Work past all its time, or that nobody decided, and that goes on after the owner was told."""
    from .bounded import owner as bounded
    return [{'title': report_render.clip(report_render.plain(w['title']), 90), 'at': time.strftime('%H:%M', time.localtime(w['at']))}
            for w in bounded.unstopped(owner['key'], now)]


def _cut(owner, now):
    """Work that was cut with a session that is not there any more."""
    from .bounded import owner as bounded
    return [{'title': report_render.clip(report_render.plain(w['title']), 90), 'at': time.strftime('%H:%M', time.localtime(w['at']))}
            for w in bounded.cut(owner['key'], now)]


def _resting_runner(row):
    """A cloud-tests runner with no run sent to it and no turn running: nothing of the queue, so not listed."""
    return row.get('verdict') == 'RUNNER' and not (row.get('busy') or row.get('worker') == 'running'
                                                   or row.get('bucket') == 'working')


def _cloud_items(project):
    from . import cloud
    rows, _ = cloud.cloud_rows(project)
    if rows is None:
        return None
    return [{'state': CLOUD_WORDS.get(r.get('verdict'), 'parada'),
             'title': report_render.plain(r.get('title') or 'sesión sin nombre')}
            for r in rows if not _resting_runner(r)]


def _asks(owner, project):
    """presented/unpresented questions of the project's ask-queue, or None when the queue is not installed."""
    queue = providers.ask_queue_module()
    scope = subprojects.queue_scope(project)
    root = queue.project_root(project['checkout'])
    items = [i for i in queue.read_items(queue.queue_path(root)) if queue.in_scope(i, scope)]
    presented = [report_render.clip(report_render.plain(i.get('question')), 160) for i in items
                 if i.get('status') == 'asked']
    unpresented = sum(1 for i in items if i.get('status') == 'open')
    mailbox_title = settings.questions_title(owner.get('project') or owner.get('key'), subprojects.lock_label(owner))
    return {'presented': presented, 'unpresented': unpresented, 'questions_title': mailbox_title}


def _last_commit(owner):
    """Newest commit of the branch the project integrates into: the checkout may sit on another, older branch."""
    checkout = owner.get('checkout')
    if not checkout or not os.path.isdir(checkout):
        return None
    ref = backlog.integration_ref(checkout) or 'HEAD'
    out = subprocess.run(['git', '-C', checkout, 'log', '-1', '--format=%s%x1f%cI', ref, '--'], capture_output=True,
                         text=True, timeout=20).stdout.strip()
    if '\x1f' not in out:
        return None
    subject, stamp = out.split('\x1f', 1)
    return {'subject': report_render.clip(report_render.plain(subject), 120), 'date': stamp[:10]}


def _sessions(owner, project, now):
    rows = census.open_sessions(project, owner)
    out = []
    for row in rows:
        if not row.get('live') and not row.get('app'):
            continue
        idle = row.get('idle_s')
        out.append({'title': report_render.clip(report_render.plain(row.get('title') or 'sesión sin nombre'), 90),
                    'working': bool(row.get('live') and row.get('status') == 'busy'),
                    'idle_min': int((idle or 0) // 60)})
    return sorted(out, key=lambda s: (not s['working'], s['idle_min'], s['title']))


def _supervision(owner, now):
    stale = lock_mod.is_stale(owner)
    paused = owner.get('state') == 'paused'
    state = ('stale' if stale else 'paused' if paused
             else 'guard' if str(owner.get('phase') or '').lower().startswith('guardia') else 'working')
    beat = util.parse_ts(owner.get('heartbeat'))
    return {'state': state, 'heartbeat': wall(beat, zone()).strftime('%H:%M') if beat else None,
            'reports_session': reports_record(owner) is not None,
            **({} if helper_on(owner, REPORTS) else {'reports_off': True})}   # off: having none is not a fault to tell


def _notes(owner, key, slot_epoch, tz):
    """The earlier slots of this lock the developer did not get, with why: [{'time', 'kind', 'reason'}]."""
    started = util.parse_ts(owner.get('started')) or 0
    state = state_read(key)
    notes = []
    for epoch, sid in reversed(previous_slots(slot_epoch, len(settings.REPORTS['slots']), tz)):
        if epoch < started:
            continue
        entry = state['slots'].get(sid)
        if entry is None:
            continue   # never generated (a machine switched off, a pause): nothing to say; `report --status` still shows MISSED
        elif entry.get('status') in ('superseded', 'giveup'):
            notes.append({'time': sid[11:], 'kind': 'undelivered', 'reason': entry.get('reason') or 'held'})
    return notes


def skipped_by_pause(owner, epoch):
    """True when the project was paused at `epoch`, by the optional project-pause history. Unknown reads as no."""
    try:
        base = lock_mod.base_key_of(owner)
        marker = hold_state(owner)[0]
        if marker and (util.parse_ts(marker.get('paused_at')) or 0) <= epoch:
            return True
        folder = os.environ.get('PROJECT_PAUSE_HOME') or os.path.expanduser('~/.claude/state/project-pause')
        for path in glob.glob(os.path.join(glob.escape(folder), 'history', glob.escape(base) + '-*.json')):
            data = util.read_json(path, {})
            begin, end = util.parse_ts(data.get('paused_at')), util.parse_ts(data.get('resumed_at'))
            if begin is not None and end is not None and begin <= epoch <= end:
                return True
    except Exception:
        return False
    return False


def project_section(owner, slot, now):
    """(section dict or None, reason or None): the project's own section from its override, run under the rails."""
    try:
        from . import report_sections
    except ImportError:   # the runner of the project's sections is optional until a project declares one
        return None, None
    return report_sections.run(owner, slot, now)


def collect(owner, due, now, cloud_enabled=True):
    """The snapshot of a slot: every value the report prints, already formatted, from the real state. Each source has
    its own try: an absent one is recorded as absent and never raised."""
    if os.environ.get(RAISE_ENV):
        raise RuntimeError('collector forced to fail (test)')
    tz = zone()
    key = owner['key']
    limits = {k: settings.REPORTS[k] for k in ('max_items', 'max_chars', 'objective_max_chars')}
    when, nxt = wall(due['epoch'], tz), wall(due['next_epoch'], tz)
    snap = {'version': report_render.VERSION, 'project': project_name(owner), 'slot': due['id'], 'limits': limits,
            'when': {'weekday': report_render.WEEKDAYS[when.weekday()], 'day': when.day,
                     'month': report_render.MONTHS[when.month - 1], 'time': when.strftime('%H:%M')},
            'next': {'weekday': report_render.WEEKDAYS[nxt.weekday()], 'time': nxt.strftime('%H:%M')},
            'data_time': wall(now, tz).strftime('%H:%M')}
    project = None
    try:
        project = projects.project_of_lock(owner)
    except BaseException:
        project = None
    registry = {'goal': '', 'objectives': [], 'in_flight': [], 'steps': [], 'has_table': False}
    try:
        registry = parse_registry(registry_text(owner))
    except Exception:
        log_error(traceback.format_exc())
    goal, rows, flight, _ = composed_registry(registry, limits['objective_max_chars'])
    snap['objectives'] = {'goal': goal, 'rows': rows}

    def source(func, default):
        try:
            return func()
        except BaseException:
            log_error(f'source of {key} failed\n' + traceback.format_exc())
            return default
    snap['work'] = {'sessions': source(lambda: _sessions(owner, project, now), []) if project else [],
                    'in_flight': flight}
    long = source(lambda: _justified(owner, now), [])
    if long:
        snap['work']['justified'] = long   # only when there is something: without it the snapshot is as before
    failed = source(lambda: _unstopped(owner, now), [])
    if failed:
        snap['work']['unstopped'] = failed
    lost = source(lambda: _cut(owner, now), [])
    if lost:
        snap['work']['cut'] = lost
    snap['queue'] = {'heavy': source(lambda: _heavy_items(project), None) if project else None,
                     'cloud': source(lambda: _cloud_items(project), None) if project and cloud_enabled else None}
    deaths = source(lambda: _app_deaths(due, now, tz), [])
    if deaths:
        snap['queue']['app_deaths'] = deaths   # only when there is something: without app-relaunch the snapshot is as before
    snap['asks'] = source(lambda: _asks(owner, project), None) if project else None
    shown = source(lambda: len(unshown.peek(project)), 0) if project else 0
    if shown:
        snap['unshown'] = shown   # only when there is something: a snapshot without the key renders as it always did
    snap['integration'] = {'last_commit': source(lambda: _last_commit(owner), None),
                           'last_step': report_render.clip(report_render.plain(registry['steps'][-1]), 200)
                           if registry['steps'] else None}
    snap['supervision'] = source(lambda: _supervision(owner, now), {'state': 'none', 'heartbeat': None,
                                                                   'reports_session': False})
    snap['notes'] = source(lambda: _notes(owner, key, due['epoch'], tz), [])
    section, why = source(lambda: project_section(owner, due, now), (None, None))
    snap['project_section'] = section
    if why:
        snap['section_reason'] = why   # why the project's section is missing or failed: `ensure_one` prints REPORTCMD
    return snap


# ---------------------------------------------------------------- generating

def undelivered_reason(owner, entry):
    """Why a slot is not in the developer's hands: off, no-session, archived, declined, giveup, wrong-text, or None when it
    only waits for its turn (or for the account's usage)."""
    if not helper_on(owner, REPORTS):
        return 'off'
    if not owner.get('reports'):
        return 'declined' if owner.get('reports_declined_at') else 'no-session'
    if reports_record(owner) is None:
        return 'archived'
    if entry and entry.get('status') == 'giveup':
        return 'giveup'
    if entry and entry.get('failures'):
        return 'wrong-text'
    return None


def due_slots(owner, now):
    """[(slot id, reason)] of the slots the reports session cannot deliver: generated (or given up), unpublished,
    `deliver_grace_min` after their instant, with a reason of `undelivered_reason`. Oldest first. Empty while the lock
    generates nothing (paused project, standby machine, option off). Never raises."""
    try:
        if not generating(owner):
            return []
        grace = settings.REPORTS['deliver_grace_min'] * 60
        found = []
        for sid, entry in sorted(state_read(owner['key'])['slots'].items()):
            if entry.get('status') not in ('generated', 'giveup') or now - (util.num(entry.get('instant')) or now) < grace:
                continue
            reason = undelivered_reason(owner, entry)
            if reason:
                found.append((sid, reason))
        return found
    except Exception:
        log_error('due_slots\n' + traceback.format_exc())
        return []


NO_SESSION_REASONS = ('off', 'no-session', 'archived', 'declined')   # no usable reports session: only the supervisor is left


def waking_slots(due):
    """The `due_slots` that may wake a supervisor with `REPORTDUE`: those whose reports session exists and failed. A
    slot with no usable session waits for the supervisor's next natural turn unless `wake_supervisor_without_session`."""
    if settings.REPORTS['wake_supervisor_without_session']:
        return list(due)
    return [(slot, why) for slot, why in due if why not in NO_SESSION_REASONS]


REASON_WORDS = {
    'off': 'aquí no se usa sesión de informes, lo enseñas tú',
    'no-session': 'la supervisión no tiene sesión de informes',
    'archived': 'la sesión de informes está archivada o ya no existe',
    'declined': 'la app se negó a abrir la sesión de informes',
    'giveup': 'la sesión de informes no contestó con el informe tras varios intentos',
    'wrong-text': 'la sesión de informes contestó con un texto que no era el informe',
}


def unseen_slots(owner, now):
    """[(slot id, reason)] of the slots still unpublished `notify_after_min` after their instant (rung 3 of the ladder):
    generated or given up, whatever the reason; the reason is `undelivered_reason` or 'pending'. Oldest first. Empty
    while the lock generates nothing. Never raises."""
    try:
        if not generating(owner):
            return []
        limit = settings.REPORTS['notify_after_min'] * 60
        return [(sid, undelivered_reason(owner, entry) or 'pending')
                for sid, entry in sorted(state_read(owner['key'])['slots'].items())
                if entry.get('status') in ('generated', 'giveup') and now - (util.num(entry.get('instant')) or now) >= limit]
    except Exception:
        log_error('unseen_slots\n' + traceback.format_exc())
        return []


def notice_path():
    """The machine's record of the last report turn a desktop notice was sent for (rung 3 is one notice per turn)."""
    return os.path.join(util.home(), 'report-notice.json')


def noticed_turn():
    return (util.read_json(notice_path(), {}) or {}).get('turn')


def record_noticed(turn, now):
    os.makedirs(os.path.dirname(notice_path()), exist_ok=True)
    util.write_json_atomic(notice_path(), {'turn': turn, 'at': now})


def turn_notice(turn, items):
    """(title, text) of the one desktop notice of a report turn for the whole machine: how many projects have a report
    he has not seen, which ones, and which of them have no reports session (their report waits in the supervisor; where
    the reports session is off nothing says that one is missing)."""
    hour = turn[11:16]
    names = sorted({project_name(owner) for owner, _, _ in items})
    lonely = sorted({project_name(owner) for owner, _, why in items if why in NO_SESSION_REASONS})
    many = len(names) != 1
    text = (f'{len(names)} {"proyectos tienen" if many else "proyecto tiene"} un informe que aún no has visto: '
            f'{", ".join(names)}.')
    off = sorted({project_name(owner) for owner, _, why in items if why == 'off'})
    missing = [name for name in lonely if name not in off]
    where = (f'en la sesión supervisora en cuanto vuelva a trabajar; para verlo ya, escribe en ella «enséñame el informe de '
             f'las {hour}».')
    if missing:
        text += f' Sin sesión de informes: {", ".join(missing)}. Su informe sale {where}'
    if off:
        text += f' El informe de {", ".join(off)} sale {"también " if missing else ""}{where}'
    if len(lonely) < len(names):
        text += ' Los demás están en la sesión de informes de cada proyecto.'
    return f'Informes de estado de las {hour}', text


def mark_notified(key, slot, now):
    """Stamp `notified_at` once per slot; True when this call was the first (the notice is sent by that caller)."""
    def change(state):
        entry = state['slots'].get(slot)
        if entry is None or entry.get('notified_at'):
            return False
        entry['notified_at'] = now
        return True
    return state_update(key, change)


def mark_published(key, slot, by, now):
    """Record that the developer has the slot's report: status `published`, `published_at`, `published_by`."""
    def change(state):
        entry = state['slots'].get(slot)
        if entry is None or entry.get('status') == 'published':
            return False
        entry.update(status='published', published_at=now, published_by=by)
        return True
    return state_update(key, change)


def wake_message(owner, slot):
    """The text the reports session is woken with (D7): the marker, one line with the project and the hour, the
    instruction, and the stored report between two `---` lines. None when the slot has no stored text."""
    text = read_slot_text(owner['key'], slot)
    if text is None:
        return None
    return (f'{settings.REPORTS_MARKER} {project_name(owner)}, informe de las {slot[11:16]}. Responde solo con el texto '
            f'que va entre las dos líneas «---», tal cual, sin añadir ni quitar nada y sin usar herramientas.\n---\n'
            f'{text.rstrip(chr(10))}\n---')


def wake_body(message):
    """The report inside a wake message: what lies between its first `---` line and its last. '' when it has none."""
    lines = str(message or '').split('\n')
    marks = [i for i, line in enumerate(lines) if line.strip() == '---']
    if len(marks) < 2:
        return ''
    return '\n'.join(lines[marks[0] + 1:marks[-1]])


def plan_wake(owner, now, busy):
    """What `revive` does for the newest slot of one lock: ('plan', slot, attempt, message), ('giveup', slot),
    ('wait', slot, minutes), ('busy', slot) or None (nothing to deliver). A plan counts nothing: `count_attempt` does,
    once the wake has passed every hold. The caller holds the revive lock. Never raises."""
    try:
        key, cfg = owner['key'], settings.REPORTS
        slot, entry = newest_generated(state_read(key))
        if slot is None or entry.get('status') != 'generated':
            return None
        if busy:
            return ('busy', slot)
        attempts, last = int(entry.get('attempts') or 0), util.num(entry.get('planned_at')) or 0
        since = now - last
        if attempts and since < cfg['retry_min'] * 60:
            return ('wait', slot, int(since / 60))
        if attempts >= cfg['max_attempts']:
            state_update(key, lambda state: state['slots'][slot].update(status='giveup', giveup_at=now))
            return ('giveup', slot)
        message = wake_message(owner, slot)
        if message is None:
            return None
        return ('plan', slot, attempts + 1, message)
    except Exception:
        log_error('plan_wake\n' + traceback.format_exc())
        return None


def count_attempt(key, slot, now):
    """One attempt on the slot, for a planned wake that no hold took back and is handed to the sender. Never raises."""
    def change(state):
        entry = state['slots'][slot]
        entry.update(attempts=int(entry.get('attempts') or 0) + 1, planned_at=now)
    try:
        state_update(key, change)
    except Exception:
        log_error('count_attempt\n' + traceback.format_exc())


def prune(key, now):
    """Drop the files and entries of slots older than `keep_days`. Under the state lock."""
    cutoff = now - settings.REPORTS['keep_days'] * 86400

    def change(state):
        for sid in [s for s, e in state['slots'].items() if (util.num(e.get('instant')) or 0) < cutoff]:
            state['slots'].pop(sid, None)
            for ext in ('md', 'json'):
                try:
                    os.remove(slot_path(key, sid, ext))
                except OSError:
                    pass
    state_update(key, change)


def supersede_older(owner, key, newest_sid):
    """Mark every older unpublished slot `superseded`, with the reason it was left (so the newer report can name it)."""
    def change(state):
        for sid, entry in state['slots'].items():
            if sid != newest_sid and entry.get('status') in ('generated', 'giveup') and sid < newest_sid:
                entry['reason'] = undelivered_reason(owner, entry) or ('giveup' if entry.get('status') == 'giveup'
                                                                      else 'held')
                entry['status'] = 'superseded'
                entry['superseded_by'] = newest_sid
    state_update(key, change)


def ensure_one(owner, now, force_dir=None, cloud_enabled=True):
    """Write the newest due slot of one lock if it is missing and still inside its generation window. Returns the
    lines to print (`GENERATED <key> <slot>`), none when nothing was written."""
    if not generating(owner):
        return []
    key = owner['key']
    due = due_slot(now)
    if not due or now - due['epoch'] > settings.REPORTS['generate_grace_min'] * 60:
        return []
    started = util.parse_ts(owner.get('started'))
    if started is not None and due['epoch'] + settings.REPORTS['generate_grace_min'] * 60 < started:
        return []   # the supervision began after this slot's window closed: nothing was missed
    if os.path.exists(slot_path(key, due['id'], 'md')):
        return []
    with _FileLock(key, '.lock', blocking=False) as gen:
        if not gen.held:
            return []   # another generator is on it
        if os.path.exists(slot_path(key, due['id'], 'md')):
            return []
        supersede_older(owner, key, due['id'])
        snapshot = collect(owner, due, now, cloud_enabled=cloud_enabled)
        text = report_render.render(snapshot)
        os.makedirs(reports_dir(key), exist_ok=True)
        # the snapshot first, the text last: a slot exists when its .md does
        util.write_json_atomic(slot_path(key, due['id'], 'json'), json.loads(json.dumps(snapshot, sort_keys=True)))
        tmp = slot_path(key, due['id'], 'md') + f'.{os.getpid()}.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.write(text)
        os.replace(tmp, slot_path(key, due['id'], 'md'))

        def change(state):
            state['slots'][due['id']] = {'instant': due['epoch'], 'generated_at': now, 'status': 'generated',
                                         'attempts': 0, 'failures': 0, 'sha': text_sha(text)}
            if snapshot.get('section_reason'):
                state['slots'][due['id']]['section_reason'] = snapshot['section_reason']
        state_update(key, change)
        prune(key, now)
    lines = [f'GENERATED {key} {due["id"]}']
    if snapshot.get('section_reason'):
        lines.append(f'REPORTCMD {snapshot["section_reason"]} {key} {due["id"]}')
    return lines


def text_sha(text):
    import hashlib
    return hashlib.sha256(report_render.normalise(text).encode('utf-8')).hexdigest()


def locks_for(session=None, every=False, key=None):
    """[(key, lock)] the command covers: every lock of the machine, the lock a session belongs to (as its supervisor,
    mailbox, closer or reports session, under any id it answers to), or the lock of one key."""
    ids = set(census.session_aliases(session)) if session else set()
    found = []
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        name = os.path.basename(path)[:-5]
        owner = util.read_json(path, None)
        if not isinstance(owner, dict):
            continue
        owner.setdefault('key', name)
        mine = {owner.get('session_id'), owner.get('mailbox'), owner.get('closer')} | set(reports_ids(owner))
        if every or (key and key == name) or (ids and ids & mine):
            found.append((name, owner))
    return found


def ensure_all(now=None):
    """`report --ensure --all` in-process: every lock of the machine. The lines it would print."""
    now = clock() if now is None else now
    lines = []
    for _, owner in locks_for(every=True):
        lines += ensure_quietly(ensure_one, owner, now) or []
    return lines


def ensure_for(owner, now=None, cloud_enabled=True):
    """The generator `beat` and the watcher call: one lock, never raises."""
    return ensure_quietly(ensure_one, owner, clock() if now is None else now, cloud_enabled=cloud_enabled) or []


# ---------------------------------------------------------------- the status of every slot

def newest_generated(state):
    """(slot id, entry) of the newest generated slot, or (None, None)."""
    if not state['slots']:
        return None, None
    sid = max(state['slots'], key=lambda s: util.num(state['slots'][s].get('instant')) or 0)
    return sid, state['slots'][sid]


def slot_status(owner, now):
    """The delivery picture of one lock: {'line': str, 'late': bool, ...}. See `report --status`."""
    key = owner['key']
    if not covered(owner):
        return {'lines': [], 'late': False}
    if hold_state(owner)[0]:
        return {'lines': [f'PAUSED {key}'], 'late': False}
    lines, late = [], False
    state = state_read(key)
    due = due_slot(now)
    started = util.parse_ts(owner.get('started')) or 0
    cfg = settings.REPORTS
    sid, entry = newest_generated(state)
    if due and due['id'] not in state['slots'] and due['epoch'] >= started - cfg['generate_grace_min'] * 60 \
            and now - due['epoch'] > cfg['generate_grace_min'] * 60 and not skipped_by_pause(owner, due['epoch']):
        lines.append(f'MISSED {key} {due["id"]}')
        late = True
    if entry is not None:
        if entry.get('status') == 'published':
            lines.append(f'OK {key} {sid} by={entry.get("published_by") or "-"}')
        else:
            reason = undelivered_reason(owner, entry) or 'pending'
            lines.append(f'DUE {key} {sid} attempts={entry.get("attempts") or 0} reason={reason}')
            if now - (util.num(entry.get('instant')) or now) >= cfg['deliver_grace_min'] * 60:
                late = True
    elif not lines:
        pending = due and due['id'] not in state['slots'] and due['epoch'] >= started - cfg['generate_grace_min'] * 60
        lines.append(f'DUE {key} {due["id"]} attempts=0 reason=generating' if pending else f'OK {key} - by=-')
    if lacks_reports(owner, now):
        lines.append(f'NOREPORTS {key}')
        late = True
    full = full_session(owner)
    if full:
        lines.append(f'FULL {key} {full[0]} ctx={full[1]}')   # a notice, never a late report
    return {'lines': lines, 'late': late, 'slot': sid, 'entry': entry}


def cmd_status_lines(owners, now):
    """(lines, exit code) of `report --status`."""
    if not settings.REPORTS_ON:
        return ['OFF'], 0
    lines, late = [], False
    for _, owner in owners:
        info = slot_status(owner, now)
        lines += info['lines']
        late = late or info['late']
    return lines, 1 if late else 0


# ---------------------------------------------------------------- lint of what a report will print

def lint_registry(owner):
    """[(kind, where, excerpt)] findings over the report as it will be composed, never over the registry as written:
    what the composer already makes readable (a canonical state with its command, a long cell cut with sense, one loose
    code omitted, the ids of the work in flight) is not a finding. Left: `no-objectives` (no table or an empty one) and
    `internal-code` for a printed objective cell that held two or more codes, or that has fewer than two words left
    once its code is omitted (the composer prints it, but it no longer says anything)."""
    parsed = parse_registry(registry_text(owner))
    found = []
    if not parsed['objectives']:
        found.append(('no-objectives', 'registry', ''))
    for where, raw, shown in composed_registry(parsed, settings.REPORTS['objective_max_chars'])[3]:
        raw = ' '.join(str(raw or '').split())
        codes = report_render.find_codes(raw)
        words = [w for w in shown.split() if re.search(r'[^\W\d_]{2,}', w)]
        if report_render.find_codes(shown) or len(codes) > 1 or (codes and len(words) < 2):
            start, end, _ = codes[0] if codes else (0, 0, '')
            found.append(('internal-code', where, report_render.clip(raw[max(0, start - 10):end + 10], 60)))
    return found


def lint_line(finding):
    kind, where, excerpt = finding
    return f'REPORTLINT {kind} {where} «{excerpt}»'


def lint_slot(key, slot):
    """[(kind, where, excerpt)] of a stored report: shape, too-long and internal codes in the renderer's own text."""
    text = read_slot_text(key, slot)
    if text is None:
        return [('missing', slot, '')]
    found = [('shape', 'report', p) for p in report_render.shape_problems(text)]
    snap = read_slot_snapshot(key, slot) or {}
    max_chars = (snap.get('limits') or {}).get('max_chars', settings.REPORTS['max_chars'])
    if len(report_render.report_body(text)) > max_chars:
        found.append(('too-long', 'report', f'{len(report_render.report_body(text))} > {max_chars}'))
    for start, end, _ in report_render.find_codes(report_render.author_free_text(text)):
        own = report_render.author_free_text(text)
        found.append(('internal-code', 'report', report_render.clip(own[max(0, start - 10):end + 10], 60)))
    return found


def verify_slot(key, slot):
    """(ok, first differing line) of re-rendering the stored snapshot against the stored text."""
    text, snap = read_slot_text(key, slot), read_slot_snapshot(key, slot)
    if text is None or snap is None:
        return False, 0
    again = report_render.render(snap)
    if again == text:
        return True, 0
    mine, theirs = again.split('\n'), text.split('\n')
    for i in range(max(len(mine), len(theirs))):
        if (mine[i] if i < len(mine) else None) != (theirs[i] if i < len(theirs) else None):
            return False, i + 1
    return False, 1


def normalised(text):
    return unicodedata.normalize('NFC', report_render.normalise(text))


# ---------------------------------------------------------------- the command

def now_due(now, tz=None):
    """A due-slot dict for the instant `now` itself, for `report` without flags (the report for now, never stored)."""
    tz = zone() if tz is None else tz
    around = [s for s in slots_around(now, tz, back_days=0, forward_days=2) if s[0] > now]
    nxt = around[0] if around else (now + 86400, slot_id(now + 86400, tz))
    return {'epoch': now, 'id': slot_id(now, tz), 'next_epoch': nxt[0], 'next_id': nxt[1]}


def slot_arg(text, key):
    """The slot id a `--show`/`--verify` argument names: an id, its file stem, or `latest`; None when it is unknown."""
    if text == 'latest':
        return newest_generated(state_read(key))[0]
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{4}', text or ''):
        text = text[:13] + ':' + text[13:]
    return text if os.path.exists(slot_path(key, text, 'md')) else None


def selected_locks(args):
    if getattr(args, 'all', False):
        return locks_for(every=True)
    if getattr(args, 'session', None):
        return locks_for(session=args.session)
    from . import projects as projects_mod
    project = projects_mod.resolve_supervision(args.dir, None, None)
    return locks_for(key=project['key'])


def cmd_report(args):
    now = parse_now(getattr(args, 'now', None))
    modes = [m for m in ('ensure', 'status', 'show', 'verify', 'lint') if getattr(args, m, None)]
    if len(modes) > 1:
        util.die('report: choose one of --ensure, --status, --show, --verify, --lint', 2)
    mode = modes[0] if modes else 'now'
    if mode == 'status' and not getattr(args, 'session', None) and not args.all:
        args.all = True
    if mode == 'ensure' and not getattr(args, 'session', None) and not args.all:
        args.all = True
    if not settings.REPORTS_ON:
        print('OFF')
        return 7 if mode == 'now' else 0
    owners = selected_locks(args)
    if mode == 'status':
        lines, code = cmd_status_lines(owners, now)
        if args.json:
            print(json.dumps({'ok': code == 0, 'locks': [dict(slot_status(o, now), key=k) for k, o in owners]},
                             indent=2, sort_keys=True, default=str))
        else:
            for line in lines:
                print(line)
        return code
    if mode == 'ensure':
        for _, owner in owners:
            for line in ensure_quietly(ensure_one, owner, now) or []:
                print(line)
        return 0
    if not owners:
        util.die('report: no supervision found for this session or directory', 3)
    key, owner = owners[0]
    if mode == 'now':
        if hold_state(owner)[0] or providers.machine_standby():
            print(f'PAUSED {key}')
            return 7
        text = report_render.render(collect(owner, now_due(now), now))
        sys.stdout.write(text)
        return 0
    if mode == 'lint':
        found = lint_registry(owner)
        for finding in found:
            print(lint_line(finding))
        if not found:
            print('REPORTLINT-OK')
        return 1 if found else 0
    slot = slot_arg(args.show if mode == 'show' else args.verify, key)
    if slot is None:
        if mode == 'verify':
            print('VERIFY-MISSING ' + str(getattr(args, 'verify')))
            return 1
        print(f'unknown slot {args.show!r} for {key}', file=sys.stderr)
        return 3
    if mode == 'show':
        def change(state):
            if slot in state['slots']:
                state['slots'][slot]['shown_at'] = now
        state_update(key, change)
        sys.stdout.write(read_slot_text(key, slot))
        return 0
    ok, line = verify_slot(key, slot)
    print('VERIFY-OK' if ok else f'VERIFY-DIFF {line}')
    return 0 if ok else 1
