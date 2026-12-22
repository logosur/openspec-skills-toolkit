"""Session recycling, what the developer has not seen: a supervisor does not clear its own conversation over it.

A clear empties the conversation the developer reads. Two blockers, for the supervisor only and evaluated after B1-B13:

- **B14**: the project has deliverables nobody has shown him (`unshown`). It lifts when they are shown or waived.
- **B15**: this conversation holds text addressed to him (what a turn he opened answered, or the closing message of any
  other turn) with no sign that he saw it. It lifts when he sees it, or `recycle.unread_hold_min` minutes after the oldest
  of those texts, so it never holds for ever. It also holds while the texts a previous clear carried over were not shown.

Signs that he saw a text: he typed or answered a dialog here after it, or the app record's `lastFocusedAt` is later. The
app stamps that field when the session's view comes on screen (opened, or its window focused again) and not while it
stays there: a later stamp says the text was on screen, not that he read it, and no stamp does not say he did not. The
app's own unread mark lives in the browser storage of its window, which cannot be read reliably from outside.

So nothing is trusted to the sign alone: `--apply` writes every text since his last input to a file (`keep`), and the
pick-up order makes the new conversation show him first the ones with no sign, which the Stop hook checks.

A state that cannot be read (a scan over its budget, an error) holds: a recycle not done costs nothing. With
`recycle.enabled` off nothing here acts.
"""
import glob
import json
import os
import re
import sys
import time

from . import ask_gate, census, human_turns, language, lock as lock_mod, projects, settings, transcripts, unshown, util

TAIL_BYTES = 8 * 1024 * 1024
UNSHOWN = 'B14'
UNREAD = 'B15'
SHOW_MAX = 5           # texts the new conversation must show itself; the file has them all
PROBE_CHARS = 60       # the start of a text by which the Stop hook recognises that it was shown
CLEAR_TOOL = 'mcp__ccd_session_mgmt__clear_session'
_WANTED = (b'"assistant"', b'"user"', b'queued_command')


def hold_s():
    return settings.RECYCLE['unread_hold_min'] * 60


def _plain(text):
    return re.sub(r'\W+', ' ', util.fold_text(text or '')).strip()


# ----------------------------------------------------------------------------------------------- the texts and the signs

def _tail(path):
    """(records with `_ts`, True when the file starts before what was read) of the main chain in the transcript tail."""
    size = os.path.getsize(path)
    with open(path, 'rb') as fh:
        fh.seek(max(0, size - TAIL_BYTES))
        lines = fh.read().split(b'\n')
    if size > TAIL_BYTES:
        lines = lines[1:]
    records = []
    for line in lines:
        if not any(word in line for word in _WANTED):
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        ts = util.parse_ts(rec.get('timestamp')) if isinstance(rec, dict) else None
        if ts is None or rec.get('isSidechain') or rec.get('isCompactSummary'):
            continue
        rec['_ts'] = ts
        records.append(rec)
    return records, size > TAIL_BYTES


def _texts_of(rec):
    content = (rec.get('message') or {}).get('content')
    if isinstance(content, str):
        return [('text', content)]
    return [(item.get('type'), item.get('text') if isinstance(item.get('text'), str) else '')
            for item in transcripts.content_items(rec)]


