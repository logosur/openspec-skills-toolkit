"""The batch of pending approvals of one project and its dialog (change resume-cost-approval, D5).

Every target the ledger leaves `WAIT approval` is a pending entry (`resume_ledger.pending`). `sync` turns the pending
entries of each project (its root folder: two may have the same name) into ONE open item of that project's ask-queue
(`ask-queue add --resume --key resume-approval:<project>`: presentable at once, outside the final batch and the partial-batch window), updates its
text when targets come or go, closes it when nothing is left to approve, and starts a new one after an answered one.
The batch id is the ask-queue item id; `batches.json` (in the piece's store) remembers its targets, the questions
session that has to show it, the wake text owed to that session and whether the desktop was notified.

The questions session of the project is found among the app records (a questions title that names the project, in no other
project's folder). Nobody asks about the sessions of another project: without one nothing is lost, the batch stays in
`resume-approval list` and the desktop notification says where it is answered (`resume_desk`).

The wake owed to a questions session is delivered by the app task that revives supervisors: `supervisor-lock revive`
reads `refreshed_wakes` (the owed wakes that still have something to decide, after asking the ledger again) and names
the session; the supervisor of the project cannot be the only messenger, because it is often one of the sessions that
wait for the answer. A project has one open batch: any other one left open is merged into it, and its id keeps working.

`dialog` builds the readable text of the developer's dialog from fresh estimates, and `answer` records his choice per
session (`resume_ledger.record_decision`) and takes the answered sessions off the pending list. The «Pasarlas a
Sonnet» path is behind the `sonnet_path` switch of the piece (off): until it is on the dialog does not offer it and
`answer --sonnet` is refused.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

import notice_client
import resume_calibration as calibration
import resume_cost as cost
import resume_desk as desk
import resume_ledger as ledger
import resume_machine as machine

KEY_PREFIX = 'resume-approval:'
GROUP_SIZE = 4                    # «Elegir cuáles»: a dialog asks at most four sessions at a time
WAKE_PREFIX = '[reanudación]'     # the text the sender gate lets through to a questions session (D8)
NOTIFY_TITLE = 'Reanudaciones esperando tu visto bueno'


# ---------------------------------------------------------------- the ask-queue

CALLER_ENV = desk.CALLER_ENV
DESK = 'desk'                     # stands for every batch the calling session asks about (`resume_desk`)


def _ask_queue(*args):
    """(returncode, stdout) of one `ask-queue` command, or None when it is not installed or disabled
    ($ASK_QUEUE_BIN, empty: off). The queue is the piece's only way to reach the developer. The command does not see
    which session runs it: the queue files an item under its caller's subproject, and a batch belongs to the whole
    project, so with the caller in sight each subproject's session would open a batch of its own."""
    path = os.environ.get('ASK_QUEUE_BIN')
    if path is not None and not path.strip():
        return None
    path = os.path.expanduser(path or '~/.claude/scripts/ask-queue')
    if not os.path.isfile(path):
        return None
    try:
        done = subprocess.run([sys.executable, path, *args], capture_output=True, text=True, timeout=30,
                              stdin=subprocess.DEVNULL,
                              env={k: v for k, v in os.environ.items() if k not in CALLER_ENV})
    except (OSError, subprocess.SubprocessError):
        return None
    return done.returncode, done.stdout.strip()


def _item(cwd, item_id):
    """The queue item `item_id` of the project of `cwd`, or None."""
    answer = _ask_queue('list', '--project', cwd, '--resume', '--json')
    if answer is None or answer[0] != 0:
        return None
    try:
        items = json.loads(answer[1] or '[]')
    except ValueError:
        return None
    return next((i for i in items if isinstance(i, dict) and i.get('id') == item_id), None)


# ---------------------------------------------------------------- the questions session and the notification

def questions_sessions(project, cwd=None):
    """[{local, cli, title}] of the live questions sessions that name `project`, whose folder is `cwd`. One that works in
    another project is not among them: a name may be a word of another one. Empty when the app records cannot be read: nothing
    is guessed."""
    if not project:
        return []
    try:
        revival = cost.supervisor_module('revival')
        roles = cost.supervisor_module('session_roles')
        records = cost.scoped('app', 'sessions', revival.app_sessions)   # read once per run, not once per project
    except Exception:
        return []
    found = [{'local': sid, 'cli': rec.get('cliSessionId'), 'title': rec.get('title')}
             for sid, rec in sorted(records.items())
             if revival.is_questions_title(rec.get('title')) and roles.title_names_project(rec.get('title'), project)
             and not (cwd and rec.get('cwd') and desk.other_project(rec['cwd'], cwd))
             and not _replaced(sid, rec.get('cliSessionId'))]
    return sorted(found, key=cannot_be_told)     # one that can be told goes first


def _replaced(*ids):
    handoff = cost.supervisor_module('handoff')
    return handoff.redirected(handoff.read(), [i for i in ids if i])


def cannot_be_told(session):
    """True for a questions session no automatic message reaches: it is stopped, and its thread is over the limit of the piece
    (`fresh_context_tokens`) or was already relayed. The gate refuses it; whoever plans or reports must know it first."""
    ids = [i for i in (session.get('local'), session.get('cli')) if i]
    return bool(ids) and cost.supervisor_module('handoff').protected(ids) \
        and cost.supervisor_module('stopped').stopped(ids[0])[0]


LONG_WHY = 'su sesión de preguntas tiene un hilo largo y ningún aviso la reabre'
LONG_WHO = ('La hará una sesión de preguntas nueva, que abre su supervisora (`supervisor-lock handoff --questions`), o la '
            'primera sesión de ese proyecto en la que escribas')


def blocked(batch):
    """Why the question of a batch cannot reach him through its questions session, or '' when it can or already has."""
    sessions = batch.get('questions_sessions') or []
    return LONG_WHY if sessions and not _delivered(batch) and all(cannot_be_told(s) for s in sessions) else ''


def where(batch):
    """Where he answers the question of a batch."""
    if batch.get('questions_sessions') and not blocked(batch):
        return f"Se contesta en «{cost.supervisor_module('settings').questions_title(batch.get('project'))}»."
    nobody = desk.nobody_asks(batch)
    if nobody:
        by_hand = 'en su aviso del escritorio' if notice_client.grouped('SUPERVISOR_NOTIFY') else \
            f"con una orden tuya en cualquier sesión (`resume-approval show {batch.get('id')}` las muestra)"
        return f"Ninguna sesión te lo puede preguntar: {nobody}. Se contesta {by_hand}{', o al reanudarlo' * (nobody == desk.PAUSED)}."
    return f"Se contesta en la primera sesión de «{_name(batch)}» en la que escribas, o en su aviso del escritorio."


