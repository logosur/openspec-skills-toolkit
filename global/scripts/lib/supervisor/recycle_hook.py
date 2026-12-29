"""Session recycling inside the hooks: the exempt Stop of the applying turn, the skill proof after a clear, the pick-up text.

All of it is inert with `recycle.enabled` off. The SessionStart text is an optimisation: no trace of that hook was seen
after a clear, so the same text also travels in the scheduled task's message (`revival`, reason `recycled`).
"""
import glob
import json
import os
import sys
import time

from . import (ask_gate, census, human_turns, recycle, recycle_apply, recycle_unseen, session_roles, settings, titles,
               util)

FRESH_S = recycle_apply.FRESH_S


def _fresh_marker(sid, now):
    marker = recycle.read_marker(sid)
    applied = util.num(marker.get('applied_at'))
    if applied is None or now - applied >= FRESH_S:
        return None
    return marker


def exempt_stop(lock, sid, payload, now=None):
    """True exactly once: the first Stop after the session queued its own clear (`--done … --result queued` after
    `applied_at`), inside `pickup_deadline_min` of the apply, when no user record follows the apply and the recycle was
    not declined, errored or expired. Only that Stop is needed for the queued clear to happen (review defects 3 and 11):
    an apply whose clear was never queued, or a helper whose message has not arrived yet, gets the normal gates, the
    watcher included. Logs one `recycle-exempt` line. Never raises."""
    try:
        if not recycle.enabled():
            return False
        now = time.time() if now is None else now
        marker = _fresh_marker(sid, now)
        if marker is None or marker.get('exempt_at') or marker.get('declined_at') is not None or marker.get('error') \
                or util.num(marker.get('picked_up_at')) is not None or util.num(marker.get('cleared_at')) is not None \
                or util.num(marker.get('not_cleared_at')) is not None or util.num(marker.get('expired_at')) is not None:
            return False
        applied = util.num(marker['applied_at'])
        path = ask_gate.session_transcript(payload, payload.get('session_id'))
        seen = None
        if path:
            try:
                seen = human_turns.last_human_input(path, applied)
            except TimeoutError:
                seen = None
        if seen is not None and seen >= applied:
            marker['not_cleared_at'] = now
            recycle_apply.write_marker(sid, marker)
            recycle_apply.unserve(sid, marker)
            return False
        queued = util.num(marker.get('queued_at'))
        if queued is None or queued < applied or now - applied > recycle_apply.deadline_s():
            return False   # the clear was never queued (or too long ago): every gate applies, the watcher included
        marker['exempt_at'] = now
        recycle_apply.write_marker(sid, marker)
        util.hook_log('hook.log', f'{lock.get("key")} {sid} recycle-exempt')
        return True
    except Exception:
        util.hook_log('hook-errors.log', 'recycle.exempt_stop failed: ' + repr(sys.exc_info()[1])[:300])
        return False


def skill_missing_after_clear(lock, sid, now=None):
    """True when a clear of the session was observed after the moment its owner last read the skill: the fresh context has
    to prove the skill again. `skill_seen_at` is when it was read (`skill_seen` holds the skill file's mtime)."""
    try:
        if not recycle.enabled():
            return False
        now = time.time() if now is None else now
        marker = recycle.read_marker(sid)
        cleared = util.num(marker.get('cleared_at'))
        if cleared is None or now - cleared >= FRESH_S:
            return False
        read = util.num(lock.get('skill_seen_at'))
        if read is None:
            read = util.num(lock.get('skill_seen'))
        return read is None or read < cleared
    except Exception:
        return False


def pickup_text(lock, sid):
    """The whole pick-up order of a recycled supervisor (design D9): the same text in the hook and in the revive message."""
    from . import baton  # lazily: baton imports recycle
    marker = recycle.read_marker(sid)
    path = marker.get('baton_path') or baton.baton_path(lock, 'supervisor')
    rc_step = (f'0) Remote Control: set_remote_control sobre "self" con enabled true y '
               f'`~/.claude/scripts/supervisor-lock rc --report {sid} --state on` (el vaciado lo dejó apagado). '
               if settings.RC_ALWAYS else '')
    return (f'Tu conversación se ha reciclado a propósito (no es un fallo, ni la compactación): empiezas con contexto '
            f'nuevo y el testigo de lo que tenías en la cabeza está en {path}. Eres la supervisora de '
            f'{lock.get("project")} (cerrojo {lock.get("key")}). En este orden: {rc_step}'
            f'1) invoca la skill supervisa-sesiones; 2) `~/.claude/scripts/supervisor-lock beat --session {sid} '
            f'--skill-seen`; 3) lee el testigo; 4) lee del registro solo las secciones de estado; 5) ejecuta cada línea de '
            f'«Verify on disk before trusting» y anota una línea de resultado por comprobación; 6) rearma '
            f'`supervisor-lock wait --owner {sid}` en segundo plano; 7) `~/.claude/scripts/supervisor-lock recycle '
            f'--picked-up --session {sid}`; 8) haz un tick y di en una línea en tu primer parte que la sesión se recicló y '
            f'desde qué. Si el testigo falta o no pasa `supervisor-lock baton --lint --session {sid}`, sigue el reingreso '
            f'de siempre (skill, registro, tick) y, si necesitas un dato del contexto viejo, búscalo con un grep '
            f'acotado en {marker.get("transcript_before") or "su transcripción anterior"}, sin leerla entera.'
            + recycle_unseen.pickup_note(marker))


