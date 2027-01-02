"""What the root of a project has to hear about its missions (supervision-hierarchy, H7, H8, H16, H20, H25, H42, H44).

The root is the session that holds the lock of the whole project.

  findings(key, now)   everything due at this moment, read from disk: `MISSION <id> <state>`, `NOMISSION <what> <ids>`,
                       `ORDER <id> <what>` for an order of the developer that is not done (H46) and `CLOCK …` (H45)
  news(key, now)       the ones not told yet, or told with other facts
  mark(key, found)     record them as told, once their lines were printed
  settle(key, found)   the root has had its say about the callers: they are not brought again
  left_out(key)        the one line about what is left out by order
  stop_block(…)        what holds the end of a turn of the root (H16)
  ended(…)             a supervisor of a scope whose own mission is over, which may rest (H17)

What reached the main branch without a mission is a line of `root_effects` (H53), and only of it. `key` is the key of the repository. Nothing here changes a mission beyond what the watcher keeps: the print of its progress
and a pending launch that started.
"""
import hashlib
import json
import os
import shlex
import sys
import time
import traceback
from collections import namedtuple

from . import (backlog, carriers, census, closing, effort, human_turns, mission_clock, mission_cmd, mission_progress, missions,
               projects, providers, settings, subprojects, turn_budget, util, wake_policy, work_steps, lock as lock_mod)

POLL_S = 60
KEEP_S = 30 * 86400             # how long what was told about a subject that says nothing any more is remembered
ROUNDS_BEFORE_NOTICE = 3
UNDONE = {'due:order': 'no ordenó avanzar en', 'due:replace': 'no cambió a quien lleva', 'done': 'no cerró',
          'rest': 'no atendió lo que quedó de', 'stalled': 'no movió', 'waiting': 'no quitó la espera de',
          'approval': 'no te preguntó lo que frena', 'queue': 'no despejó la cola de trabajos',
          'pace': 'no recortó el gasto de la ventana de uso', 'idle': 'no movió tu pedido',
          'aside': 'no retomó tu pedido apartado',
          'waited': 'no movió lo que solo espera en', 'closed': 'no reabrió', 'parked': 'no retomó lo aparcado de'}

# `subject` is what the finding is about, `facts` what makes it another one to tell
Finding = namedtuple('Finding', 'kind subject facts text')


def watches_as_root(project, session):
    """True when `session` holds the lock of the whole project and the hierarchy applies there. The supervisor of a scope
    is not the root."""
    if not session or project.get('subproject') or not settings.hierarchy_on(project.get('checkout')):
        return False
    return (lock_mod.Store().read(project['key']) or {}).get('session_id') == session


def _log(what):
    util.hook_log('wait-errors.log', f'missions: {what}\n' + traceback.format_exc().rstrip())


def _root_view(key):
    """(lock of the root, its project) where the root has something to watch, else None."""
    owner = lock_mod.Store().read(key)
    if not owner:
        return None
    owner = dict(owner, key=key)
    try:
        project = projects.project_of_lock(owner)
    except SystemExit:
        return None
    checkout = project.get('checkout')
    if project.get('subproject') or not settings.hierarchy_on(checkout):
        return None
    if providers.pause_of(checkout) or providers.fallback_of(project=checkout):     # nobody can be launched or ordered then
        return None
    return owner, project


def _asleep_entries(checkout):
    """What the project declares asleep by the developer's order: scopes, session ids or `*`."""
    try:
        from . import asleep
    except ImportError:
        return set()
    return set(asleep.entries(checkout))


def _is_asleep(asleep, scope, ids=()):
    return bool(asleep) and ('*' in asleep or (scope or 'main') in asleep or bool(asleep & set(ids)))


def left_out(key):
    """One line about what the developer's order leaves out, or ''. It holds no turn and wakes nobody."""
    view = _root_view(key)
    entries = sorted(_asleep_entries(view[1]['checkout'])) if view else []
    return f'LEFT OUT {", ".join(entries)}: asleep by order' if entries else ''


