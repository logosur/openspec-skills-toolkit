"""The approval ledger and the verdict of one wake (change resume-cost-approval, D4 and D4b).

Every waker (D7) and the sender gate (D8) call `admit` before they deliver. The store lives under
`~/.claude/state/resume-approval/` behind one flock: `pending.json` (one entry per target waiting for his yes, with
the waker's text), `approvals.json` (his decisions: approve, deny or sonnet, each one-shot and expiring),
`decisions.log` (every verdict, one JSON line, with the figure it was taken on) — the open batches of `batches.json`
are the batch half (group 4). With the piece off, every target is granted and nothing is written: today's behaviour.

The verdict of one stopped target: `DENIED` when he said no to this target after the stop began; `GRANT` on an unspent
approval younger than `approval_valid_min` whose estimate still holds (the estimate at send above
`reestimate_factor` times the one he approved sends it back to `WAIT approval` with the new figure); `WAIT approval`
when the wake is expensive by D4b — its cold first call writes `ask_from_tokens` tokens or more (0 asks for every
stopped target, his first answer), its percent of a calibrated window reaches `ask_from_pct`, the cold first-call
tokens let out below the threshold in the last `burst_window_min` minutes plus this one reach `burst_tokens`, or its
cost is unknown — and `GRANT below threshold`, logged with its figure, otherwise. With `app_close_grace_min` above 0 an
expensive wake of what the app's own closing stopped is a `GRANT` too, once per closure (`_app_closure`). With `decided_by:
"machine"` nothing waits for him (`resume_machine`): an expensive wake goes, or waits for use or for its turn. Exit 0 when
every target was granted, 75 when any waits or was denied. There is no time-out that resumes anything.
"""
from __future__ import annotations

import fcntl
import json
import os
import time

import resume_calibration as calibration
import resume_cost as cost
import resume_machine as machine
import safe_state
import switch_pass

GRANT = 'GRANT'
BELOW = 'GRANT below threshold'
WAIT = 'WAIT approval'
DENIED = 'DENIED'
GRANTED = (GRANT, BELOW)
RETURN_S = 600      # a wake let out that reached nobody in this time was not sent: the approval is his again
KEEP_DAYS = 30          # approvals older than this are pruned on write

DECISIONS = ('approve', 'deny', 'sonnet')
LOST = 'lost'           # a mark in approvals.json: what he had decided before it is not known


def _path(name):
    return os.path.join(cost.state_dir(), name)


def _lock():
    """Exclusive flock of the store, shared by every writer (admit, his answers, the batch)."""
    os.makedirs(cost.state_dir(), exist_ok=True)
    fh = open(_path('store.lock'), 'a')
    fcntl.flock(fh, fcntl.LOCK_EX)
    return fh


def _read_json(name, default):
    """A store file. A damaged or lost one is kept aside, its last good copy is read and he is told once: it is never taken for an
    empty one."""
    return safe_state.read(_path(name), default, kind=type(default), on_damage=lambda kept: _say_damaged(name, kept))


def _say_damaged(name, kept, lost='lo que esperaba tu visto bueno se te volverá a preguntar.'):
    import resume_batch     # it imports this module
    if machine.decides(cost.load()):
        lost = 'lo que rechazaste se sigue respetando según el registro de decisiones.'
    resume_batch.notify('Claude: un registro de las reanudaciones estaba dañado',
                        f'{name}: ' + ('se sigue con la última copia buena.' if kept else f'no había copia buena; {lost}')
                        + f' El dañado queda en {_path(name)}{safe_state.DAMAGED}', 'resume:damaged', state=name)


def _say_spent(title):
    import resume_batch
    resume_batch.notify('Claude: una supervisora no consigue seguir tras el cambio de cuenta',
                        f'«{title}»: el límite de uso la ha cortado {switch_pass.MAX_PASSES} veces. No se reanuda más sin tu '
                        'visto bueno, que se te pide con las demás reanudaciones.', f'resume:spent:{title}')


def _write_json(name, data):
    os.makedirs(cost.state_dir(), exist_ok=True)
    tmp = _path(name) + f'.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
    safe_state.copy(_path(name), data)     # first: the copy is never older than the file, so it cannot give a yes twice
    os.replace(tmp, _path(name))