def _observe_started(sid, record, payload, now):
    """`recycle_apply.observe` at a SessionStart. The app never reports `clear` for its own clear: the next process says
    `startup` and runs under a new CLI session id, which the app writes in its record only after this hook. So the record
    is read as it will be, with the id this hook runs under: another id than the marker kept is the clear, the same one
    (an ordinary restart) is not."""
    return recycle_apply.observe(sid, dict(record or {}, cliSessionId=payload.get('session_id')), now)


def _local_id_of(cli):
    """The app `local_…` id the CLI session `cli` runs under, else None. The CLI's own session file names it from the
    start of the process; the app record gets a new CLI id only later (task 0.3, H1 lagging)."""
    if not isinstance(cli, str) or not cli:
        return None
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if rec.get('sessionId') == cli and isinstance(rec.get('hostSessionId'), str) and rec['hostSessionId']:
            return rec['hostSessionId']
    return (session_roles.app_record_of_cli(cli) or {}).get('sessionId')


def session_start_context(lock, sid, payload, now=None):
    """The pick-up text for the SessionStart of a lock owner with a fresh marker: on `source: "clear"`, and on any other
    source (`startup` is what follows the app's clear, task 0.3) while the clear is observed and the pick-up was not
    confirmed (review defect 8). Else ''."""
    try:
        if not recycle.enabled():
            return ''
        now = time.time() if now is None else now
        marker = _fresh_marker(sid, now)
        if marker is None or util.num(marker.get('picked_up_at')) is not None or marker.get('declined_at') is not None \
                or marker.get('error'):
            return ''
        deadline = settings.RECYCLE['pickup_deadline_min'] * 60
        if payload.get('source') != 'clear':
            marker = _observe_started(sid, titles.app_records([sid]).get(sid), payload, now)
            cleared = util.num(marker.get('cleared_at'))
            if cleared is None or now - cleared >= deadline:
                return ''
        elif now - util.num(marker['applied_at']) >= deadline:
            return ''
        return pickup_text(lock, sid)
    except Exception:
        util.hook_log('hook-errors.log', 'recycle.session_start_context failed: ' + repr(sys.exc_info()[1])[:300])
        return ''


def baton_after_clear(lock, sid, now=None):
    """The sentence that names the baton of a recycle whose clear was observed in the last day and whose pick-up was not
    confirmed (review defect 8): it closes the Stop blocks that ask the owner to load the skill again. Else ''."""
    try:
        if not recycle.enabled():
            return ''
        now = time.time() if now is None else now
        marker = recycle.read_marker(sid)
        cleared = util.num(marker.get('cleared_at'))
        if cleared is None or now - cleared >= FRESH_S or util.num(marker.get('picked_up_at')) is not None \
                or marker.get('declined_at') is not None or marker.get('error'):
            return ''
        from . import baton  # lazily: baton imports recycle
        path = marker.get('baton_path') or baton.baton_path(lock, 'supervisor')
        return (f' Tu conversación se vació para reciclarse: lo que tenías en la cabeza está en el testigo {path}. En '
                f'cuanto cargues la skill, léelo antes de seguir con nada y confirma con '
                f'`~/.claude/scripts/supervisor-lock recycle --picked-up --session {sid}`. Si falta o no pasa '
                f'`supervisor-lock baton --lint --session {sid}`, sigue el reingreso de siempre.'
                + recycle_unseen.pickup_note(marker))
    except Exception:
        util.hook_log('hook-errors.log', 'recycle.baton_after_clear failed: ' + repr(sys.exc_info()[1])[:300])
        return ''