def findings(key, now=None, clocks=True, look=True):
    now = time.time() if now is None else now
    view = _root_view(key)
    if not view:
        return []
    owner, project = view
    try:
        records = missions.all(key)
        bad = missions._scan(key)[1]
    except missions.MissionError:
        _log('the store cannot be read')
        return []
    asleep, out = _asleep_entries(project['checkout']), []
    for rec in records:
        try:
            out += _of_mission(key, rec, now, asleep)
        except Exception:       # pylint: disable=broad-except  # one record never silences the rest
            _log(rec.get('id'))
    out += _twice(records, asleep) + _loops(records, asleep)
    if bad:
        names = ', '.join(sorted(bad))
        out.append(Finding('NOMISSION', 'records', tuple(sorted(bad)), f'NOMISSION records {names}'))
    for part in (_sessions, _changes, _callers, _approvals):
        try:
            out += part(key, owner, project, records, bad, asleep, now)
        except Exception:       # pylint: disable=broad-except
            _log(part.__name__)
    out += _orders(project['checkout'], records, asleep, now, out)
    if clocks:
        try:
            out += _clocks(key, project, records, asleep, now, out)
        except Exception:       # pylint: disable=broad-except
            _log('the clocks')
    try:
        out += [Finding(*one) for one in effort.findings(key, owner, records, lambda rec: _skipped(rec, asleep), now, look)]
    except Exception:       # pylint: disable=broad-except
        _log('the budgets')
    return out


def session_findings(key, now):
    """Only the lines about the sessions of the project, which is what `own_sessions.held` reads: no clock, no queue."""
    view = _root_view(key)
    if not view:
        return []
    owner, project = view
    try:
        return _sessions(key, owner, project, missions.all(key), missions._scan(key)[1],
                         _asleep_entries(project['checkout']), now)
    except Exception:           # pylint: disable=broad-except  # a hook never fails the session
        _log('the sessions he opened')
        return []


# ------------------------------------------------------------------------------------------------------------- missions

def _of_mission(key, rec, now, asleep):
    state, mission_id = rec.get('state'), rec['id']
    carrier = missions.carrier_of(rec) or {}
    ids = census.session_aliases(carrier['id']) if carrier.get('kind') == 'session' else []
    if _is_asleep(asleep, rec.get('scope'), ids):
        return []
    if state == missions.PARKED:      # an order of his is told with the orders
        why = (rec.get('source') or {}).get('kind') != 'order' and mission_progress.parked_over(rec, now)
        return [Finding('MISSION', f'{mission_id} parked', (why,), f'MISSION {mission_id} parked past its time: {why}')] if why else []
    if state == missions.OPEN:
        found, waited = _due(key, rec, now), _waited(key, mission_id)
        out = []
        if waited >= 2:
            out.append(Finding('MISSION', f'{mission_id} waited', (waited,),
                               f'MISSION {mission_id} waited {waited} times without progress'))
        if not found:
            return out
        step, facts = found
        return [Finding('MISSION', mission_id, (step, *facts), f'MISSION {mission_id} {step}'), *out]
    if state == missions.CLOSED and _closed_unproved(rec):
        return [Finding('MISSION', f'{mission_id} unproved', (),
                        f'MISSION {mission_id} closed without proof or reason: `mission reopen` it')]
    out = []
    if state == missions.DONE:
        out.append(Finding('MISSION', mission_id, ('done',), ' '.join([f'MISSION {mission_id} done', mission_cmd._said_discarded(rec).lstrip('; ')]).strip()))
    rest = rec.get('remaining')
    if not isinstance(rest, dict) or state not in (missions.DONE, missions.CLOSED):
        return out
    # a third party that the root has not confirmed yet is not one to wait for: the rest is still its own work
    unconfirmed = rest.get('class') == 'third' and not rest.get('confirmed')
    if unconfirmed or mission_progress.rest_due(rec, now):
        facts = rest.get('what'), rest.get('who'), rest.get('next'), unconfirmed
        text = f'MISSION {mission_id} rest «{rest.get("what")}» ({rest.get("who")})'
        out.append(Finding('MISSION', f'{mission_id} rest', facts, text + (', not confirmed' if unconfirmed else '')))
    return out


def _waited(key, mission_id):
    """The waits recorded since its last progress, read after that progress was noted."""
    try:
        return ((missions.get(key, mission_id) or {}).get('progress') or {}).get('waited') or 0
    except missions.MissionError:
        return 0