def _name(batch):
    """Its project, with the folder when another project had the name first."""
    folder = f" ({batch.get('cwd')})" if notice_key(batch) != _plain_key(batch.get('project')) else ''
    return f"{batch.get('project')}{folder}"


def blocked_for(ids):
    """{batch id: why} of the open batches that wait for a relay of the questions session `ids` (a lock's `mailbox`)."""
    found = {bid: blocked(b) for bid, b in open_batches().items()
             if set(ids) & _askers(b) and set(b.get('targets') or []) - _askers(b)}
    return {bid: why for bid, why in found.items() if why}


def not_reached(ids):
    """Why the question about the session `ids` has not reached him, or ''."""
    return next((blocked(b) for b in open_batches().values() if set(ids) & set(b.get('targets') or [])), '')


def new_asker(old, session, now=None):
    """The questions session `old` (its ids) was relayed: `session` {local, cli, title} asks from now on about every open batch
    it had, and it is being told now. Returns those batches."""
    now, moved = cost.now_of(now), []
    with ledger._lock():
        stored = _batches()
        for bid, batch in sorted(open_batches(stored).items()):
            if set(old) & _askers(batch):
                batch.update(questions_sessions=[session], updated=now)
                batch['wake'] = dict(_wake(batch.get('project'), batch, now), delivered_at=now)
                moved.append(bid)
        if moved:
            ledger._write_json('batches.json', stored)
    return moved


def notify(title, text, key, **fields):
    """A desktop notice, or $SUPERVISOR_NOTIFY in its place (empty: none). True when sent."""
    return notice_client.post(key, title, text, instead='SUPERVISOR_NOTIFY', app='Claude', **fields)


def _plain_key(project):
    return f'resume:{project}'


def notice_key(batch):
    """One matter for each project: its batches come and go, and what he closed about the same sessions stays closed."""
    return batch.get('notice') or _plain_key(batch.get('project'))


def _key_for(batches, project, place, roots):
    """The matter of a project: the one it already had, or a new one. The second folder with a name adds its own mark. (A batch
    an older version closed says nothing of it: the same one served both.)"""
    same = [b for b in batches.values() if isinstance(b, dict) and b.get('project') == project
            and (b.get('notice') or b.get('status') == 'open')]
    own = next((b for b in same if b.get('notice') and roots.place(b.get('cwd')) == place), None)
    taken = any(notice_key(b) == _plain_key(project) for b in same)
    return own['notice'] if own else _plain_key(project) + (f':{hashlib.sha256(place.encode()).hexdigest()[:8]}' if taken else '')


def _round(batches, key, targets):
    """How many rounds of questions a new batch continues. The same sessions that stop waiting and wait again without an answer
    of his are the round he already knows; after an answer, it is another one."""
    before = max((b for b in batches.values() if notice_key(b) == key and not b.get('merged_into')),
                 key=lambda b: b.get('updated') or 0, default={})
    answered = before.get('status') != 'closed' or any(
        a.get('target') in targets and (a.get('at') or 0) >= (before.get('created') or 0)
        for a in ledger._read_json('approvals.json', []) if isinstance(a, dict))
    return before.get('growths', 0) - (not answered and bool(before.get('growths')))


def _only_listed(project, cwd, entries, blocked_why, has_session):
    """Whether this question is not worth his screen: the project is paused, or all it would bring back is the session that
    writes the reports, and its questions session already asks him."""
    is_reports = cost.supervisor_module('titles').is_reports_title
    return bool(cost.supervisor_module('providers').pause_of(cwd)) or (
        not blocked_why and has_session and all(is_reports(e.get('title'), {'project': project}) for e in entries))


def still(batch_id):
    """Whether the sessions of this batch still wait for his answer."""
    batch = find_batch(current_id(batch_id)) or {}
    return batch.get('status') == 'open' and bool(set(batch.get('targets') or []) & set(ledger.pending()))


def _approve(targets, batch_id=None):
    """The command of his yes. It asks for his words, and refuses where he has not just written. With the batch of a notice it
    is his yes to that notice, which opens in a folder of no project."""
    return ['~/.claude/scripts/resume-approval', 'approve', '--target', *targets, '--order={order}',
            *(['--notice', batch_id] if batch_id else [])]


def _notice_fields(item_id, project, targets, view, cwd, state, low, nobody=''):
    """What the explanation of a batch needs: its sessions with their cost, and what he can choose. Its state changes only when
    a session joins: one that leaves rewrites the notice and does not bring it back. `nobody`: why no session asks him."""
    cannot = f' Las que tienen que seguir en una sesión nueva no podrán: {nobody}.' if nobody and view.get('fresh') else ''
    return {'needs': f'resume:{item_id}', 'state': state, 'severity': 'low' if low else 'normal', 'project': cwd or '',
            'check': ['~/.claude/scripts/resume-approval', 'still', item_id], 'detail': '\n'.join([
                f'Stopped sessions of {project} that wait for his yes, because waking each one reads its whole conversation '
                'again and spends usage of the plan:', *(f"{_row_line(r)} · {r['session']}" for r in view['rows']),
                'The same question is asked in a session of the project, where he can also choose only some of them; '
                'answering in one place is enough.' if not nobody else
                'No session can ask him about them now: this is the only place where he is asked.']),
            'options': [{'label': 'Reanudarlas', 'effect': f"{_sessions(len(targets))} de {project} seguirían donde se pararon.{cannot}",
                         'argv': _approve(targets, item_id)},
                        {'label': 'No reanudarlas', 'effect': 'Se quedan paradas y no se vuelve a preguntar por ellas.',
                         'argv': ['~/.claude/scripts/resume-approval', 'answer', item_id, '--deny', *targets]}]}


# ---------------------------------------------------------------- figures

def _sort_key(est):
    price = est['first_call']['price']
    return (0 if est['unknown'] else 1, -(price if isinstance(price, (int, float)) else 0),
            -(est['first_call']['tokens'] or 0))


def figures(targets, now, cfg, model=None):
    """Fresh estimates of `targets`, most expensive first (an unknown cost first of all), with their totals:
    {rows, total {tokens, price, unknown}, pct, pct_lines, extra}. `pct` is the largest percent of a calibrated window
    the whole batch costs, or None."""
    with cost.records_scope():
        return _figures(targets, now, cfg, model)