def helper_session_start(payload, locks, now=None):
    """The role text for the SessionStart of a recycled helper (questions, closing session or child), else ''.

    On `clear` with a fresh marker. On any other source (`startup` is what follows the app's clear, task 0.3) only when
    the helper's clear is observed and its role text is still owed (review defect 4). Delivered once: the marker is then
    picked up."""
    try:
        if not recycle.enabled():
            return ''
        sid = _local_id_of(payload.get('session_id'))
        record = titles.app_records([sid]).get(sid) if sid else None
        if record is None:
            return ''
        now = time.time() if now is None else now
        marker = _fresh_marker(sid, now)
        if marker is None or util.num(marker.get('picked_up_at')) is not None or marker.get('declined_at') is not None \
                or marker.get('error'):
            return ''
        lock = next((lk for lk in locks.values() if lk.get('key') == marker.get('lock')), None)
        role = marker.get('role')
        if lock is None or role not in recycle_apply.HELPER_ROLES:
            return ''
        if payload.get('source') != 'clear':
            marker = _observe_started(sid, record, payload, now)
            if not recycle_apply.role_text_due(role, marker, now):
                return ''
        marker['picked_up_at'] = now
        recycle_apply.write_marker(sid, marker)
        return recycle_apply.helper_text(lock, sid, role)
    except Exception:
        util.hook_log('hook-errors.log', 'recycle.helper_session_start failed: ' + repr(sys.exc_info()[1])[:300])
        return ''


def helper_exempt(payload, locks, now=None):
    """True when a Stop belongs to a recycled helper's applying turn (its first Stop after `applied_at`)."""
    try:
        if not recycle.enabled():
            return False
        record = session_roles.app_record_of_cli(payload.get('session_id'))
        if record is None:
            return False
        sid = record.get('sessionId')
        marker = recycle.read_marker(sid)
        lock = next((lk for lk in locks.values() if lk.get('key') == marker.get('lock')), None)
        if lock is None or marker.get('role') not in ('questions', 'closer', 'child'):
            return False
        return exempt_stop(lock, sid, payload, now)
    except Exception:
        return False


def _watcher_alive(sid):
    from . import hook  # lazily: the hook module imports most of the package
    return hook.wait_armed_in_proc(sid)


def recycled_supervisors(now=None):
    """[(key, owner, marker)] of every lock whose supervisor was recycled (its clear observed in the last 24 h, no process
    of the session since: the wake has not reached it) and has not confirmed the pick-up, or whose recycle failed by
    itself (`expired_at`) while no watcher of it runs: the scheduled
    task wakes it with the pick-up text, or with the order to go on and re-arm its watcher (`revive`, reason
    `recycled`). Empty with the option off. Never raises."""
    out = []
    try:
        if not recycle.enabled():
            return out
        from . import lock as lock_mod  # lazily: keep the import graph of the hooks small
        now = time.time() if now is None else now
        store = lock_mod.Store()
        for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
            key = os.path.basename(path)[:-5]
            owner = store.read(key)
            sid = (owner or {}).get('session_id')
            if not sid or not os.path.exists(recycle.marker_path(sid)):
                continue
            record = recycle.titles.app_records([sid]).get(sid)
            if record is None or record.get('isArchived'):
                continue
            marker = recycle_apply.observe(sid, record, now)
            if marker.get('role') != 'supervisor':
                continue
            woken = isinstance(record.get('cliSessionId'), str) and bool(record['cliSessionId'])
            if recycle_apply.is_fresh(marker, now) and util.num(marker.get('cleared_at')) is not None and not woken:
                # only a session nobody woke (no process of it): once the wake reached it, the pick-up text is not sent
                # again every 15 minutes while `--picked-up` is pending (review defect 7, «Already woken»)
                out.append((key, owner, marker))
            elif recycle_apply.expired_unseen(marker, now) and not _watcher_alive(sid):
                out.append((key, owner, marker))   # its recycle failed by itself and nothing wakes it (review defect 3)
    except Exception:
        util.hook_log('hook-errors.log', 'recycle.recycled_supervisors failed: ' + repr(sys.exc_info()[1])[:300])
    return out


def expired_text(lock, sid):
    """What a supervisor whose recycle failed by itself is told by the scheduled task: nothing was cleared, go on."""
    return (f'Tu reciclaje de contexto en la supervisión de {lock.get("project")} (cerrojo {lock.get("key")}) no llegó a '
            f'hacerse: no consta el vaciado en {settings.RECYCLE["pickup_deadline_min"]:g} min y se ha dado por fallido. '
            f'Sigues con tu conversación de siempre. Ahora: rearma `~/.claude/scripts/supervisor-lock wait --owner {sid}` '
            f'en segundo plano y haz un tick. El reciclaje se volverá a proponer cuando toque.')


def additional_context(text):
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': text}})