def _closed_unproved(rec):
    """Closed by something other than `mission close`, which writes why or that it was proved, and with no proof either."""
    said = [one.get('what') for one in rec.get('history') or []
            if one.get('what') in ('why closed', 'closed with its finish proved', missions.OPEN)]
    return (not said or said[-1] == missions.OPEN) and bool(mission_progress.missing(rec))


def _twice(records, asleep):
    """Open missions of one session: only a hand can write it."""
    held = {}
    for rec in records:
        one = missions.carrier_of(rec) or {}
        if rec.get('state') == missions.OPEN and one.get('kind') == 'session' and not _skipped(rec, asleep):
            held.setdefault(one['id'], []).append(rec['id'])
    return [_nomission('twice', f'{session} {", ".join(sorted(ids))}') for session, ids in held.items() if len(ids) > 1]


def _loops(records, asleep):
    """Open missions that wait for each other, directly or through others."""
    waits = {}
    for rec in records:
        wait = rec.get('wait') or {}
        if rec.get('state') == missions.OPEN and wait.get('kind') == 'mission' and not _skipped(rec, asleep):
            waits[rec['id']] = wait.get('id')
    loops = set()
    for one in waits:
        path = [one]
        while waits.get(path[-1]) in waits and waits[path[-1]] not in path:
            path.append(waits[path[-1]])
        if waits.get(path[-1]) == one:
            loops.add(tuple(sorted(path)))
    return [_nomission('loop', ', '.join(loop)) for loop in sorted(loops)]


def _due(key, rec, now):
    """(step, facts) of an open mission that the root has to act on, or None."""
    rec = carriers.promote(key, rec)
    one, pending = missions.carrier_of(rec), missions.pending_of(rec)
    if pending and not one and not missions.pending_expired(rec, now):
        return None
    try:
        rec = mission_cmd._noted_progress(key, rec)[0]
    except missions.MissionError:
        _log(rec['id'])
    one, pending = missions.carrier_of(rec), missions.pending_of(rec)
    found = carriers.state(rec, now) if one or pending else None
    session = one['id'] if one and one.get('kind') == 'session' else None
    if session and found.transcript and _typed(found.transcript, now):
        return None
    allowed = settings.progress_min(rec.get('kind') or missions.SUPPORT, rec.get('repo')) * 60
    launched = _launched(rec, found)
    gone = bool(found) and carriers.gone(rec, now, found)
    if gone and found.alive is None and launched and now - launched < allowed:
        gone = False            # a new carrier answers for its own silence, not for what came before it
    if (rec.get('finish') or rec.get('kind') == missions.ANSWER) and (not found or gone or _silent(found, now)) \
            and _proved(rec):
        return 'done', ()
    if mission_progress.waiting(rec, now):
        return None
    holder = one or pending or {}
    replace = 'due:replace', (holder.get('id'), len(rec.get('past_carriers') or []))
    if gone:
        return replace
    order = util.parse_ts((rec.get('order') or {}).get('until'))
    if order:
        return None if now < order else replace
    progressed = util.parse_ts((rec.get('progress') or {}).get('at')) or 0
    wait = rec.get('wait') if isinstance(rec.get('wait'), dict) else {}
    end = util.parse_ts(wait.get('until'))
    if end and end > now:       # what it waited for is over before its limit
        end = carriers._ended_at(wait.get('kind'), str(wait.get('id') or ''))
    expired = bool(end) and end <= now and progressed < (util.parse_ts(wait.get('until')) or 0) <= now
    if not expired and now - max(progressed, launched or 0, end or 0) < allowed:
        return None
    if not one or session and found.alive is not True and costly(session, now):
        return replace
    return 'due:order', (rec['progress'].get('print'), rec['progress'].get('at'), one.get('id'))


def _typed(transcript, now):
    try:
        return human_turns.human_seen_since(transcript, now - settings.PRESENCE_MIN * 60) is not None
    except TimeoutError:
        return True             # unknown counts as present: nothing is done to a session on a guess