def _figures(targets, now, cfg, model):
    estimator = cost.Estimator(now=now, cfg=cfg)
    model = model or estimator.required_sonnet
    rows = sorted((estimator.estimate(t, model=model) for t in targets), key=_sort_key)
    total = cost.batch(rows)
    price = total['price'] if not total['unknown'] else None
    account, windows, extra = calibration.current_account()
    lines, batch_extra = calibration.percent_lines(price, account=account, windows=windows, extra=extra, now=now,
                                                   cfg=cfg)
    pct = calibration.max_percent(price, account=account, windows=windows, now=now, cfg=cfg)
    for row in rows:
        row['pct'] = calibration.max_percent(row['sum']['price'] if not row['unknown'] else None, account=account,
                                             windows=windows, now=now, cfg=cfg)
    return {'rows': rows, 'fresh': any(cost.needs_fresh(r['first_call']['tokens'], cfg) for r in rows),
            'total': total, 'pct': pct, 'pct_lines': lines, 'required_model': estimator.required_sonnet,
            'extra': calibration.extra_usage_line(price, windows or {}, batch_extra, cfg=cfg)}


def _total_words(total):
    if total['unknown']:
        return 'coste desconocido en alguna'
    return f"≈ {cost.fmt_tokens(total['tokens'])} ≈ {cost.fmt_price(total['price'])}"


def _sessions(n):
    return f"{n} {'sesión' if n == 1 else 'sesiones'}"


def question_text(project, targets, view):
    """The one-line question of the ask-queue item: how many sessions, what they would cost, the tightest percent."""
    n = len(targets)
    if view.get('fresh'):
        return f'¿Continuamos en {project}? Las sesiones largas pasarán a Sonnet nuevo con resumen y Obsidian.'
    percent = f" (≈ {cost.fmt_pct(view['pct'])} del límite)" if view['pct'] is not None else ''
    return (f"¿Reanudo {_sessions(n)} parada{'s' if n != 1 else ''} de {project}? "
            f"Gastarían {_total_words(view['total'])}{percent}.")


# ---------------------------------------------------------------- the batches

def _batches():
    data = ledger._read_json('batches.json', {})
    return data if isinstance(data, dict) else {}


def open_batches(batches=None):
    return {bid: b for bid, b in (_batches() if batches is None else batches).items()
            if isinstance(b, dict) and b.get('status') == 'open'}


def is_answered(item_id):
    """True when the batch of this queue item is answered here: then, and only then, `ask-queue` closes it without a dialog."""
    return any(isinstance(b, dict) and b.get('status') == 'answered' and item_id in (bid, b.get('item')) for bid, b in _batches().items())


def _open_for(batches, project, place, roots):
    """{id: batch} of the open batches of one project, the oldest first: one, or several left by an older version."""
    return dict(sorted(((bid, b) for bid, b in open_batches(batches).items()
                        if b.get('project') == project and roots.place(b.get('cwd')) == place),
                       key=lambda pair: (pair[1].get('created') or 0, pair[0])))


def _askers(batch):
    """The ids of the questions sessions of a batch. One of them may be a stopped session of the batch itself: it asks
    the question, so it is never news and never the thing left to decide."""
    return {i for s in batch.get('questions_sessions') or [] for i in (s.get('local'), s.get('cli')) if i}


def _still_in(batch, asked):
    """Its sessions that have not stopped waiting since it was written. One that ran and stopped again between two passes is
    another stop: whoever heard of the first one has already been told that it was over."""
    before = batch.get('asked') or {}
    return [t for t in batch.get('targets') or [] if before.get(t, asked.get(t)) == asked.get(t)]


def _delivered(batch):
    return (batch.get('wake') or {}).get('delivered_at')


def show_command(batch_id):
    """What a questions session runs to present a batch."""
    return f"`~/.claude/scripts/resume-approval show {batch_id} --dialog`"


def _wake(project, batch, now):
    """The wake owed to the questions session of a batch, or None when it has none."""
    if not batch.get('questions_sessions'):
        return None
    return {'session': batch['questions_sessions'][0]['local'],
            'text': f"{WAKE_PREFIX} hay una tanda de reanudaciones de {project} que decidir: "
                    f"{show_command(batch['id'])}.",
            'requested_at': now, 'delivered_at': None}


def _readdress(project, batch, sessions, now):
    """Owe the wake to a questions session that still exists and can be told: the one a batch was opened for may have been
    archived, replaced or grown too long since, and a batch opened without any may have one now. Without a readable answer
    nothing changes, but one of another project is never owed it."""
    kept = [s for s in batch.get('questions_sessions') or []
            if not desk.other_project((cost.app_record_of(s.get('local')) or {}).get('cwd'), batch.get('cwd'))]
    if kept != (batch.get('questions_sessions') or []):
        batch.update(questions_sessions=kept, wake=None if not kept else _wake(project, dict(batch, questions_sessions=kept), now))
    current = {s['local'] for s in sessions}
    better = blocked(batch) and sessions and not cannot_be_told(sessions[0])
    if not sessions or (batch.get('wake') or {}).get('session') in current and not better:
        return
    batch['questions_sessions'] = sessions
    batch['wake'] = _wake(project, batch, now)


def _merge(batches, mine, keep, now):
    """Close every open batch of a project except `keep`: its sessions are in that one, and must be asked about once."""
    for bid, batch in mine.items():
        if bid != keep:
            if batch.get('cwd'):
                _ask_queue('close', bid, '--note', f'merged into {keep}')
            batch.update(status='closed', merged_into=keep, updated=now)


def current_id(batch_id):
    """The batch that stands for `batch_id` now: itself, or the one it was merged into (a message already sent names
    the old id)."""
    batches, seen = _batches(), set()
    while batch_id not in seen and isinstance(batches.get(batch_id), dict) and batches[batch_id].get('merged_into'):
        seen.add(batch_id)
        batch_id = batches[batch_id]['merged_into']
    return batch_id


UNRESOLVED_FILE = 'unresolved.json'
UNRESOLVED_TITLE = 'Reanudaciones sin proyecto'