def conversation(path):
    """(entries, epoch of his last input or None, truncated) of a transcript.

    An entry is {ts, text, reply}: everything written in a turn he opened (`reply`), because the answer often comes before
    the last tool call, and the closing text of any other turn. A dialog he answered opens a turn of his too."""
    records, truncated = _tail(path)
    entries, dialogs, last_input = [], set(), None
    turn = {'his': False, 'texts': [], 'ts': None, 'closing': False}

    def close(his):
        nonlocal turn
        text = '\n\n'.join(turn['texts']).strip()
        if _plain(text) and (turn['his'] or turn['closing']):
            entries.append({'ts': turn['ts'], 'text': text, 'reply': turn['his']})
        turn = {'his': his, 'texts': [], 'ts': None, 'closing': False}

    for rec in records:
        if rec.get('type') == 'assistant':
            if rec.get('isApiErrorMessage') or (rec.get('message') or {}).get('model') == '<synthetic>':
                continue
            more = (rec.get('message') or {}).get('stop_reason') == 'tool_use'   # a tool call follows, written or not
            for kind, text in _texts_of(rec):
                if kind == 'text' and text.strip():
                    turn['texts'].append(text.strip())
                    turn.update(ts=rec['_ts'], closing=not more)
                elif kind == 'tool_use':
                    turn['closing'] = False
                    if not turn['his']:
                        turn['texts'] = []
            dialogs.update(item.get('id') for item in transcripts.content_items(rec)
                           if item.get('type') == 'tool_use' and item.get('name') == ask_gate.ASK_TOOL)
            continue
        results = [item for item in transcripts.content_items(rec) if item.get('type') == 'tool_result']
        if human_turns.human_input(rec) or any(item.get('tool_use_id') in dialogs and not item.get('is_error')
                                               for item in results):
            last_input = rec['_ts']
            close(True)
        elif results or rec.get('type') != 'user':
            continue
        elif not rec.get('isMeta'):
            close(False)
        elif turn['closing']:
            close(turn['his'])   # hook feedback after a closing text: the same turn goes on
    close(False)
    return entries, last_input, truncated


def focused_at(sid):
    """Epoch of the newest `lastFocusedAt` among the app records of the session (one copy per account), else None."""
    base = os.path.dirname(census.app_glob())
    stamps = [util.num(rec.get('lastFocusedAt')) for rec in
              census.read_json_files(os.path.join(base, glob.escape(str(sid)) + '.json'))]
    stamps = [s / 1000 for s in stamps if s is not None and s / 1000 <= time.time() + 60]
    return max(stamps) if stamps else None


def since_input(sid, path):
    """([entry with `seen`], truncated): the texts written after his last input here, `seen` when the session's view came
    on screen after them."""
    entries, last_input, truncated = conversation(path)
    focus = focused_at(sid) or 0
    kept = [dict(e, seen=focus >= e['ts']) for e in entries if last_input is None or e['ts'] > last_input]
    return kept, truncated and last_input is None


# --------------------------------------------------------------------------------------------------------- the blockers

def _clock(ts):
    return time.strftime('%d-%m %H:%M', time.localtime(ts))


def owed(marker):
    """True when a previous clear carried over texts that the new conversation has not shown him yet."""
    return bool(marker.get('unread_probes')) and util.num(marker.get('unread_shown_at')) is None \
        and (util.num(marker.get('cleared_at')) is not None or util.num(marker.get('picked_up_at')) is not None)


def show_order(marker):
    return (f'tu mensaje final empieza por los textos marcados «enseñar primero» de {marker.get("unread_path")}, tal cual, '
            f'o, si son largos, el comienzo literal de cada uno y esa ruta')


def _unshown_hold(lock, fresh, budget_s):
    if not unshown.wanted():
        return None
    result = unshown.cached(projects.project_of_lock(lock), ttl_s=0 if fresh else unshown.gate_ttl(),
                            budget_s=budget_s)
    if result['partial']:
        return UNSHOWN, ('no ha dado tiempo a comprobar si quedan entregas por enseñar; ejecuta '
                         '`~/.claude/scripts/supervisor-lock unshown` (sigue donde lo dejó) y vuelve a intentarlo.')
    entries = result['entries']
    if not entries:
        return None
    more = f'; y {len(entries) - 3} carpetas más' if len(entries) > 3 else ''
    listed = '; '.join(unshown.short(e) for e in entries[:3]) + more
    return UNSHOWN, f'hay entregas que nadie le ha enseñado al desarrollador: {listed}. {unshown.showing_howto()}'