def _launched(rec, found):
    """When the present carrier took the mission: its launch, the end of the former one or the start of its session."""
    moments = [util.parse_ts(one.get('until')) for one in (rec.get('past_carriers') or [])[-1:]]
    moments.append(util.parse_ts((missions.pending_of(rec) or {}).get('at')))
    one = missions.carrier_of(rec) or {}
    if one.get('kind') == 'session':
        created = util.num((carriers._app_record(one['id']) or {}).get('createdAt'))
        moments.append(created / 1000 if created else None)
    elif found and found.transcript:
        moments.append(_first_ts(found.transcript))
    return max(filter(None, moments), default=None)


def _first_ts(transcript):
    try:
        with open(transcript, 'rb') as fh:
            return util.parse_ts(json.loads(fh.readline(1 << 20)).get('timestamp'))
    except (OSError, ValueError, AttributeError):
        return None


def _silent(found, now):
    last = util.file_mtime(found.transcript) if found.transcript else None
    return not last or now - last >= carriers.WRITING_S


def _proved(rec):
    return not mission_progress.missing(rec)


def _resume():
    """The modules of `resume-approval`, which live next to this package."""
    lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if lib not in sys.path:
        sys.path.append(lib)
    import resume_calibration
    import resume_cost
    import resume_ledger
    return resume_ledger, resume_cost, resume_calibration


def costly(local, now):
    """True when waking this session needs the developer's approval, or already waits for it. Read only: nothing is asked
    for (H20)."""
    try:
        ledger, cost, calibration = _resume()
        if set(census.session_aliases(local)) & set(ledger.pending()):
            return True
        cfg = cost.load()
        if not cfg['enabled']:
            return False
        from . import stopped
        info = stopped.stopped_info(local, now=now)
        if not info['stopped']:
            return False
        estimate = cost.Estimator(now=now, cfg=cfg).estimate(local, info=info)
        account, windows, _ = calibration.current_account()
        pct = calibration.max_percent(estimate['first_call']['price'], account=account, windows=windows, now=now, cfg=cfg)
        return ledger.expensive(estimate, cfg, pct, {'tokens': 0, 'count': 0})[0] is not None
    except Exception:           # pylint: disable=broad-except
        _log(f'the cost of waking {local}')
        return False


# ------------------------------------------------------------------------------------------------- orders of the developer

def _skipped(rec, asleep):
    carrier = missions.carrier_of(rec) or {}
    ids = census.session_aliases(carrier['id']) if carrier.get('kind') == 'session' else []
    return _is_asleep(asleep, rec.get('scope'), ids)


def _open_orders(records, asleep):
    """The missions that come from an order of the developer and are not over."""
    return [rec for rec in records
            if (rec.get('source') or {}).get('kind') == 'order' and rec.get('state') in (missions.OPEN, missions.PARKED)
            and not _skipped(rec, asleep)]


def _park(rec):
    """What `mission park` wrote, only to be quoted: whether a pause still holds is said by `mission_progress.park_due`."""
    return rec.get('park') if isinstance(rec.get('park'), dict) else {}


def _hour(moment):
    at = util.parse_ts(moment) if isinstance(moment, str) else moment
    return time.strftime('%H:%M', time.localtime(at)) if at else 'una hora que no se lee'


def _last_move(rec, checkout):
    """(when something of it last moved on disk, (sha, moment) of the last commit of its branch that changes a file, or
    None). Once two states of it have been noted, only their noting says when it moved: a commit date alone does not."""
    try:
        rec = missions.get(rec['key'], rec['id']) or rec       # its progress may have been noted in this same look
    except missions.MissionError:
        _log(rec['id'])
    progress, commit = rec.get('progress') or {}, None
    for name in (rec.get('branch') and f'refs/heads/{rec["branch"]}', progress.get('tip')):
        found = name and projects.git(['log', '-1', '--format=%h %ct', name, '--', '.'], rec.get('repo') or checkout)
        if found:
            sha, at = found.split()
            commit = sha, int(at)
            break
    moments = (mission_clock.dated(progress.get('at')), mission_clock.dated(rec.get('opened')),
               commit and len(progress.get('seen') or []) < 2 and commit[1])
    return max(filter(None, moments), default=None), commit