def complete_entries():
    """Fill the folder, project and title that pending entries lack (a session without a process had none, and an
    entry written before the app's record was read still has none) from the app record, without touching the rest of
    the entry. Returns the number of entries completed. Needs no ask-queue."""
    stopped = cost.supervisor_module('stopped')
    done = 0
    with ledger._lock():
        pending = ledger._read_json('pending.json', {})
        rows = None
        for target, entry in pending.items():
            if not isinstance(entry, dict) or (entry.get('project') and entry.get('cwd')):
                continue
            if rows is None:
                rows = list(stopped.cold_wake.registry_rows())
            _, cwd, title = stopped.identity(target, stopped.cold_wake.matching(rows, [target]))
            name, root = cost.project_of_cwd(cwd)
            fresh = {'project': name or entry.get('project'),
                     'cwd': entry.get('cwd') or root or cwd,
                     'title': entry.get('title') or title}
            if any(fresh[key] != entry.get(key) for key in fresh):
                entry.update({key: value for key, value in fresh.items() if value})
                done += 1
        if done:
            ledger._write_json('pending.json', pending)
    return done


def _note_unresolved(targets, now, cfg):
    """Name, once, the sessions that wait for his yes but cannot be asked about (no project or no folder to put the
    question in): one line in the supervision's log and one desktop notice for the ones not named before. A session
    that gets placed later leaves the list, and is named again if it falls back in. Where one notice names them all, it is
    written again when one leaves: its option must not approve a session that no longer waits."""
    util = cost.supervisor_module('util')
    with ledger._lock():
        known = ledger._read_json(UNRESOLVED_FILE, {})
        known = {t: v for t, v in known.items() if t in targets and isinstance(v, dict)}
        fresh = [t for t in targets if t not in known]
        over = not targets and bool(ledger._read_json(UNRESOLVED_FILE, {}))
        for target in fresh:
            known[target] = {'at': now, 'notified': False}
        retry = [t for t, v in known.items() if not v.get('notified')]
        ledger._write_json(UNRESOLVED_FILE, known)
    if over:
        notice_client.resolve('resume:unknown-project')
    if fresh:
        try:
            util.hook_log('resume-approval.log', f"no project to ask in for {len(fresh)} session(s) waiting for approval: "
                                                 + ', '.join(fresh))
        except OSError:
            pass
    grouped = notice_client.grouped('SUPERVISOR_NOTIFY')
    named = sorted(known) if grouped else retry
    other = grouped and any(v.get('with') != named for v in known.values())
    if (retry or other) and cfg.get('notify', True):
        state = f"{int(now)} {' '.join(retry)}" if retry else next((v['state'] for v in known.values() if v.get('state')), '')
        text = (f"{_sessions(len(named))} esperando aprobación de las que no se sabe el proyecto, y no se les puede "
                f"preguntar: {', '.join(named)}. `resume-approval list` las muestra.")
        if notify(UNRESOLVED_TITLE, text, 'resume:unknown-project', needs='hand:no project could be found for these sessions',
                  state=state, options=[{'label': 'Reanudarlas', 'argv': _approve(named),
                                                   'effect': 'Seguirían donde se pararon. Si no, se quedan paradas.'}]):
            with ledger._lock():
                known = ledger._read_json(UNRESOLVED_FILE, {})
                for target in named:
                    if isinstance(known.get(target), dict):
                        known[target].update({'notified': True, 'state': state, 'with': named})
                ledger._write_json(UNRESOLVED_FILE, known)


