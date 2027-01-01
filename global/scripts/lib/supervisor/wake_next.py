"""`supervisor-lock wake-next`: the sessions a fallback episode held, woken one at a time through the cold-wake budget.

While an episode lasts, `fallback-gate` holds the automatic notices of the project's sessions and journals them in
`held-<episode>.jsonl`. When the episode ends, waking all of them in one go starts a process for each at once. This
command hands them out instead, in the order they were first held, one per call that the budget grants:

    SEND <local id> | <title>          then the text to send, on the next line (`TEXT: ...`)
    WAIT <reason>: <why>               nothing is due now; ask again (--wait S asks again inside, at most WAIT_MAX_S)
    NONE ...                           nobody is left: every held session was handed out, is alive, or is gone

A held session whose process is alive (the developer woke it, or something else did) is settled and skipped; one with no
record left (archived) is skipped too, and so is a leftover closing session where they are off. A handed-out session is
remembered (`wake-next-<key>.json` in the supervisor home, reset when the episode changes), so an answer is never
repeated. With the budget off, or heavy-job absent, every call hands out the next one. The text never carries what the
held notices said: they are data, and only their count is told.
"""
import json
import os
import time

from . import asleep, census, projects, resume_admit, subprojects, util, wake_budget, watch
from helper_policy import retired_ids   # scripts/lib: settings puts it on the path

WAIT_MAX_S = 100   # one call waits at most this inside: under a Bash call's 2 minutes
POLL_S = 15
SOURCE = 'wake-next'


def state_path(project):
    return os.path.join(util.home(), f'wake-next-{project["key"]}.json')


def episode_of(project):
    """(episode, ended) of the last episode this project's watcher knew of, or (None, False): `ended` is False while it
    is still running (nothing to hand out yet)."""
    marker = util.read_json(watch.fallback_watch_path(project['key']), {})
    if not isinstance(marker, dict) or marker.get('episode') is None:
        return None, False
    return marker['episode'], marker.get('active') is False


def held_sessions(project, episode):
    """[(session id, how many notices were held)] of the episode, in the order each was first held, the project's own
    scope only."""
    own = subprojects.held_scope_fn(project)
    counts, order = {}, []
    try:
        with open(os.path.join(watch.fallback_root(), f'held-{episode}.jsonl')) as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                session = row.get('session_id') or row.get('session') or row.get('local') if isinstance(row, dict) else None
                if session and own(str(session)):
                    session = str(session)
                    if session not in counts:
                        order.append(session)
                    counts[session] = counts.get(session, 0) + 1
    except OSError:
        pass
    return [(s, counts[s]) for s in order]


def wake_text(count):
    return ('El episodio del modo de reserva terminó y vuelves a trabajar en el plan. Mientras duró se retuvieron '
            f'{count} aviso{"s" if count != 1 else ""} para esta sesión (tareas que terminaron, esperas, mensajes). '
            'Comprueba qué estaba en marcha, retoma lo que siga vigente y continúa con tu tarea.')


def plan(project, episode):
    """The state of the hand-out: {'next': row or None, 'sent': n, 'live': n, 'gone': n}. `next` is the first held
    session, in order, that is cold and was not handed out yet."""
    stored = util.read_json(state_path(project), {})
    sent = stored.get('sent') if isinstance(stored, dict) and stored.get('episode') == episode else None
    sent = sent if isinstance(sent, dict) else {}
    rows = census.collect_sessions(project, True, {})
    by_id = {}
    for row in rows:
        for i in (row.get('id'), row.get('cli')):
            if i:
                by_id[i] = row
    out = {'next': None, 'sent': 0, 'live': 0, 'gone': 0}
    seen, retired = set(), retired_ids()   # a leftover helper (its role is off) is archived, not woken
    for session, count in held_sessions(project, episode):
        row = by_id.get(session)
        left = row is None or row['id'] in retired or asleep.holds(row['id'], row.get('cwd'))   # or asleep by his order
        if left or row['id'] in seen:
            out['gone'] += left
            continue
        seen.add(row['id'])
        if row['id'] in sent:
            out['sent'] += 1
        elif row.get('live'):
            out['live'] += 1
        elif out['next'] is None:
            out['next'] = {'id': row['id'], 'title': row.get('title') or '?', 'count': count}
    return out


def remember(project, episode, session):
    stored = util.read_json(state_path(project), {})
    sent = stored.get('sent') if isinstance(stored, dict) and stored.get('episode') == episode else None
    sent = dict(sent) if isinstance(sent, dict) else {}
    sent[session] = time.time()
    util.write_json_atomic(state_path(project), {'episode': episode, 'sent': sent})


def look(project):
    """One pass: ('send', row) | ('wait', reason) | ('none', counts)."""
    episode, ended = episode_of(project)
    if episode is None:
        return 'none', {'why': 'no episode', 'sent': 0, 'live': 0, 'gone': 0}
    if not ended:
        return 'none', {'why': 'the episode is still running', 'sent': 0, 'live': 0, 'gone': 0}
    state = plan(project, episode)
    row = state.pop('next')
    if row is None:
        return 'none', dict(state, why='nobody is left')
    # the approval first, and only looking (the text travels as a message: the sender gate asks again and spends it), so
    # that a wake he has not approved never spends a grant of the budget
    answer = resume_admit.admit(SOURCE, [row['id']], peek=True, text=wake_text(row['count']))
    verdict = (answer or {}).get(row['id'])
    if verdict is not None:
        return 'wait', 'denied' if verdict[0] == 'DENIED' else 'approval'
    granted, reason = wake_budget.admit_one(SOURCE, row['id'])
    if not granted:
        return 'wait', reason
    remember(project, episode, row['id'])
    return 'send', dict(row, text=wake_text(row['count']), episode=episode)


def cmd_wake_next(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None))
    until = time.time() + min(max(0.0, args.wait or 0), WAIT_MAX_S)
    while True:
        status, data = look(project)
        if status != 'wait' or time.time() >= until:
            break
        time.sleep(max(1.0, min(POLL_S, until - time.time())))
    if args.json:
        body = {'status': status}
        if status == 'send':
            body.update(session=data['id'], title=data['title'], text=data['text'], episode=data['episode'])
        elif status == 'wait':
            body.update(reason=data, why=wake_budget.reason_text(data))
        else:
            body.update(data)
        print(json.dumps(body, ensure_ascii=False, indent=1))
    elif status == 'send':
        print(f'SEND {data["id"]} | {data["title"]}')
        print(f'TEXT: {data["text"]}')
    elif status == 'wait':
        print(f'WAIT {data}: {wake_budget.reason_text(data)}; run `supervisor-lock wake-next` again')
    else:
        print(f'NONE {data["why"]}: sent={data["sent"]} alive={data["live"]} gone={data["gone"]}')
    return 0