def _of_order(rec, checkout, now, said):
    mission_id, out = rec['id'], []
    if rec['state'] == missions.PARKED:
        park, why = _park(rec), mission_progress.park_due(rec, now)
        if why:
            return [Finding('ORDER', f'{mission_id} aside', (why,),
                            f'ORDER {mission_id} set aside: {why} («{park.get("why")}»)')]
        if not park.get('until'):
            return out          # his words, or a question that still waits for him, hold it
    if mission_id in said:
        return out              # it is due to be closed
    moved, commit = _last_move(rec, checkout)
    if not moved:
        return [*out, Finding('ORDER', f'{mission_id} idle', ('no date', 'deferred') if rec['state'] == missions.PARKED else ('no date',),
                              f'ORDER {mission_id} idle unknown since when: nada suyo en disco tiene fecha; mira qué hay hecho '
                              'y déjalo escrito en su misión')]
    if now - moved >= settings.order_idle_min(checkout) * 60:
        what = f'último commit {commit[0]} a las {_hour(commit[1])}' if commit else \
            f'sin avance en disco desde las {_hour(moved)}'
        out.append(Finding('ORDER', f'{mission_id} idle', (commit[0] if commit else None,),
                           f'ORDER {mission_id} idle {mission_clock._span(now - moved)}: {what}'))
    if rec['state'] == missions.PARKED:
        return [item._replace(facts=(*item.facts, 'deferred')) for item in out]
    return out


def _orders(checkout, records, asleep, now, found):
    """An order of the developer that is not done, open or set aside: why it was set aside when that has to be told, and
    how long it has not moved, whatever state was typed (H46)."""
    done = {one.subject for one in found if one.kind == 'MISSION' and one.facts[:1] == ('done',)}
    out = []
    for rec in _open_orders(records, asleep):
        try:
            out += _of_order(rec, checkout, now, done)
        except Exception:       # pylint: disable=broad-except  # one record never silences the rest
            _log(rec.get('id'))
    return out


def _aside_lines(key, checkout, now=None):
    """What the next message to him has to name: his orders set aside by somebody else's decision (H46)."""
    now = time.time() if now is None else now
    lines = []
    for rec in _open_orders(missions.all(key), _asleep_entries(checkout)):
        if rec['state'] != missions.PARKED:
            continue
        park, why = _park(rec), mission_progress.park_due(rec, now)
        if why:
            lines.append(f'«{rec["goal"]}»: {park.get("why")} (sin retomar: {why})')
        elif park.get('until'):
            lines.append(f'«{rec["goal"]}»: {park.get("why")} (se retoma a las {_hour(park["until"])})')
    return lines


# ------------------------------------------------------------------------------------------- what belongs to no mission

def _clocks(key, project, records, asleep, now, said):
    """The clock of each open mission, the queues and the pace of the usage windows (H45)."""
    # the missions that already have a step of the ladder: their clock names that step and no other
    ladder = {one.subject: one.text.split()[2] for one in said if one.kind == 'MISSION' and ' ' not in one.subject}
    return [Finding('CLOCK', *one)
            for one in mission_clock.findings(key, project['checkout'], records, lambda rec: _skipped(rec, asleep),
                                              ladder, now)]


def with_minutes(owner, reason):
    """The reason of the report block with what the report has to carry: the minutes of each mission and the orders of
    the developer that were set aside."""
    if not reason or owner.get('subproject') or not settings.hierarchy_on(owner.get('checkout')):
        return reason
    key, checkout = owner.get('key'), owner.get('checkout')
    for title, read in (('El parte lleva, por pedido, los minutos reales y los perdidos con su causa',
                         lambda: mission_clock.report_lines(key)),
                        ('Apartado de lo que pediste, que el parte nombra', lambda: _aside_lines(key, checkout))):
        try:
            lines = read()
        except Exception:       # pylint: disable=broad-except
            _log(title)
            continue
        if lines:
            reason += f'\n{title}:\n' + '\n'.join(f'- {line}' for line in lines)
    return reason


def _nomission(what, subject, facts=()):
    return Finding('NOMISSION', f'{what} {subject}', facts, f'NOMISSION {what} {subject}')


def _replaced_carrier(key, ids):
    """`handed.former_carrier`; what cannot be read replaced nobody."""
    from . import handed
    try:
        return handed.former_carrier(key, ids)
    except Exception:       # pylint: disable=broad-except
        _log(f'whom {sorted(ids)} replaced is not known')
        return None