def sync(now=None, cfg=None):
    """Bring the open batches in line with the pending entries (idempotent, safe to call from any tick). Returns
    {'enabled', 'batches': [{id, project, targets, status, new, queued}]}; with the piece off it does nothing."""
    cfg = cfg if cfg is not None else cost.load()
    if not cfg['enabled']:
        return {'enabled': False, 'batches': []}
    now = cost.now_of(now)
    complete_entries()
    if machine.decides(cfg):        # nothing waits for him: what was asked before is closed below
        ledger.forget_pending(ledger.pending())
    pending = {t: e for t, e in ledger.pending().items() if isinstance(e, dict)}
    asleep = cost.supervisor_module('asleep')
    with cost.records_scope():      # put to sleep or archived after it had asked: there is nothing left to decide
        quiet = [t for t, e in pending.items()
                 if asleep.holds(t, e.get('cwd')) or (cost.app_record_of(t) or {}).get('isArchived')]
    if quiet:
        ledger.forget_pending(quiet)
        pending = {t: e for t, e in pending.items() if t not in quiet}
    unresolved = []
    roots, by_project = desk._Roots(), {}
    for target, entry in sorted(pending.items()):
        by_project.setdefault((entry.get('project') or '?', roots.place(entry.get('cwd'))), []).append(entry)
    batches = _batches()
    report = []
    notices = []
    opened = {(b.get('project'), roots.place(b.get('cwd'))) for b in open_batches(batches).values()}
    for project, place in sorted(set(by_project) | opened, key=str):
        entries = by_project.get((project, place), [])
        targets = sorted(e['target'] for e in entries)
        mine = _open_for(batches, project, place, roots)
        cwd = (entries[0].get('cwd') if entries else None) or next((b['cwd'] for b in mine.values() if b.get('cwd')), None)
        for bid in list(mine):
            item = _item(cwd, bid) if cwd else None
            if item is not None and item.get('status') not in ('open', 'asked'):
                mine.pop(bid).update(status='answered', updated=now)
        if not entries:
            for bid, batch in mine.items():
                if cwd:
                    _ask_queue('close', bid, '--note', 'nothing is waiting for approval any more')
                batch['status'] = 'closed'
                batch['updated'] = now
                report.append({'id': bid, 'project': project, 'targets': [], 'status': 'closed', 'new': False,
                               'queued': True})
            continue
        view = figures(targets, now, cfg)
        titles = {e['target']: e.get('title') for e in entries}
        for row in view['rows']:
            row['title'] = titles.get(row['session'])
        if not cwd:
            unresolved.extend(targets)
            report.append({'id': None, 'project': project, 'targets': targets, 'status': 'unresolved', 'new': False,
                           'queued': False})
            continue
        queued = _ask_queue('add', '--project', cwd, '--question', question_text(project, targets, view),
                            '--default', 'No reanudar', '--why',
                            'Reanudar una sesión parada vuelve a leer toda su conversación y gasta tokens del plan.',
                            '--blocks', 'las sesiones paradas de ' + project, '--key', KEY_PREFIX + project,
                            '--resume')
        item_id = queued[1].splitlines()[-1] if queued and queued[0] == 0 and queued[1] else None
        if item_id is None:   # no ask-queue: the entries stay pending and `list` shows them
            report.append({'id': None, 'project': project, 'targets': targets, 'status': 'unqueued', 'new': False,
                           'queued': False})
            continue
        sessions = questions_sessions(project, cwd)
        asked = {e['target']: e.get('first_asked') for e in entries}
        known = {t for b in mine.values() for t in _still_in(b, asked)}
        told = {t for b in mine.values() if _delivered(b) for t in _still_in(b, asked)}
        batch = mine.get(item_id)
        if batch is None:
            key = _key_for(batches, project, place, roots)
            batch = {'id': item_id, 'project': project, 'cwd': cwd, 'item': item_id, 'status': 'open', 'notice': key,
                     'created': now, 'questions_sessions': sessions, 'notified_at': None, 'wake': None,
                     'growths': _round(batches, key, targets)}
            batches[item_id] = batch
        batch.setdefault('notice', notice_key(batch))
        news = set(targets) - _askers(batch)
        grown = not mine or bool(news - known)
        if grown or item_id not in mine or (_delivered(batch) and news - told):
            batch['wake'] = _wake(project, batch, now)
        if batch['wake'] and not _delivered(batch) and news and not news - told:
            # it already knows them all, by the id of a batch that is merged here
            batch['wake']['delivered_at'] = max(_delivered(b) or 0 for b in mine.values())
        _readdress(project, batch, sessions, now)
        _merge(batches, mine, item_id, now)
        batch.update(targets=targets, asked=asked, updated=now)
        why = blocked(batch)
        batch['growths'] = batch.get('growths', 0) + bool(grown)
        if grown or not batch.get('notice_state'):
            batch['notice_state'] = f"{batch['growths']}:{hashlib.sha256(' '.join(targets).encode()).hexdigest()[:12]}"
        has_session = bool(batch.get('questions_sessions'))
        low = _only_listed(project, cwd, entries, why, has_session)
        told_as = [notice_key(batch), low, targets, _said_where(batch, why)]
        other = batch.get('notice_as') != told_as and notice_client.grouped('SUPERVISOR_NOTIFY')
        if grown or other or why and not batch.get('blocked_told'):
            notices.append((batch, view, why, told_as))
        if not why:
            batch.pop('blocked_told', None)
        report.append({'id': item_id, 'project': project, 'targets': targets, 'status': 'open', 'new': grown,
                       'queued': True})
    over = [b for b in batches.values() if b.get('status') != 'open' and b.get('notified_at') and not b.get('notice_over')]
    waiting = {notice_key(b) for b in open_batches(batches).values()}    # their matter is of another batch now
    gone = {notice_key(b) for b in over} - waiting
    if over and (not gone or notice_client.resolve(*sorted(gone))):
        for batch in over:
            batch['notice_over'] = now
    with ledger._lock():
        stored = _batches()
        for bid, batch in batches.items():   # a wake recorded as delivered while this pass was counting stays delivered
            wake, now_stored = batch.get('wake'), (stored.get(bid) or {}).get('wake')
            if wake and now_stored and now_stored.get('delivered_at') \
                    and (now_stored['session'], now_stored['requested_at']) == (wake['session'], wake['requested_at']):
                wake['delivered_at'] = now_stored['delivered_at']
        stored.update(batches)
        ledger._write_json('batches.json', stored)
    _note_unresolved(unresolved, now, cfg)
    if len(notices) > 1 and cfg.get('notify', True) and not notice_client.grouped('SUPERVISOR_NOTIFY'):
        # an account switch stops every project at once: one notice
        rows = sum(len(view['rows']) for _, view, *_ in notices)
        text = (f"{_sessions(rows)} de {', '.join(sorted(_name(b) for b, *_ in notices))}. Se te pregunta en sus sesiones de "
                'preguntas o, si no pueden, en la primera sesión de cada proyecto en la que escribas.')
        long = sorted(_name(b) for b, _, why, _ in notices if why)
        if long:
            text += f" La pregunta aún no te ha llegado en {', '.join(long)}: {LONG_WHY}."
        for batch in (b for b, *_ in notices if _asked_by_none(b)):
            text += f' {_name(batch)}: {where(batch)}'
        if notify(NOTIFY_TITLE, text, 'resume:several', until_resolved=True):
            for batch, _, why, _ in notices:
                _stamp_notified(batch['id'], now, blocked=bool(why))
        notices = []
    for batch, view, why, told_as in notices:
        if cfg.get('notify', True):
            _, low, targets, place = told_as
            percent = f", ≈ {cost.fmt_pct(view['pct'])} del límite" if view['pct'] is not None else ''
            amount = ('relevo con resumen' if view.get('fresh') else _total_words(view['total']) + percent)
            if notify(NOTIFY_TITLE + f': {_name(batch)}', f"{_sessions(len(view['rows']))}, {amount}. {place}.", notice_key(batch),
                      **_notice_fields(batch['id'], batch['project'], targets, view, batch['cwd'], batch['notice_state'], low,
                                       _asked_by_none(batch))):
                _stamp_notified(batch['id'], now, blocked=bool(why), notice_as=told_as)
    return {'enabled': True, 'batches': report}


def _asked_by_none(batch):
    """Why no session asks him about this batch, or ''."""
    return '' if batch.get('questions_sessions') and not blocked(batch) else desk.nobody_asks(batch)


def _said_where(batch, why):
    """What its notice says about where he is asked."""
    if _asked_by_none(batch):
        return where(batch).rstrip('.')
    if why:
        return f'La pregunta aún no te ha llegado: {why}. {LONG_WHO}'
    if batch.get('questions_sessions'):
        return f"en «{cost.supervisor_module('settings').questions_title(batch['project'])}»"
    return f'sin sesión de preguntas del proyecto: se te pregunta en la primera sesión de «{_name(batch)}» en la que escribas'


def _stamp_notified(item_id, now, blocked=False, **fields):
    with ledger._lock():
        stored = _batches()
        if isinstance(stored.get(item_id), dict):
            stored[item_id].update(fields, notified_at=now, **({'blocked_told': now} if blocked else {}))
            ledger._write_json('batches.json', stored)


def sync_quiet(now=None, cfg=None):
    """`sync` that never raises: a ledger answer or a watchdog tick must not fail because the queue is unavailable."""
    try:
        return sync(now=now, cfg=cfg)
    except Exception as err:   # noqa: BLE001
        print(f'resume-approval: batch sync failed: {str(err)[:200] or type(err).__name__}', file=sys.stderr)
        return None


def tick_lines(now=None, cfg=None):
    """What the watchdog prints for the supervisor: one line per batch whose questions session has to be woken with
    the `[reanudación]` text (the supervisor sends it, then `resume-approval wake --done <batch>`)."""
    result = sync_quiet(now=now, cfg=cfg)
    if not result or not result['enabled']:
        return []
    return [f"RESUME-WAKE {w['batch']} {w['session']} | {w['text']}" for w in pending_wakes() if not w['blocked']]