def _unread_hold(sid, path, marker, now):
    if owed(marker):
        return UNREAD, f'el vaciado anterior dejó textos que aún no le has enseñado al desarrollador: {show_order(marker)}.'
    waiting = [e for e in since_input(sid, path)[0] if not e['seen']]
    if not waiting or now - waiting[0]['ts'] >= hold_s():
        return None
    return UNREAD, (f'{len(waiting)} mensaje(s) tuyo(s) para el desarrollador, el primero del {_clock(waiting[0]["ts"])}, '
                    f'sin señal de que los haya visto. No hagas nada para resolverlo ni se lo preguntes: se levanta solo '
                    f'cuando abra esta sesión o escriba en ella y, si no, el {_clock(waiting[0]["ts"] + hold_s())}; '
                    f'entonces el vaciado los guarda y tu conversación nueva se los enseña.')


def hold(lock, sid, path, marker, now, fresh=False, budget_s=2.0):
    """(blocker id, why and how to resolve it) when the supervisor `sid` may not clear itself now, else None. `fresh` looks
    again at the deliverables, for at most `budget_s`, instead of taking a look of the last two minutes."""
    code = UNSHOWN
    try:
        found = _unshown_hold(lock, fresh, budget_s)
        if found:
            return found
        code = UNREAD
        return _unread_hold(sid, path, marker, now) if path else None
    except Exception:
        util.hook_log('hook-errors.log', f'recycle_unseen.hold {code} failed: ' + repr(sys.exc_info()[1])[:300])
        return code, ('no se ha podido comprobar qué le queda por ver al desarrollador (detalle en '
                      '~/.claude/supervisor/hook-errors.log); sigue con tu trabajo y con tu conversación.')


# ------------------------------------------------------------------------------------------- carrying the texts over

def keep(lock, sid, path):
    """Write the texts since his last input to a file and return the marker fields that name it ({} when there are none)."""
    entries, truncated = since_input(sid, path)
    if not entries:
        return {}
    waiting = [e for e in entries if not e['seen']]
    first = sorted(sorted(waiting, key=lambda e: (e['reply'], e['ts']))[-SHOW_MAX:], key=lambda e: e['ts'])
    lines = [f'# Lo que la supervisora de {lock.get("project")} le dijo al desarrollador antes de vaciar su conversación',
             '',
             f'Todo lo escrito desde su último mensaje en la sesión. La conversación entera sigue en {path}.']
    if truncated:
        lines.append('Puede haber textos anteriores: solo se ha leído el final de esa conversación.')
    for e in entries:
        kind = 'respuesta a un mensaje suyo' if e['reply'] else 'mensaje de fin de turno'
        state = ('enseñar primero' if e in first else 'estuvo en su pantalla' if e['seen']
                 else 'sin señal de que lo viera')
        lines += ['', f'## {_clock(e["ts"])} · {kind} · {state}', '', e['text']]
    from . import recycle  # lazily: recycle imports this module
    name = re.sub(r'[^A-Za-z0-9_.-]', '_', str(sid))
    target = os.path.join(recycle.marker_dir(), f'{name}-{int(entries[-1]["ts"])}-unread.md')
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = f'{target}.{os.getpid()}.tmp'
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    os.replace(tmp, target)
    return {'unread_path': target, 'unread_probes': [_plain(e['text'])[:PROBE_CHARS] for e in first]}


def pickup_note(marker):
    """What the pick-up order says about the carried texts, '' when there are none."""
    if not marker.get('unread_path'):
        return ''
    if not owed(dict(marker, cleared_at=marker.get('applied_at'))):
        return (f' Lo último que le dijiste al desarrollador antes del vaciado está en {marker["unread_path"]}, por si '
                f'pregunta por ello.')
    return (f' Antes que cualquier otra cosa que le cuentes: el vaciado se llevó mensajes tuyos que no consta que el '
            f'desarrollador haya visto. Dile en una línea que tu conversación se vació y que esto es lo que quedó sin ver; '
            f'{show_order(marker)}. El hook de fin de turno lo comprueba.')


def note_shown(sid, payload, session):
    """Record that the final message of a Stop shows every text the last clear carried over. Never raises."""
    try:
        from . import recycle, recycle_apply  # lazily: both import this module
        if not recycle.enabled():
            return
        marker = recycle.read_marker(sid)
        if not owed(marker):
            return
        text = _plain(language.final_text(payload, session))
        if all(probe in text for probe in marker['unread_probes']):
            marker['unread_shown_at'] = time.time()
            recycle_apply.write_marker(sid, marker)
    except Exception:
        util.hook_log('hook-errors.log', 'recycle_unseen.note_shown failed: ' + repr(sys.exc_info()[1])[:300])