def _hand_over(former, local, checkout):
    """The orders that give a replaced carrier's mission to the session that took over from it."""
    sid, mission = former
    return (f'sustituyó a {sid}, que lleva el cometido {mission}: `{carriers.COMMAND} mission step {mission} replace '
            f'--dir {shlex.quote(checkout)}` y pasa a {local}, que lo recibe al acabar su turno')


def carried_ports():
    """What `carried` needs of the modules this one already imports."""
    from . import carried
    return carried.Ports(census, lock_mod, providers, mission_cmd._reached,
                         lambda rec: _skipped(rec, _asleep_entries(rec.get('repo'))))


def ports():
    """What `own_sessions` needs of the modules this one already imports."""
    from . import own_sessions
    return own_sessions.Ports(census, lock_mod, projects, closing, human_turns)


def _sessions(key, owner, project, records, bad, asleep, now):
    locks = [one for one in lock_mod.all_lock_files() if lock_mod.base_key_of(one) == key]
    helpers = {one.get(field) for one in locks for field in ('mailbox', 'closer', 'reports')}
    mine = (helpers | {owner.get('session_id')}) - {None}
    replaced, out, seen = mission_cmd._replaced(locks), [], set()
    from . import own_sessions
    for row in own_sessions.with_children(ports(), project, census.collect_sessions(project, False, {}, all_scopes=True)):
        ids = [one for one in dict.fromkeys((row.get('id'), row.get('cli'))) if one]
        seen.update(ids)
        if set(ids) & mine or closing.is_helper_row(row, owner) or _is_asleep(asleep, row.get('subproject'), ids):
            continue
        if row.get('transcript') and _typed(row['transcript'], now):
            continue
        if set(ids) & replaced:
            out.append(_nomission('replaced', row['id']))
            continue
        try:
            covered = mission_cmd._covered(key, ids, row.get('cwd'), project['checkout'])
        except missions.MissionError:
            continue            # the record that cannot be read is a finding of its own
        former = None if covered else _replaced_carrier(key, ids)
        if former:
            one = _nomission('session', row['id'])
            out.append(one._replace(text=f'{one.text} {_hand_over(former, row["id"], project["checkout"])}'))
        elif not covered:
            out.append(own_sessions.own_line(
                _nomission('session', row['id']), key, row, now, ports(), project['checkout'],
                lambda row=row: mission_cmd._proposal(project, row, [row['id']], None)))
    for one in locks:
        scope = one.get('subproject')
        if not scope or one.get('session_id') in seen or _is_asleep(asleep, scope, [one.get('session_id')]):
            continue
        if not any(rec['state'] != missions.CLOSED
                   and (rec.get('scope') == scope or (rec.get('carrier') or {}).get('id') == one.get('session_id'))
                   for rec in records):
            out.append(_nomission('lock', scope))
    return out


def _changes(key, owner, project, records, bad, asleep, now):
    """One line with every active change with open tasks that no mission carries."""
    if any(raw is None or 'slug' not in raw for raw in bad.values()):
        return []               # any of them might be the one that a damaged record carries
    carried = {rec.get('slug') for rec in records if rec['state'] != missions.CLOSED or rec.get('remaining')}
    carried |= {raw.get('slug') for raw in bad.values()}
    declared, names = subprojects.declarations(project), set()
    for scope in [None, *declared]:
        if _is_asleep(asleep, scope):
            continue
        view = dict(project, subproject=scope) if declared else None
        work, _parked = backlog.backlog_state(f'{key}--{scope}' if scope else key, project['checkout'], now, view)
        names |= {item['id'] for item in work if not item.get('usage') and item['id'].split(':')[-1] not in carried}
    if not names:
        return []
    names = sorted(names)
    return [Finding('NOMISSION', 'changes', tuple(names), f'NOMISSION changes {", ".join(names)}')]


def _approvals(key, owner, project, records, bad, asleep, now):
    """What he approved and its session has not run since (H27). The root delivers it, or gives the mission to another carrier."""
    return [_nomission('approval', one['target'])
            for one in _resume()[0].undelivered(now, after_s=settings.round_min(project['checkout']) * 60, key=key)
            if one['key'] == key]