def pending_wakes(delivered=False):
    """The wakes owed: [{session, text, requested_at, delivered_at, batch, project, cwd, blocked}]. A batch whose only stopped
    session is the one that would ask has nothing to decide, and owes none. With `delivered`, also those already
    delivered whose batch is still open: `revive` looks whether their dialog was lost with its process."""
    elsewhere = desk.held_elsewhere()   # a session of their project is already asking him about these
    return [dict(b['wake'], batch=bid, project=b.get('project'), cwd=b.get('cwd'), blocked=blocked(b))
            for bid, b in sorted(open_batches().items())
            if bid not in elsewhere and isinstance(b.get('wake'), dict) and (delivered or not _delivered(b)) and set(b.get('targets') or []) - _askers(b)]


def refreshed_wakes(batch_ids, now=None, cfg=None, delivered=False):
    """The wakes still owed for `batch_ids` once the ledger has judged their sessions again, each as the waker that
    asked for it: a session that is back at work, or that no longer costs enough to need his yes, leaves its batch, and
    `sync` closes a batch that is left empty. Only looks: no approval is spent, and the stored texts are kept.
    `delivered` as in `pending_wakes`."""
    cfg = cfg if cfg is not None else cost.load()
    if not cfg['enabled']:
        return []
    now = cost.now_of(now)
    wanted = {current_id(b) for b in batch_ids}
    targets = {t for bid, b in open_batches().items() if bid in wanted for t in b.get('targets') or []}
    by_source = {}
    for target, entry in sorted(ledger.pending().items()):
        if target in targets and isinstance(entry, dict):
            by_source.setdefault(entry.get('source') or 'revive', []).append(target)
    for source, ids in sorted(by_source.items()):
        ledger.admit(source, ids, now=now, cfg=cfg, peek=True)
    sync(now=now, cfg=cfg)
    wanted = {current_id(b) for b in wanted}
    return [w for w in pending_wakes(delivered) if w['batch'] in wanted]


def wake_done(batch_id, now=None):
    now = cost.now_of(now)
    batch_id = current_id(batch_id)
    with ledger._lock():
        stored = _batches()
        batch = stored.get(batch_id)
        if not isinstance(batch, dict) or not isinstance(batch.get('wake'), dict):
            return False
        batch['wake']['delivered_at'] = now
        ledger._write_json('batches.json', stored)
    return True


def questions_session_of_open_batch(session_ids):
    """The open batch whose questions session is one of `session_ids` (local or CLI ids), or None: the sender gate
    lets the `[reanudación]` wake through to it (D8)."""
    wanted = {i for i in session_ids if isinstance(i, str) and i}
    for bid, batch in sorted(open_batches().items()):
        for session in batch.get('questions_sessions') or []:
            if wanted & {session.get('local'), session.get('cli')}:
                return bid
    return None


# ---------------------------------------------------------------- the dialog

def _row_line(row):
    who = row.get('title') or row['session']
    state = 'frío' if row['cache'] == 'cold' else 'caliente'
    if row['unknown']:
        return f"- {who}: coste desconocido (sin registros ni transcripción)"
    typical = f", turno típico ≈ {cost.fmt_tokens(row['typical']['tokens'])}" if row['typical'] else ''
    pct = f" · ≈ {cost.fmt_pct(row['pct'])}" if row['pct'] is not None else ' · sin calibrar'
    return (f"- {who} ({row['model'] or 'modelo desconocido'}, {state}): primera llamada al menos "
            f"{cost.fmt_tokens(row['first_call']['tokens'])}{typical}, ≈ {cost.fmt_price(row['sum']['price'])}{pct}")


PRINTED, PRINTED_KEEP = 'dialogs.json', 30
NOTHING_LEFT = 'Ya no hay nada que decidir sobre las sesiones paradas de «{project}»: no le preguntes nada.'


def find_batch(batch_id):
    batch = _batches().get(batch_id)
    return batch if isinstance(batch, dict) else None


def _leave_awake(targets, now):
    """The pending ones of `targets` that are still stopped. One that runs again leaves the pending list for good: above
    all the questions session itself, which was on it while it slept and is now the one that asks."""
    stopped = cost.supervisor_module('stopped')
    caller = {os.environ.get(name) for name in CALLER_ENV} - {None, ''}
    rows = list(stopped.cold_wake.registry_rows())
    pending = ledger.pending()
    awake = []
    for target in [t for t in targets if t in pending]:
        info = stopped.stopped_info(target, rows=rows, now=now)
        if not info['stopped'] or caller & {target, *info['ids']}:
            awake.append(target)
    if awake:
        ledger.forget_pending(awake)
    return [t for t in targets if t in pending and t not in awake]