def stop_block(owner, local):
    """Stop-hook reason while the carried texts were not shown, at most `stop_blocks_max` times per recycle, else ''."""
    from . import recycle, recycle_apply  # lazily: both import this module
    if not recycle.enabled():
        return ''
    marker = recycle.read_marker(local)
    blocks = int(util.num(marker.get('unread_stops')) or 0)
    if not owed(marker) or blocks >= settings.RECYCLE['stop_blocks_max']:
        return ''
    marker['unread_stops'] = blocks + 1
    recycle_apply.write_marker(local, marker)
    return (f'Tu conversación en la supervisión de {owner.get("project")} se vació con mensajes que no consta que el '
            f'desarrollador haya visto, y tu mensaje final no se los enseña. Antes de terminar el turno: '
            f'{show_order(marker)}. Hasta entonces no podrás volver a reciclarte.')


# ------------------------------------------------------------------------------------------------- the PreToolUse gate

def _deny(reason):
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                              'permissionDecisionReason': reason}})


def gate_decide(payload):
    """Deny json for `clear_session` on a supervisor (itself, by `self` or by its id) while something holds it, whether or
    not it went through `recycle`; else ''. A clear the developer makes in the app calls no tool and never gets here."""
    from . import recycle, recycle_apply  # lazily: both import this module
    if not recycle.enabled() or payload.get('tool_name') != CLEAR_TOOL:
        return ''
    try:
        locks = lock_mod.read_locks()
        tool_input = payload.get('tool_input') if isinstance(payload.get('tool_input'), dict) else {}
        target = tool_input.get('session_id')
        own = target in (None, '', 'self')
        sid = census.local_owner_of(payload.get('session_id'), locks) if own else target
        lock = locks.get(sid) if isinstance(sid, str) else None
    except Exception:
        util.hook_log('hook-errors.log', 'recycle_unseen.gate failed: ' + repr(sys.exc_info()[1])[:300])
        return ''   # nobody knows that this is a supervisor
    if lock is None:
        return ''
    from . import baton  # lazily: baton imports recycle
    now, marker = time.time(), recycle.read_marker(sid)
    applied = recycle_apply.is_fresh(marker, now)
    path = payload.get('transcript_path') if own else None
    if not (isinstance(path, str) and os.path.isfile(path)):
        path = baton.recycle_transcript(sid)
    found = hold(lock, sid, path, marker, now)
    if found and found[0] == UNSHOWN:
        # shown since the last look? Both looks fit in the hook's 10 s: past them the app would let the call through
        found = hold(lock, sid, path, marker, now, fresh=True, budget_s=4.0)
    if found:
        undo = (f' Anota también `~/.claude/scripts/supervisor-lock recycle --done {sid} --result declined '
                f'--why "held={found[0]}"` y rearma tu vigilante.' if applied else '')
        return _deny(f'No puedes vaciar la conversación de la supervisora de {lock.get("project")} (held={found[0]}): '
                     f'{found[1]}{undo}')
    try:
        if path and since_input(sid, path)[0]:
            if not applied:
                return _deny('Tu conversación tiene mensajes para el desarrollador que se perderían de vista: no la vacíes a '
                             f'mano. `~/.claude/scripts/supervisor-lock recycle --apply --session {sid} --target self` los '
                             'guarda para enseñárselos después; si se niega, dice por qué y sigues con tu trabajo.')
            marker.update(keep(lock, sid, path))   # what was written since the apply travels too
            recycle_apply.write_marker(sid, marker)
    except Exception:
        util.hook_log('hook-errors.log', 'recycle_unseen.gate failed: ' + repr(sys.exc_info()[1])[:300])
        return _deny('No se han podido guardar los mensajes que el desarrollador no ha visto: no vacíes tu conversación.')
    return ''