def _callers(key, owner, project, records, bad, asleep, now):
    try:
        from . import root_gate
        count = root_gate.unknown_callers
    except (ImportError, AttributeError):
        return []
    state = _load(key)
    since = state.get('callers_since')
    if since is None:
        since = state['callers_since'] = 0
        _save(key, state)
    try:
        number = count(key, since)
    except Exception:           # pylint: disable=broad-except  # a count that cannot be read is not zero
        _log('the callers that could not be read')
        return [_nomission('callers', 'unreadable')]
    return [Finding('NOMISSION', 'callers', (since,), f'NOMISSION callers {number}')] if number else []


# ---------------------------------------------------------------------------------------------------- what has been told

def _path(key):
    return os.path.join(util.home(), 'mission-watch', f'{key}.json')


def _load(key):
    state = util.read_json(_path(key), {})
    return state if isinstance(state, dict) else {}


def _save(key, state):
    util.write_json_atomic(_path(key), state)


def _subject(finding):
    return f'{finding.kind} {finding.subject}'


def _signature(finding):
    return hashlib.sha1(repr(finding.facts).encode()).hexdigest()[:16]


def told(key, found):
    """The ones of `found` that were printed to the root with these same facts."""
    was = _load(key).get('told') or {}
    return [one for one in found if (was.get(_subject(one)) or {}).get('sig') == _signature(one)]


def news(key, now=None):
    """The findings to print now. None when what is printed could not be recorded: the same lines would come in a loop."""
    found = findings(key, now)
    printed = told(key, found)
    fresh = [one for one in found if one not in printed and wake_policy.actionable(one)]
    if not fresh:
        return []
    try:
        with lock_mod.Store():
            _save(key, _load(key))
    except OSError:
        _log('what was told cannot be written: nothing is announced')
        return []
    return fresh


def mark(key, found, now=None):
    """Record these as told. Call it once their lines have been printed."""
    if not found:
        return
    now = time.time() if now is None else now
    with lock_mod.Store():
        state = _load(key)
        was = {subject: entry for subject, entry in (state.get('told') or {}).items() if now - entry.get('at', 0) < KEEP_S}
        was.update({_subject(one): {'sig': _signature(one), 'at': now} for one in found})
        state['told'] = was
        _save(key, state)


def settle(key, found, now=None):
    """The root has had these in front of it: the callers are not brought again (there is nothing to close)."""
    now = time.time() if now is None else now
    with lock_mod.Store():
        state = _load(key)
        for one in found:
            if one.subject == 'callers':
                state['callers_since'] = now
        _save(key, state)


# ------------------------------------------------------------------------------------------------- the end of a turn

def _of_mission_text(key, finding):
    """(state word, goal) of a MISSION finding."""
    mission_id = finding.subject.split()[0]
    goal = (missions.get(key, mission_id) or {}).get('goal') or mission_id
    return finding.text.split()[2], goal


def _undone(key, finding):
    if finding.kind in ('CLOCK', 'ORDER'):
        first, *words = finding.subject.split()
        if first in UNDONE:
            return UNDONE[first]
        goal = (missions.get(key, first) or {}).get('goal') or first
        return f'{UNDONE[words[0]]} «{goal}»'
    if finding.kind != 'MISSION':
        return f'no resolvió «{finding.text}»'
    state, goal = _of_mission_text(key, finding)
    return f'{UNDONE[state]} «{goal}»'


def _sets(found):
    return hashlib.sha1(repr(sorted((_subject(one), _signature(one)) for one in found)).encode()).hexdigest()[:16]