def dialog(batch_id, now=None, cfg=None):
    """The developer's dialog for one batch, from fresh estimates: {batch, project, text, choices, groups, sonnet}.
    The text explains what is asked and why without any internal code; `choices` are the options of the first
    question; `groups` the sessions of «Elegir cuáles», at most four per question, most expensive first."""
    cfg = cfg if cfg is not None else cost.load()
    now = cost.now_of(now)
    batch_id = batch_id if batch_id == DESK else current_id(batch_id)
    batch_ids = desk.held_by(desk.caller(), now) if batch_id == DESK else [batch_id]
    found = [find_batch(b) for b in batch_ids]
    if None in found:
        raise KeyError(batch_id)
    elsewhere = desk.answered_where(found[0], now) if batch_id != DESK else ''
    if elsewhere:
        return {'batch': batch_id, 'project': found[0]['project'], 'text': elsewhere, 'choices': [], 'groups': [],
                'sonnet': None, 'required_model': None, 'sessions': []}
    project_of = {t: b['project'] for b in found for t in desk.own_targets(b)}
    several = len(set(project_of.values())) > 1
    project = '», «'.join(sorted(set(project_of.values()))) or (found[0]['project'] if found else 'ningún proyecto')
    targets = _leave_awake(list(project_of), now)
    if not targets:
        return {'batch': batch_id, 'project': project, 'text': NOTHING_LEFT.format(project=project),
                'choices': [], 'groups': [], 'sonnet': None, 'required_model': None, 'sessions': []}
    pending = ledger.pending()
    titles = {t: (f'{project_of[t]}: ' if several else '') + ((pending[t] or {}).get('title') or t) for t in targets}
    view = figures(targets, now, cfg)
    for row in view['rows']:
        row['title'] = titles.get(row['session'])
    fresh = [r['session'] for r in view['rows'] if cost.needs_fresh(r['first_call']['tokens'], cfg)
             or cost.needs_fresh(((pending.get(r['session']) or {}).get('estimate') or {}).get('tokens'), cfg)]
    n = len(view['rows'])
    lines = [f"Hay {_sessions(n)} de «{project}» parada{'s' if n != 1 else ''} que se "
             f"reanudar{'ían' if n != 1 else 'ía'} sola{'s' if n != 1 else ''}. "
             'Reanudar una sesión parada hace que vuelva a leer toda su conversación, y eso gasta tokens del plan: por '
             'eso no sale sin tu visto bueno. Las reanudaciones baratas ya salen solas y no están aquí.', '']
    if fresh:
        lines = ['Las marcadas como nuevas se abrirán en Sonnet desde un resumen y Obsidian, sin reabrir el '
                 'historial. Las cifras comparan la reanudación anterior. El coste real del relevo aún no se conoce.', '']
    lines += [('[Nueva] ' if r['session'] in fresh else '') + _row_line(r) for r in view['rows']]
    lines += ['', f"En total: {_total_words(view['total'])}."]
    lines += view['pct_lines']
    if view['extra']:
        lines.append(view['extra'])
    lines += ['', 'Qué pasa según lo que elijas: «Reanudar todas» las despierta ahora, una por una; «Elegir cuáles» te '
              'pregunta de cuatro en cuatro; «No reanudar ninguna» las deja paradas hasta que tú las abras.']
    choices = [{'label': 'Reanudar todas', 'description': 'Se despiertan todas las sesiones de la lista.'},
               {'label': 'Elegir cuáles', 'description': 'Te pregunto de cuatro en cuatro, las más caras primero.'},
               {'label': 'No reanudar ninguna', 'description': 'Quedan paradas; no se vuelve a preguntar por esta '
                                                               'parada.'}]
    sonnet = None
    if fresh:
        choices[0]['description'] = 'Las largas continúan en sesiones nuevas de Sonnet.'
        lines[-1] = 'Elige todas, solo algunas o ninguna.'
        lines.append('Las sesiones largas quedan pendientes hasta que la nueva confirme el relevo.')
    elif view.get('required_model'):
        lines.append(f"Las elegidas se reanudarán con {view['required_model']}. Si la aplicación no confirma el "
                     'modelo quedarán pendientes. Cambiar de modelo requiere volver a escribir la caché.')
    elif cfg.get('sonnet_path'):
        sview = figures(targets, now, cfg, model='sonnet')
        sonnet = {'total': sview['total'], 'pct': sview['pct']}
        percent = f" (≈ {cost.fmt_pct(sview['pct'])} del límite)" if sview['pct'] is not None else ''
        lines.append(f"Pasarlas a Sonnet costaría {_total_words(sview['total'])}{percent}: la primera llamada se "
                     'escribe siempre en frío.')
        choices.append({'label': 'Pasarlas a Sonnet y reanudar',
                        'description': f"Cada sesión se reanuda con Sonnet: {_total_words(sview['total'])}."})
    rows = view['rows']
    groups = [[r['session'] for r in rows[i:i + GROUP_SIZE]] for i in range(0, len(rows), GROUP_SIZE)]
    return {'batch': batch_id, 'project': project, 'text': '\n'.join(lines), 'choices': choices,
            'groups': groups, 'sonnet': sonnet, 'fresh': fresh, 'required_model': view.get('required_model'),
            'sessions': [{'session': r['session'], 'title': r.get('title'), 'model': r['model'], 'cache': r['cache'],
                          'tokens': r['first_call']['tokens'], 'price': r['sum']['price'], 'pct': r['pct']}
                         for r in rows]}


def keep_printed(view):
    """Remember the texts that were printed for a dialog: the control of questions lets these through, and no other about the
    batch (supervision-hierarchy, I18). Returns the question of each group of «Elegir cuáles»."""
    names = {s['session']: s['title'] or s['session'] for s in view['sessions']}
    groups = [f"Grupo {n} de {len(view['groups'])}: ¿cuáles reanudo? " + '; '.join(names[t] for t in group)
              for n, group in enumerate(view['groups'], 1)]
    batch_ids = sorted(desk.held_by(desk.caller(), cost.now_of(None))) if view['batch'] == DESK else [view['batch']]
    with ledger._lock():
        kept = ledger._read_json(PRINTED, {})
        kept = kept if isinstance(kept, dict) else {}
        for batch_id in batch_ids:
            kept[batch_id] = [*(kept.pop(batch_id, None) or []), view['text'], *groups][-PRINTED_KEEP:]
        ledger._write_json(PRINTED, dict(list(kept.items())[-50:]))
    return groups


def printed(batch_id):
    """The texts that were printed for the dialog of a batch."""
    kept = ledger._read_json(PRINTED, {})
    return list(kept.get(batch_id) or []) if isinstance(kept, dict) else []


# ---------------------------------------------------------------- his answer

class AnswerError(Exception):
    pass


def _may_approve(batch_id, batch, targets, now, cfg, notice=False):
    """An approval is his. A session records one only where he was asked: the questions session of the batch, or the
    session that holds the place of its project (`resume_desk`) or explains its `notice`, with his message in it; and never its
    own. A terminal has no session."""
    ids = desk.caller()
    if not ids:
        return batch
    if ids & set(targets):
        raise AnswerError('a session cannot approve its own resume')
    if notice or batch_id in desk.held_by(ids, now):
        from developer_presence import ordered_here
        readers = cost.supervisor_module('transcripts'), cost.supervisor_module('human_turns')
        reader = type('Reader', (), {'session_files': staticmethod(readers[0].session_files),
                                     'last_proven_human_input': staticmethod(readers[1].last_proven_human_input)})
        cli = next((i for i in ids if not i.startswith('local_')), '')
        ok, why = ordered_here(reader, cfg.get('presence_min') or 20, session_id=cli, now=now)
        if not ok:
            raise AnswerError(f'{why}: an approval needs his answer in this session')
        return dict(batch, desk=next((i for i in ids if i.startswith('local_')), None), by_notice=notice)
    asks = _askers(batch) | _askers({'questions_sessions': questions_sessions(batch.get('project'), batch.get('cwd'))})
    if not ids & asks:
        raise AnswerError(desk.answered_where(batch, now) or 'this session does not ask about this batch: he answers in its '
                          'questions session, or types his order here (`resume-approval approve --order`)')
    return batch


