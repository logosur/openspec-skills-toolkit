"""Who decides an expensive wake: the machine, unless `decided_by` of the `resume-approval` piece is exactly `"him"`, who is then
asked. Absent, empty or unknown is the machine: no damaged or old configuration turns a wake into a question.

With it no wake is ever a question: not for its size, nor for an unknown cost, several in a row or a ledger that cannot be read.
A wake goes, or it waits for something that arrives by itself:
- `hold`: the account has (almost) no use left, or the wake would be paid as extra usage. Until the window resets;
- `pace`: several have just gone, and the account has a 5-hour window they could empty (or its use cannot be read). One always goes.
What he refused and what sleeps by his order stay as they are (`resume_ledger`), and `useless` names what nobody needs awake."""
import datetime
import glob
import json
import os
import time

import resume_cost as cost
import switch_pass

ASSUMED = 200000                    # what a wake of unknown cost counts for in the pace
REFUSED = 'denied'
BY_ITSELF = 'sale sola'             # in the reason of every wait that no answer of his changes


def decides(cfg):
    return cfg.get('decided_by') != 'him'


def reason(wait):
    return f'{wait[0]}; {BY_ITSELF} {at(wait[1])}'


def _resets(window):
    try:
        return datetime.datetime.fromisoformat(window['resets_at'].replace('Z', '+00:00')).timestamp()
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def hold(windows, extra, cfg, now):
    """(why, until or None) when the account has no use for a wake now, else None."""
    out = switch_pass.spent(windows, extra, now)
    if out:
        return 'la cuenta no tiene uso', out[0]
    full = {name: w for name, w in (windows or {}).items() if isinstance(w, dict) and (_resets(w) or now + 1) > now}
    five = full.get('five_hour')
    if five and (switch_pass._number(five.get('utilization')) or 0) >= cfg['hold_from_pct']:
        return 'a la cuenta casi no le queda uso en esta ventana de 5 horas', _resets(five)
    if switch_pass.bills_extra(full, extra, cfg):
        return 'se cobraría como uso extra', max((_resets(w) or 0 for w in full.values()
                                                  if (switch_pass._number(w.get('utilization')) or 0) >= cfg['extra_usage_from_pct'])) or None
    return None


def pace(cold, gone, windows, cfg, now):
    """(why, until) when the wakes already let out ({target: (at, tokens)}, `resume_ledger._burst_rows`) and this one reach
    `burst_tokens`, else None."""
    if cold == 0 or not gone or windows and 'five_hour' not in windows:
        return None
    left, total = sorted(gone.values()), sum(tokens for _, tokens in gone.values())
    cold = ASSUMED if cold is None else cold
    until = None
    while left and cold + total >= cfg['burst_tokens']:
        at, tokens = left.pop(0)
        total, until = total - tokens, at + float(cfg['burst_window_min']) * 60
    return until and ('acaban de salir otras reanudaciones y van de pocas en pocas', until)


def refused_before(rows, ids, info):
    """True when the log of decisions says he had refused this session and it has run nothing since: what stands for his no when the
    file of his decisions is lost."""
    said = [r for r in rows if r.get('target') in ids and r.get('reason') == REFUSED]
    return bool(said) and not switch_pass.delivered(info, {'at': max(r.get('at') or 0 for r in said)})


def useless(target, info, source, now):
    """Why nobody needs this stopped session awake, or ''. Anything that cannot be read is no reason to leave it."""
    try:
        return _useless({target, *(info.get('ids') or [])}, info, source, now)
    except Exception:
        return ''


def _useless(ids, info, source, now):
    import helper_policy

    records = [r for r in (cost.app_record_of(one) for one in sorted(ids)) if r]
    if any(r.get('isArchived') for r in records):
        return 'está archivada'
    if ids & helper_policy.retired_ids():
        return 'es una sesión auxiliar que aquí está apagada'
    title = next((r['title'] for r in records if r.get('title')), None) or info.get('title')
    if cost.supervisor_module('revival').is_questions_title(title) and _nothing_to_show(info.get('cwd')):
        return 'es una sesión de preguntas y no hay ninguna que enseñar'
    if source not in ('gate', 'rc', 'rc-ping') and _finished(ids, info, now):     # a message with new work, or its Remote Control, is not a resume
        return 'ya terminó y solo falta archivarla'
    return ''


def _nothing_to_show(cwd):
    queue, due = cost.supervisor_module('providers').ask_queue_module(), cost.supervisor_module('askdue')
    return bool(cwd) and not any(due.still_to_ask(i) for i in queue.read_items(queue.queue_path(queue.project_root(cwd))))


def _finished(ids, info, now):
    """A watcher has just listed it as finished (`closable`), and it has done nothing since."""
    for path in glob.glob(os.path.join(cost.supervisor_module('util').home(), 'closable', '*.json')):
        with open(path, encoding='utf-8') as fh:
            cache = json.load(fh)
        seen = cache.get('time') or 0
        if now - seen < 86400 and max(info.get('limit_cut') or 0, info.get('last_turn') or 0) < seen \
                and ids & {one.get('id') for one in cache.get('closable') or []}:
            return True
    return False


def at(until):
    """«a las HH:MM» (with the day when it is another one), or «cuando se renueve»."""
    if not until:
        return 'cuando se renueve'
    form = '%H:%M' if time.localtime(until)[:3] == time.localtime()[:3] else '%H:%M del %d-%m'
    return 'a las ' + time.strftime(form, time.localtime(until))