def stop_block(owner, local, now=None):
    """The reason that holds the end of a turn of the root, or ''. Lines printed to it that it did nothing about hold it
    once for each set, again after `round_min`, and after three rounds of the same set the developer is told in one line.
    A state that cannot be written holds nothing: it would hold every turn."""
    if owner.get('subproject') or owner.get('session_id') != local or not settings.hierarchy_on(owner.get('checkout')):
        return ''
    now = time.time() if now is None else now
    key, checkout = owner.get('key'), owner.get('checkout')
    # the clocks cost a read of every transcript and of the queue: only when one of their lines was printed
    clocks = any(name.startswith('CLOCK ') for name in (_load(key).get('told') or {}))
    # a reading of the usage window that nobody here can take holds no turn
    lasting = [one for one in told(key, findings(key, now, clocks, look=False))
               if wake_policy.holds(one, effort.HOLDS)]
    rounds, notice = 0, False
    try:
        with lock_mod.Store():
            state = _load(key)
            held = state.get('held') or {}
            same = bool(lasting) and held.get('sig') == _sets(lasting)
            again = bool(lasting) and (not same or now - held.get('at', 0) >= settings.round_min(checkout) * 60)
            if again:
                rounds = held.get('rounds', 0) + 1 if same else 1
                noticed = bool(same and held.get('noticed'))
                notice = rounds >= ROUNDS_BEFORE_NOTICE and not noticed
                state['held'] = {'sig': _sets(lasting), 'at': now, 'rounds': rounds, 'noticed': noticed or notice}
            elif not lasting:
                state.pop('held', None)
            turn_budget.seal()      # what is recorded as held is said: a cut from here would lose it for a round
            _save(key, state)
    except OSError:
        _log('what was held cannot be written: the turn ends')
        return ''
    if not again:
        return ''
    if notice:
        providers.notify(f'Supervisión sin atender: {owner.get("project")}',
                         f'La sesión raíz lleva tres rondas sin hacer lo que le toca: '
                         f'{"; ".join(_undone(key, one) for one in lasting)}.', f'supervision:unattended:{key}')
    lines = []
    for one in lasting:
        goal = f' «{_of_mission_text(key, one)[1]}»' if one.kind in ('MISSION', 'ORDER') else ''
        lines.append(f'- {one.text}{goal}')
    lines += filter(None, [left_out(key)])
    listed = '\n'.join(lines)
    return (f'Antes de terminar el turno: esto te toca como sesión raíz y sigue sin hacer.\n{listed}\n'
            f'Da el paso de cada línea (`supervisor-lock mission show <id>` da el detalle; `mission step <id> order` o '
            f'`replace`, `mission done` o `close`, o abre la misión que falta). Si terminas otra vez sin cambiar nada, el '
            f'turno pasa; se repetirá dentro de {settings.round_min(checkout)} min.')


def ended(owner, local):
    """True when the supervisor of a scope has finished its own mission: it may rest (H17)."""
    return bool(owner.get('subproject') and settings.hierarchy_on(owner.get('checkout'))
                and _over(lock_mod.base_key_of(owner), local))


def _over(key, session):
    """True when every mission this session carries, one at least, is done or closed."""
    ids = set(census.session_aliases(session))
    mine = [rec for rec in missions.all(key)
            if (rec.get('carrier') or {}).get('kind') == 'session' and rec['carrier'].get('id') in ids]
    return bool(mine) and all(rec['state'] in (missions.DONE, missions.CLOSED) for rec in mine)


def at_rest(session, cwd=None, owner=None):
    """True when nothing automatic may wake this session: its work is over (H17). `owner`, the lock it holds, or `cwd` say of
    which project. The root is never at rest. Never raises: what cannot be read wakes as before."""
    try:
        if owner:
            return ended(owner, session)
        project = projects.resolve(cwd)
        return settings.hierarchy_on(project['checkout']) and _over(project.get('base_key', project['key']), session)
    except (Exception, SystemExit):     # pylint: disable=broad-except
        _log(f'whether {session} ended is not known')
        return False


def release_text(owner, local):
    return (f'Tu misión está terminada y todavía tienes el cerrojo de {subprojects.lock_project_name(owner)}. Suéltalo con '
            f'`~/.claude/scripts/supervisor-lock release --session {local} --handover` y descansa: no armes ningún '
            f'vigilante ni mandes más partes.')


def release_notice(owner, local):
    """`release_text` the one time the end of a turn says it; '' afterwards, or when that cannot be recorded."""
    key = lock_mod.base_key_of(owner)
    try:
        with lock_mod.Store():
            state = _load(key)
            said = state.get('released') or []
            if local in said:
                return ''
            state['released'] = [*said[-20:], local]
            _save(key, state)
    except OSError:
        _log('what was told cannot be written: the turn ends')
        return ''
    return release_text(owner, local)