def _answer_desk(approve, deny, sonnet, now, cfg):
    """His one answer about several batches, given to each of them. Everything is checked before the first is recorded."""
    held = {b: set(find_batch(b).get('targets') or []) for b in desk.held_by(desk.caller(), now)}
    unknown = [t for t in (*approve, *deny, *sonnet) if not any(t in targets for targets in held.values())]
    if unknown or not held:
        raise AnswerError('this session is not asking about: ' + (', '.join(unknown) or 'anything'))
    total = {'approved': [], 'denied': [], 'sonnet': [], 'left': [], 'handoffs': []}
    for bid, targets in held.items():
        mine = [[t for t in chosen if t in targets] for chosen in (approve, deny, sonnet)]
        done = answer(bid, *mine, now=now, cfg=cfg) if any(mine) else {'left': sorted(targets)}
        for key, rows in done.items():
            total[key] += rows
    return total


def answer(batch_id, approve=(), deny=(), sonnet=(), now=None, cfg=None, notice=False):
    """Record his choice for the sessions of one batch: each `approve`d one gets a one-shot approval of the figure the
    batch showed, each `deny`ed one a denial, each `sonnet` one an approval priced on Sonnet (only while the piece's
    `sonnet_path` switch is on). `notice`: he said it where the desktop notice of this batch was explained to him. The answered
    sessions leave the pending list; the batch is answered when none is left. Returns {'approved', 'denied', 'sonnet', 'left'}."""
    cfg = cfg if cfg is not None else cost.load()
    now = cost.now_of(now)
    if batch_id == DESK:
        return _answer_desk(approve, deny, sonnet, now, cfg)
    batch_id = current_id(batch_id)
    batch = find_batch(batch_id)
    if batch is None or batch.get('status') != 'open':
        raise AnswerError(f'no open batch {batch_id}')
    if sonnet and not (cfg.get('sonnet_path') or cfg.get('required_sonnet')):
        raise AnswerError('the Sonnet path is off (`sonnet_path` in the resume-approval piece)')
    wanted = list(approve) + list(deny) + list(sonnet)
    if len(set(wanted)) != len(wanted):
        raise AnswerError('a session appears in more than one choice')
    unknown = [t for t in wanted if t not in (batch.get('targets') or [])]
    if unknown:
        raise AnswerError('not in this batch: ' + ', '.join(unknown))
    if approve or sonnet:
        batch = _may_approve(batch_id, batch, [*approve, *sonnet], now, cfg, notice)
    pending = ledger.pending()
    estimator = cost.Estimator(now=now, cfg=cfg)
    required = estimator.required_sonnet
    fresh = []
    if cfg.get('fresh_context_tokens', 0) > 0:
        with cost.records_scope():
            fresh = [t for t in (*approve, *sonnet)
                     if cost.needs_fresh(((pending.get(t) or {}).get('estimate') or {}).get('tokens'), cfg)
                     or cost.needs_fresh(estimator.estimate(t)['first_call']['tokens'], cfg)]
        approve = [t for t in approve if t not in fresh]
        sonnet = [t for t in sonnet if t not in fresh]
        wanted = [t for t in wanted if t not in fresh]
    if required is not None and (approve or sonnet):
        if not required:
            raise AnswerError('invalid required_sonnet model in resume-approval')
        # Preflight the entire selection before recording even one decision.
        with cost.records_scope():
            missing = [t for t in (*approve, *sonnet) if not cost.confirmed_model(t, required)]
        if missing:
            raise AnswerError(f'Confirm {required} with set_session_model and get_session before approval: '
                              + ', '.join(missing))
        sonnet, approve = [*approve, *sonnet], []
    handoffs = []
    if fresh:
        handoff = cost.supervisor_module('handoff')
        for target in fresh:
            try:
                handoffs.append(handoff.reserve(target, required, now, batch))
            except (ValueError, OSError, SystemExit) as exc:
                why = exc if not isinstance(exc, SystemExit) else 'Su carpeta no es un proyecto: solo puede seguir si él la abre.'
                handoffs.append(f'Relevo pendiente para {target}. {why}')
    for target in wanted:
        stored = (pending.get(target) or {}).get('estimate')
        if target in sonnet:
            est = estimator.estimate(target, model=required or 'sonnet')
            stored = {'tokens': est['first_call']['tokens'], 'price': est['first_call']['price'], 'model': est['model'],
                      'cache': est['cache']}
        decision = 'deny' if target in deny else 'sonnet' if target in sonnet else 'approve'
        ledger.record_decision(target, decision, batch=batch_id, estimate=stored, at=now, cfg=cfg,
                               text=(pending.get(target) or {}).get('text'))
    ledger.forget_pending(wanted)
    left = [t for t in batch.get('targets') or [] if t in ledger.pending()]
    with ledger._lock():
        stored_batches = _batches()
        if isinstance(stored_batches.get(batch_id), dict):
            stored_batches[batch_id]['targets'] = left
            stored_batches[batch_id]['updated'] = now
            if not left:
                stored_batches[batch_id]['status'] = 'answered'
            ledger._write_json('batches.json', stored_batches)
    if not left:
        notice_client.resolve(notice_key(batch))
    if not left and batch.get('cwd'):
        summary = f'{len(approve)} aprobadas, {len(sonnet)} con Sonnet, {len(deny)} rechazadas'
        _ask_queue('answer', batch.get('item') or batch_id, '--text', summary)
    result = {'approved': list(approve), 'denied': list(deny), 'sonnet': list(sonnet), 'left': left}
    if handoffs:
        result['handoffs'] = handoffs
    return result


def settle_handoff(batch_id, target, now):
    """Retire only this target, closing its question after the last confirmed handoff."""
    batch_id = current_id(batch_id)
    with ledger._lock():
        stored = _batches()
        batch = open_batches(stored).get(batch_id)
        if not batch or target not in batch['targets']:
            return
        batch['targets'].remove(target)
        batch['updated'] = now
        if not batch['targets']:
            batch['status'] = 'answered'
        ledger._write_json('batches.json', stored)
    if not batch['targets'] and batch.get('cwd'):
        _ask_queue('answer', batch.get('item') or batch_id, '--text', 'Relevo confirmado en Sonnet.')


def listing():
    """What `resume-approval list` shows: the open batches and the pending targets that belong to none."""
    batches = open_batches()
    covered = {t for b in batches.values() for t in b.get('targets') or []}
    return {'batches': [dict(b, id=bid) for bid, b in sorted(batches.items())],
            'unbatched': sorted(t for t in ledger.pending() if t not in covered)}