def _read_approvals():
    """His decisions and the passes used. When they are gone with no copy, one `lost` mark takes their place: no stop that began
    before it is woken until he is asked again, because he may have refused it. The caller holds the lock."""
    path = _path('approvals.json')
    bare = not safe_state.copied(path, list)
    unreadable = bare and safe_state.damaged(path, list)
    missing = bare and not os.path.exists(path) \
        and any(r.get('reason') in ('approval', 'denied', switch_pass.REASON) for r in _read_decisions())
    found = [a for a in _read_json('approvals.json', []) if isinstance(a, dict)]
    if unreadable or missing:
        found = [{'decision': LOST, 'target': None, 'at': cost.now_of(None)}]
        if missing:
            _say_damaged('approvals.json', False)
        _write_json('approvals.json', found)
    return found


def _read_decisions():
    """The decision rows of `decisions.log`, oldest first; a line that cannot be read is skipped, never raised."""
    out = []
    try:
        with open(_path('decisions.log'), encoding='utf-8') as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and isinstance(rec.get('target'), str):
                    out.append(rec)
    except OSError:
        pass
    return out


def _log_decision(row):
    with open(_path('decisions.log'), 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')


def _last_word(approvals, ids):
    """The newest thing he decided about a session, which answers to `ids`, or None. A pass of the account switch is not a decision of his."""
    his = [a for a in approvals if a.get('target') in ids and a.get('decision') in DECISIONS]
    return max(his, key=lambda a: a.get('at') or 0, default=None)


def _refused(approvals, target, info):
    """His no still stands: it is his last word about this session, and the session has run nothing after it. What stopped it
    meanwhile (idle, another account, a pause) is not a new fact to decide on; only his answer or a turn there is."""
    word = _last_word(approvals, {target, *(info.get('ids') or [])})
    return word is not None and word['decision'] == 'deny' and not switch_pass.delivered(info, word)


def _newest_entry(approvals, target, decision):
    """The newest entry of `target` with this decision, or None."""
    found = None
    for entry in approvals:
        if entry.get('target') == target and entry.get('decision') == decision:
            if found is None or (entry.get('at') or 0) > (found.get('at') or 0):
                found = entry
    return found


def record_decision(target, decision, batch=None, estimate=None, at=None, cfg=None, text=None, order=None):
    """One decision of his for `target` (what the dialog's `answer` writes, group 4): approve, deny or sonnet. An
    approval is one-shot (`spent_at` is set by the wake it lets out) and expires after `approval_valid_min`."""
    assert decision in DECISIONS
    cfg = cfg if cfg is not None else cost.load()
    now = cost.now_of(at)
    with _lock():
        approvals = _read_approvals()
        approvals.append({'target': target, 'batch': batch, 'decision': decision, 'at': now,
                         'expires': now + float(cfg['approval_valid_min']) * 60, 'spent_at': None,
                         'estimate': estimate, 'text': text, 'order': order})
        approvals = [a for a in approvals if (a.get('at') or 0) >= now - KEEP_DAYS * 86400
                     or a.get('decision') == 'deny' and a is _last_word(approvals, {a.get('target')})]
        _write_json('approvals.json', approvals)


def _burst_sum(account, now, cfg, decision_rows, skip=None, this_call=()):
    """The cold first-call tokens of the wakes let out below the threshold in the last `burst_window_min` minutes on
    `account` (every account when it cannot be told): {tokens, count}. D4b rule 3: a warm wake adds nothing, a target
    counts once however often it was asked about, and a look adds nothing. A wake let out because the app's closing
    stopped it counts as well: nobody was asked about it either.

    What counts is what was let out. A row logged by a `peek` is a look: the waker that delivers through a message
    asks again at the send, and that second ask, which is not a peek, is the wake and writes its own row. The rows of
    `this_call` (the targets granted so far by the question being answered) do count, peeks included, so one question
    for ten cheap targets cannot let all ten out. The rows of `skip` (the target being asked) are left out: a waker's
    look and the gate's check of one wake are one wake."""
    floor = now - float(cfg['burst_window_min']) * 60
    gone = _burst_rows(account, floor, decision_rows, skip, this_call)
    return {'tokens': sum(tokens for _, tokens in gone.values()), 'count': len(gone)}


def _burst_rows(account, floor, decision_rows, skip, this_call, unknown=0):
    """{target: (at, cold tokens)} of the wakes let out since `floor` (`_burst_sum`); one of unknown cost counts `unknown`."""
    out = {}
    rows = [(row, False) for row in decision_rows] + [(row, True) for row in this_call]
    for row, mine in rows:
        if row.get('verdict') != BELOW and not row.get('app_closed'):
            continue
        if not isinstance(row.get('at'), (int, float)) or row['at'] <= floor:
            continue
        if row.get('peek') and not mine:
            continue
        if skip is not None and row.get('target') == skip:
            continue
        if account is None or row.get('account') in (None, account):
            tokens = row.get('cold_tokens')
            out[row.get('target')] = row['at'], unknown if tokens is None else tokens     # the newest row of a target counts
    return out


def expensive(est, cfg, pct, burst):
    """Which rule of D4b makes this wake expensive: ('unknown'|'tokens'|'pct'|'burst', detail) or (None, ''). The
    figures are the piece's configuration; a cheap wake answers None."""
    if est['unknown'] or est['cold_tokens'] is None:
        return 'unknown', 'coste desconocido'
    cold = est['cold_tokens'] or 0
    if cfg['ask_from_tokens'] <= 0:
        return 'tokens', 'every stopped target asks (ask_from_tokens 0)'
    if cold >= cfg['ask_from_tokens']:
        return 'tokens', cost.fmt_tokens(cold)
    if pct is not None and pct >= cfg['ask_from_pct']:
        return 'pct', f'{cost.fmt_pct(pct)} de una ventana'
    if cold + burst['tokens'] >= cfg['burst_tokens']:
        return 'burst', (f"varias reanudaciones seguidas: {burst['count']} en {int(cfg['burst_window_min'])} min, "
                         f"{cost.fmt_tokens(burst['tokens'])} en total")
    return None, ''


def _last_run(info):
    """Epoch of the last time the session did something: its newest recorded call or the newest message of its
    transcript, or None. Not `last_activity`: the app writes to the transcript of a session that does nothing."""
    stamps = [cost.last_call_ts(info['ids'])]
    transcripts = cost.supervisor_module('transcripts')
    for cli in (one for one in info['ids'] if not one.startswith('local_')):
        path, _ = transcripts.session_files(cli, info.get('cwd'))
        if path:
            stamps += [rec['_ts'] for rec in transcripts.conv_records(path)[-1:]]
    return max((ts for ts in stamps if ts), default=None)


def _ran_since(info, at):
    """True when a message reached the session after `at`: it is in a turn, it answered, or the limit cut it. Nothing else says
    so: that it became idle, or that the account changed again, dates a stop and is no turn."""
    return info['busy'] or switch_pass.delivered(info, {'at': at}) or (_last_run(info) or 0) > at


def _spent(entry, info, now):
    """Whether the wake of this approval went out. One that the gate let pass and that reached nobody in `RETURN_S` was refused
    by another control or never delivered, so his yes still stands, until it expires."""
    at = entry.get('spent_at')
    if at is None:
        return False
    return bool(entry.get('settled')) or now - at < RETURN_S or _ran_since(info, at)


def _app_closure(target, info, now, cfg, decision_rows):
    """When the app closed (epoch), if that is what stopped this session and `app_close_grace_min` lets it resume without
    asking: it was in use within that many minutes before the app closed, it has not run since the app came back, and no
    wake went out for that closing yet. None in any other case, and when the closing or the last use is not known."""
    grace = float(cfg['app_close_grace_min']) * 60
    if grace <= 0:
        return None
    try:
        last = _last_run(info)
        closures = cost.scoped('app', ('closures', now), lambda: cost.supervisor_module('app_death').closures(now))
    except Exception:
        return None
    for closed, back in reversed(closures if last is not None else []):
        if closed - grace <= last < back:
            spent = any(row.get('target') == target and row.get('app_closed') and not row.get('peek')
                        and row.get('at', 0) >= closed for row in decision_rows)
            return None if spent else closed
    return None


def admit(source, targets, text=None, now=None, cfg=None, estimator=None, peek=False, as_stopped=False,
          switch=None):
    """The verdict for every target of one waker (D4). Returns {'enabled', 'results': [{target, verdict, reason,
    tokens, cold_tokens, price, pct, project, rule}]}; the exit code is 0 when every target was granted, else 75.
    Nothing is written with the piece off. With `peek` an approval that grants is not spent: a waker that delivers
    through a message (the sender gate asks again and spends it) only looks; a waker that delivers on its own asks
    without `peek`, and that ask spends. `text` is the waker's message for a waiting target: one string for all, or a
    {target: text} dict. With `as_stopped` every target is judged as if its process had ended (a hung session is in a
    turn and would pass unlooked at); with `peek` too it only looks: nothing enters or leaves his batch. `switch` is
    the account switch the waker acts for (`switch_pass`): it changes nothing unless `after_switch_supervisors` is on."""
    now = cost.now_of(now)
    cfg = cfg if cfg is not None else cost.load()
    targets = list(dict.fromkeys(t for t in targets if isinstance(t, str) and t))
    if not cfg['enabled']:
        return {'enabled': False, 'results': [{'target': t, 'verdict': GRANT, 'reason': 'off'} for t in targets]}
    with cost.records_scope():   # the call records are read once for every target and every calibration
        return _admit(source, targets, text, now, cfg, estimator, peek, as_stopped, switch)


def _admit(source, targets, text, now, cfg, estimator, peek, as_stopped=False, switch=None):
    stopped, asleep = cost.supervisor_module('stopped'), cost.supervisor_module('asleep')
    registry = list(stopped.cold_wake.registry_rows())   # read once; a generator would be empty for the second target
    if estimator is None:
        estimator = cost.Estimator(now=now, cfg=cfg)
    account, windows, extra = calibration.current_account()
    spent = bool(switch) and not peek and switch_pass.spent(windows, extra, now)
    by_machine = machine.decides(cfg)
    # an account switch looks at the use of the new account itself and wakes in waves of its own
    in_waves = bool(switch) or source == 'account-switch'
    held = machine.hold(windows, extra, cfg, now) if by_machine and not (in_waves and peek) else None
    results = []
    with _lock():
        pending = _read_json('pending.json', {})
        pending = pending if isinstance(pending, dict) else {}
        approvals = _read_approvals()
        decision_rows = _read_decisions()
        handoff = cost.supervisor_module('handoff')
        transfers = handoff.read()
        if cfg.get('fresh_context_tokens', 0) > 0:
            # Price estimation already read the call logs. A prompt hook must never scan them again.
            model = getattr(estimator, 'required_sonnet', None)
            if cost.sonnet_version(model) > cost.sonnet_version(_read_json('sonnet.json', {}).get('model')):
                _write_json('sonnet.json', {'model': model})
        this_call = []
        for target in targets:
            info = stopped.stopped_info(target, rows=registry, now=now,
                                        **({'as_stopped': True} if as_stopped else {}))
            est = estimator.estimate(target, info=info)
            price = est['first_call']['price']
            pct = calibration.max_percent(price, account=account, windows=windows, now=now, cfg=cfg)
            verdict, reason, rule, burst, app_closed = GRANT, 'not-stopped', None, None, None
            unknown, until, why_not = False, None, ''
            if handoff.redirected(transfers, info.get('ids') or [target]):
                verdict, reason = DENIED, 'replaced by fresh session'
            elif info['stopped'] and asleep.holds(target, info.get('cwd'), info.get('ids') or ()):
                verdict, reason, rule = DENIED, 'asleep by his order', 'asleep'
            elif info['stopped']:
                lost = _newest_entry(approvals, None, LOST)
                unknown = lost is not None and not switch_pass.delivered(info, lost)     # as `_refused`: it may have been a no
                if _refused(approvals, target, info):
                    verdict, reason = DENIED, 'denied'
                elif by_machine and unknown and machine.refused_before(decision_rows, {target, *(info.get('ids') or [])}, info):
                    verdict, reason = DENIED, 'denied'
                elif by_machine and (why_not := machine.useless(target, info, source, now)):
                    verdict, reason, rule = DENIED, why_not, 'useless'
                elif spent:
                    verdict, reason, rule, until = WAIT, switch_pass.SPENT, 'spent', spent[0]
                elif cost.needs_fresh(est['first_call']['tokens'], cfg):
                    verdict, reason, rule = WAIT, 'fresh Sonnet session required', 'handoff'
                else:
                    approval = _newest_entry(approvals, target, 'approve')
                    sonnet = _newest_entry(approvals, target, 'sonnet')
                    if sonnet is not None and (approval is None or (sonnet.get('at') or 0) > (approval.get('at') or 0)):
                        approval = sonnet
                    usable = approval if approval and (approval.get('expires') or 0) > now \
                        and not _spent(approval, info, now) else None
                    approved_tokens = ((usable or {}).get('estimate') or {}).get('tokens') \
                        if isinstance((usable or {}).get('estimate'), dict) else None
                    required = getattr(estimator, 'required_sonnet', None)
                    if usable is not None and required is not None and (
                            (usable.get('estimate') or {}).get('model') != required
                            or not cost.confirmed_model(target, required)):
                        verdict, reason, rule = WAIT, 'confirm Sonnet before resuming', 'model'
                    elif usable is not None and not by_machine and isinstance(approved_tokens, (int, float)) \
                            and est['first_call']['tokens'] is not None \
                            and est['first_call']['tokens'] > cfg['reestimate_factor'] * approved_tokens:
                        verdict, reason, rule = WAIT, 'reestimate', 'reestimate'
                    elif usable is not None:
                        if required:
                            est = estimator.estimate(target, model=required, info=info)
                            price = est['first_call']['price']
                            pct = calibration.max_percent(price, account=account, windows=windows, now=now, cfg=cfg)
                        verdict, reason = GRANT, 'approval'
                        if not peek:
                            approval['spent_at'] = now
                    elif by_machine:
                        gone = {} if in_waves else _burst_rows(account, now - float(cfg['burst_window_min']) * 60, decision_rows,
                                                               target, this_call, unknown=machine.ASSUMED)
                        wait, rule = held, 'hold'
                        if not wait:
                            wait, rule = machine.pace(est['cold_tokens'], gone, windows, cfg, now), 'pace'
                        verdict, reason, rule = (WAIT, machine.reason(wait), rule) if wait else (BELOW, 'the machine decides', None)
                        until = wait[1] if wait else None
                    else:
                        burst = _burst_sum(account, now, cfg, decision_rows, skip=target, this_call=this_call)
                        rule, why = ('lost', 'sus decisiones anteriores no se pueden leer') if unknown \
                            else expensive(est, cfg, pct, burst)
                        if rule not in (None, 'unknown'):
                            app_closed = _app_closure(target, info, now, cfg, decision_rows)
                        if app_closed is not None:
                            verdict, reason, rule = GRANT, 'the app closed while it was in use', None
                        elif rule is not None:
                            verdict, reason = WAIT, why
                        else:
                            verdict, reason = BELOW, 'below threshold'
            passed = event_id = None
            if verdict == BELOW or app_closed is not None:     # cheap enough to ask him nothing, and still one of a wave
                event_id = switch_pass.holds(target, info, switch, peek, approvals, windows, extra, cfg, now)
                if event_id:
                    verdict, passed, app_closed = WAIT, 'wave', None
            elif verdict == WAIT and not by_machine and not unknown and rule != 'spent':
                passed, event_id = switch_pass.verdict(target, info, switch, peek, approvals, windows, extra, cfg, now)
            if passed == 'grant':
                verdict, reason, rule = GRANT, switch_pass.REASON, None
                if not peek:
                    switch_pass.spend(target, info, event_id, approvals, now, est['first_call']['tokens'])
            elif passed == 'spent':      # never silently: it goes to his question like any other, and he is told its name
                if switch_pass.first_told(target, info, event_id, approvals, now):
                    _say_spent(info.get('title') or target)
                passed = None
            elif passed == 'wave':
                reason, rule = 'the account switch wakes it in its wave', 'switch'
            row = {'at': now, 'target': target, 'verdict': verdict, 'reason': reason, 'source': source,
                   'tokens': est['first_call']['tokens'], 'cold_tokens': est['cold_tokens'], 'price': price,
                   'pct': pct, 'account': account, 'project': est['project'], 'figure_from': est['source']}
            if app_closed is not None:
                row['app_closed'] = app_closed
            if passed:
                row['switch'] = event_id
            if peek:
                row['peek'] = True
            _log_decision(row)
            this_call.append(row)
            if by_machine:
                pending.pop(target, None)
            elif rule == 'spent' or (as_stopped and peek):
                pass        # spent: the switch sends it again when the account answers; a look moves nothing of his batch
            elif verdict == WAIT and passed is None:
                old = pending.get(target) if isinstance(pending.get(target), dict) else {}
                title = info.get('title')
                entry = {'target': target, 'project': est['project'], 'source': source, 'reasons': info['reasons'],
                         'cwd': est.get('root') or info.get('cwd'), 'title': title,
                         'text': (text.get(target) if isinstance(text, dict) else text) or old.get('text'),
                         'first_asked': old.get('first_asked') or _iso(now), 'last_asked': _iso(now),
                         'event': info.get('event'), 'rule': rule,
                         'estimate': {'tokens': est['first_call']['tokens'], 'price': price,
                                      'model': est['model'], 'cache': est['cache']}}
                if rule == 'burst':
                    entry['burst'] = burst
                pending[target] = entry
            elif target in pending:
                # granted at last, or denied and settled: it stops waiting for his yes
                pending.pop(target, None)
            results.append({'target': target, 'verdict': verdict, 'reason': reason, 'rule': rule,
                            'tokens': est['first_call']['tokens'], 'cold_tokens': est['cold_tokens'],
                            'price': price, 'pct': pct, 'project': est['project'], 'figure_from': est['source'],
                            **({'until': until} if until else {})})
        _write_json('pending.json', pending)
        _write_json('approvals.json', approvals)
    return {'enabled': True, 'results': results}


def forget_pending(targets):
    """Drop `targets` from the pending list (his answer settled them: an approval or a denial now stands for each, and
    the next `admit` reads it). Returns the entries removed, {target: entry}."""
    removed = {}
    with _lock():
        pending = _read_json('pending.json', {})
        pending = pending if isinstance(pending, dict) else {}
        for target in targets:
            if target in pending:
                removed[target] = pending.pop(target)
        if removed:
            _write_json('pending.json', pending)
    return removed


def approved_unspent(now=None, cfg=None, settle=True):
    """The approvals he gave that no wake has used yet and that still hold, newest per session: [{target, decision,
    text, batch, at, expires, project, cwd}] (D6: whoever goes first delivers it, the gate spends it). One whose session is
    gone, or ran after his yes, is closed as settled and not listed (`settle` off: not listed, and nothing is written); any
    other keeps it, whatever has dated its stop since. A project he paused after his yes is not listed and nothing is written.
    Nothing with the piece off."""
    now = cost.now_of(now)
    cfg = cfg if cfg is not None else cost.load()
    if not cfg['enabled']:
        return []
    stopped, asleep = cost.supervisor_module('stopped'), cost.supervisor_module('asleep')
    registry = list(stopped.cold_wake.registry_rows())
    out = []
    with _lock():
        approvals = _read_approvals()
        newest = {}
        for entry in approvals:
            if entry.get('decision') in ('approve', 'sonnet') and not entry.get('settled') and (entry.get('expires') or 0) > now:
                if entry['target'] not in newest or (entry.get('at') or 0) > (newest[entry['target']].get('at') or 0):
                    newest[entry['target']] = entry
        changed = False
        handoff = cost.supervisor_module('handoff')
        transfers = handoff.read()
        for target, entry in sorted(newest.items()):
            info = stopped.stopped_info(target, rows=registry, now=now)
            if handoff.redirected(transfers, info.get('ids') or [target]) or cost.needs_fresh(
                    (entry.get('estimate') or {}).get('tokens'), cfg):
                continue
            quiet = asleep.holds(target, info.get('cwd'), info.get('ids') or ()) or _refused(approvals, target, info)
            if quiet or _spent(entry, info, now) or (info.get('paused_at') or 0) > (entry.get('at') or 0):
                continue
            gone = not info['stopped'] and not info['busy'] and info['last_activity'] is None
            if gone or _ran_since(info, entry.get('at') or 0):
                entry['spent_at'] = entry.get('spent_at') or now      # nothing left to wake, or he woke it himself
                entry['settled'] = True
                changed = True
                continue
            out.append({'target': target, 'decision': entry['decision'], 'text': entry.get('text'),
                        'batch': entry.get('batch'), 'at': entry.get('at'), 'expires': entry.get('expires'),
                        'project': info.get('project') or (entry.get('estimate') or {}).get('project'),
                        'cwd': info.get('cwd')})
        if changed and settle:
            _write_json('approvals.json', approvals)
    return out


def undelivered(now=None, cfg=None, after_s=0, key=None):
    """[{target, ids, at, cwd, key}] of the sessions he said yes to `after_s` ago or more and that ran nothing since, sent or
    not, expired or not: a yes of his is owed until its session has a turn. Left out: his newer no, one that sleeps by his
    order, one of a paused project and one that is gone or was replaced. With `key`, only those of that project: the
    others are told from their folder, before anything is read about what they did. Read only."""
    now = cost.now_of(now)
    cfg = cfg if cfg is not None else cost.load()
    if not cfg['enabled']:
        return []
    newest = {}
    for entry in _read_json('approvals.json', []):
        if isinstance(entry, dict) and entry.get('decision') in DECISIONS and entry.get('target') \
                and (entry.get('at') or 0) >= (newest.get(entry['target']) or {}).get('at', 0):
            newest[entry['target']] = entry
    owed = [a for a in newest.values() if a['decision'] != 'deny' and not a.get('settled')
            and now - (a.get('at') or 0) >= after_s]
    if not owed:
        return []
    stopped, asleep, providers, kinds, handoff, locks = (cost.supervisor_module(one) for one in (
        'stopped', 'asleep', 'providers', 'kinds', 'handoff', 'lock'))
    cold_wake = cost.supervisor_module('cold_wake')
    transfers, out, registry = handoff.read(), [], list(cold_wake.registry_rows())
    with cost.records_scope():      # one reading of the app records and of the call records for every session asked
        def repository(folder):
            # a folder that is not on this machine has no repository: asked, the resolver says so on stderr every round
            return cost.scoped('repository', folder,
                               lambda: locks.repository_of(folder) if os.path.isdir(folder) else None)

        for entry in owed:
            target = entry['target']
            if key is not None:
                folder = stopped.identity(target, cold_wake.matching(registry, [target]))[1]
                if not folder or repository(folder) != key:
                    continue
            info = stopped.stopped_info(target, rows=registry, now=now)
            ids, cwd = info.get('ids') or [target], info.get('cwd')
            if not cwd or _ran_since(info, entry.get('at') or 0) or asleep.holds(target, cwd, ids) \
                    or providers.pause_of(cwd) or handoff.redirected(transfers, ids) \
                    or kinds.gone(target, repository(cwd)):
                continue
            out.append({'target': target, 'ids': ids, 'at': entry.get('at'), 'cwd': cwd, 'key': repository(cwd)})
    return out


def _iso(epoch):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(epoch))


def exit_code(results):
    return 0 if all(r['verdict'] in GRANTED for r in results) else 75


def pending():
    """The entries waiting for his yes, {target: entry} (read only)."""
    data = _read_json('pending.json', {})
    return data if isinstance(data, dict) else {}


def log_rows(last=50):
    """The newest `last` decision rows, newest last (what `resume-approval log` prints)."""
    rows = _read_decisions()
    return rows[-max(1, int(last)):]
