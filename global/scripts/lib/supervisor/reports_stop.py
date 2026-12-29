"""The supervisor's Stop links for the reports session: open it in a developer turn, send unreadable registry text
back, and hand over a report nobody else could deliver. Each link returns a reason (or ''), once by its own rule, and
`stop_reasons` joins them so the turn still gets one block."""
import glob
import json
import os
import re
import time
import traceback

from . import ask_gate, census, human_turns, language, lock as lock_mod, reports, report_render, settings, util
from helper_policy import REPORTS, enabled as helper_on   # scripts/lib: settings puts it on the path

TAIL_BYTES = 4 * 1024 * 1024
DUE_BLOCKS_MAX = 2
_RE_REFUSAL = re.compile(r'refus|declin|denied|reject|not (?:started|allowed|permitted|available)|cannot|can\'t|failed|'
                         r'error|rechaz|no se pudo|no puede|denegad|fall[oó]', re.I)


# ---------------------------------------------------------------- hook state and the turn's records

def state_path(key):
    return os.path.join(reports.reports_dir(key), 'hook.json')


def read_state(key):
    data = util.read_json(state_path(key), None)
    return data if isinstance(data, dict) else {}


def write_state(key, state):
    os.makedirs(reports.reports_dir(key), exist_ok=True)
    util.write_json_atomic(state_path(key), state)


def turn_records(path, since):
    """The transcript records written after `since` (epoch), oldest first, each with `_ts`: the owner's turn that is
    ending (the previous Stop is `since`). Reads the tail only."""
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as fh:
            fh.seek(max(0, size - TAIL_BYTES))
            data = fh.read()
    except (OSError, TypeError):
        return []
    out = []
    for line in data.split(b'\n'):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        ts = util.parse_ts(rec.get('timestamp')) if isinstance(rec, dict) else None
        if ts is not None and ts > since:
            rec['_ts'] = ts
            out.append(rec)
    return out


def developer_turn(recs):
    """True when the turn holds a genuine developer input (as `human_turns` defines it)."""
    return any(human_turns.human_input(r) for r in recs)


def _text_of(content):
    if isinstance(content, str):
        return content
    return '\n'.join(str(i.get('text') or '') for i in content if isinstance(i, dict)) if isinstance(content, list) else ''


def start_session_results(recs, title):
    """[(is_refusal, text)] for each start_session call of the turn that names `title`, with the words of its result."""
    wanted = util.fold_text(title)
    calls = {}
    for rec in recs:
        content = (rec.get('message') or {}).get('content')
        for item in content if isinstance(content, list) else []:
            if isinstance(item, dict) and item.get('type') == 'tool_use' and item.get('name') == ask_gate.OFFER_TOOL \
                    and wanted in util.fold_text(json.dumps(item.get('input') or {}, ensure_ascii=False)):
                calls[item.get('id')] = None
    for rec in recs:
        content = (rec.get('message') or {}).get('content')
        for item in content if isinstance(content, list) else []:
            if isinstance(item, dict) and item.get('type') == 'tool_result' and item.get('tool_use_id') in calls:
                text = _text_of(item.get('content'))
                calls[item['tool_use_id']] = (bool(item.get('is_error')) or bool(_RE_REFUSAL.search(text)), text)
    return [v for v in calls.values() if v is not None]


def hour_of(slot):
    return slot[11:16] if len(slot) >= 16 else slot


# ---------------------------------------------------------------- the links

def open_block(owner, local, recs, now):
    """A developer turn of a supervision with no reports session: ask for it once, or record the app's refusal."""
    if not reports.lacks_reports(owner, now):
        return ''
    if not developer_turn(recs):
        return ''
    try:
        if reports.adopt_one(owner):   # a session with the reports title exists: registered, no second one opened
            return ''
    except Exception:
        util.hook_log('hook-errors.log', 'reports-adopt\n' + traceback.format_exc().rstrip())
    title = reports.reports_session_title(owner)
    done = start_session_results(recs, title)
    refused = [text for bad, text in done if bad]
    if refused:
        _record_refusal(owner, refused[-1])
        return ''
    if done:
        return ''   # the open went through in this turn: registering it is left to the beat hint and the adoption
    declined = util.age_seconds(owner.get('reports_declined_at')) if owner.get('reports_declined_at') else None
    if declined is not None and declined < settings.REPORTS['declined_wait_min'] * 60:
        return ''
    return (f'Antes de terminar el turno: esta supervisión no tiene sesión de informes y el desarrollador te acaba de '
            f'escribir, que es el único momento en que la app abre una sesión nueva. Ábrela ahora: llama a '
            f'start_session con el título exacto «{title}», el modelo y el esfuerzo de la fila Messenger de la regla de '
            f'modelo por rol, la carpeta del proyecto y sin worktree. Después registra la sesión con `supervisor-lock '
            f'beat --session {local} --reports <id>` y sácala de tu ventana con detach_session. Si la app se niega, no lo '
            f'reintentes ni lo rodees: el hook lo lee de la respuesta de la app y los informes saldrán igualmente en esta '
            f'sesión hasta que haya una.')


def _record_refusal(owner, text):
    try:
        with lock_mod.Store() as store:
            cur = store.read(owner.get('key'))
            if cur is not None and cur.get('session_id') == owner.get('session_id'):
                cur['reports_declined_at'] = util.now_iso()
                cur['reports_declined_text'] = util.clip(text, 300)
                store.write(owner.get('key'), cur)
    except Exception:
        util.hook_log('hook-errors.log', 'reports-declined\n' + traceback.format_exc().rstrip())


def full_block(owner, local, recs, now):
    """A developer turn of a supervision whose reports session is full and that session-recycling does not clear: ask
    for the rotation once. Outside a developer turn nothing is forced (`beat` still prints REPORTFULL)."""
    if not developer_turn(recs):
        return ''
    found = reports.full_session(owner)
    if not found:
        return ''
    old, tokens = found
    title = reports.reports_session_title(owner)
    if start_session_results(recs, title):
        return ''   # the new session was opened (or refused) in this turn: registering it is left to the beat hint
    return (f'Antes de terminar el turno: la sesión de informes ({old}) tiene ya {tokens} tokens de contexto y no hay '
            f'limpieza automática que la renueve. El desarrollador te acaba de escribir, el único momento en que la app '
            f'abre una sesión nueva: llama a start_session con el título exacto «{title}», el modelo y el esfuerzo de la '
            f'fila Messenger de la regla de modelo por rol, la carpeta del proyecto y sin worktree; registra la nueva con '
            f'`supervisor-lock beat --session {local} --reports <id>` (la antigua pasa a «{title}'
            f'{settings.REPORTS["previous_suffix"]}» y sigue sin contar como trabajo) y sácala de tu ventana con '
            f'detach_session. Justo después de registrarla, archiva la antigua ({old}) y cualquier otra de las anteriores '
            f'que siga sin archivar, con la herramienta de la app archive_session: es orden del desarrollador y no se '
            f'pregunta a nadie. Si la app contesta que la sesión «still has live work» (suele ser su cliente de Remote '
            f'Control), apágale antes el Remote Control con set_remote_control con enabled en false y repite la llamada '
            f'una vez. Si la app se niega al abrir la nueva, no lo reintentes: los informes siguen saliendo igualmente.')


ARCHIVE_TOOL = 'mcp__ccd_session_mgmt__archive_session'
ARCHIVE_ASK_S = 3600            # a previous reports session is named at most once an hour
ARCHIVE_DECLINED_S = 24 * 3600  # after the app refused to archive it, nobody insists this long


def archive_results(recs, ids):
    """{id: refused} for the newest archive_session call of the turn that names each session of `ids`, with whether its
    result reads as a refusal."""
    calls = {}
    for rec in recs:
        content = (rec.get('message') or {}).get('content')
        for item in content if isinstance(content, list) else []:
            if isinstance(item, dict) and item.get('type') == 'tool_use' and item.get('name') == ARCHIVE_TOOL:
                named = json.dumps(item.get('input') or {}, ensure_ascii=False)
                calls[item.get('id')] = [sid for sid in ids if sid in named]
    out = {}
    for rec in recs:
        content = (rec.get('message') or {}).get('content')
        for item in content if isinstance(content, list) else []:
            if isinstance(item, dict) and item.get('type') == 'tool_result' and item.get('tool_use_id') in calls:
                text = _text_of(item.get('content'))
                for sid in calls[item['tool_use_id']]:
                    out[sid] = bool(item.get('is_error')) or bool(_RE_REFUSAL.search(text))
    return out


def archive_block(owner, local, recs, state, now):
    """Earlier reports sessions (`reports_previous`) that are still not archived: ask the supervisor to archive them, in
    any turn, naming the ids. Once per session and hour (`archive_asked`); a session the app refused to archive is left
    alone for 24 h (`archive_declined`, read from the turn's own archive_session results). Standing rule: a new reports
    session replaces the old ones, which are archived, never asked about."""
    ids = reports.unarchived_previous(owner)
    asked = state.setdefault('archive_asked', {})
    declined = state.setdefault('archive_declined', {})
    for sid in [s for s in list(asked) + list(declined) if s not in ids]:   # archived since: forgotten
        asked.pop(sid, None)
        declined.pop(sid, None)
    if not ids:
        return ''
    for sid, refused in archive_results(recs, ids).items():
        if refused:
            declined[sid] = now
    due = []
    for sid in ids:
        gone, last = util.num(declined.get(sid)), util.num(asked.get(sid))
        if gone is not None and 0 <= now - gone < ARCHIVE_DECLINED_S:
            continue
        if last is not None and 0 <= now - last < ARCHIVE_ASK_S:
            continue
        due.append(sid)
    if not due:
        return ''
    for sid in due:
        asked[sid] = now
    return (f'Antes de terminar el turno: quedan sesiones de informes antiguas sin archivar ({", ".join(due)}). El '
            f'desarrollador lo dejó como regla: cuando se abre una sesión de informes nueva, las antiguas se archivan, '
            f'y no se pregunta a nadie. Archiva cada una ahora con la herramienta de la app archive_session '
            f'(mcp__ccd_session_mgmt__archive_session). Si la app contesta que la sesión «still has live work» (suele ser '
            f'su cliente de Remote Control), apágale antes el Remote Control con set_remote_control '
            f'(mcp__ccd_session_mgmt__set_remote_control) con enabled en false y repite la llamada una vez. Una sesión de '
            f'informes antigua no necesita Remote Control. Si la app se niega otra vez, no insistas: no se te vuelve a '
            f'pedir esa sesión en 24 horas.')


LINT_WORDS = {
    'no-objectives': 'no hay tabla de objetivos: escribe «## Objetivos» con una fila por objetivo (qué se quiere, cuándo '
                     'está hecho y cómo va)',
    'internal-code': 'el informe le quita los códigos internos (ids, ramas, rutas, hashes, números de tarea) y lo que '
                     'queda no se entiende: dilo en palabras',
}
WHERE_WORDS = {'goal': 'la meta', 'objective': 'el objetivo {n}', 'criterion': 'el criterio del objetivo {n}',
               'state': 'el estado del objetivo {n}', 'registry': 'el registro'}


def where_words(where):
    """`objective 2` -> «el objetivo 2»: the cell named in words."""
    kind, _, n = str(where).partition(' ')
    return WHERE_WORDS.get(kind, where).replace('{n}', n)


def report_turn(now):
    """The report turn `now` falls in: the id of the newest slot that has passed ('' before any)."""
    due = reports.due_slot(now)
    return due['id'] if due else ''


def lint_block(owner, local, state, now):
    """Registry text that stays unreadable once the report is composed: at most one block per supervisor and report
    turn (not per registry version: a supervisor rewrites its registry every round), naming the cells.
    `report --lint` shows the same findings on demand."""
    if not reports.registry_text(owner):
        return ''
    found = reports.lint_registry(owner)
    if not found:
        return ''
    turn = report_turn(now)
    if state.get('lint_turn') == turn:
        return ''
    state['lint_turn'] = turn
    rows = '\n'.join(f'- {where_words(where)}{" «" + excerpt + "»" if excerpt else ""}: {LINT_WORDS.get(kind, kind)}'
                     for kind, where, excerpt in found[:12])
    return (f'Antes de terminar el turno: el informe a horas fijas se escribe con el texto de tu registro, y tiene esto '
            f'sin arreglar (`supervisor-lock report --lint --session {local}` lo vuelve a comprobar):\n{rows}\n'
            f'Reescríbelo en el registro con palabras llanas, para alguien que no ha seguido la sesión. No te lo vuelvo '
            f'a pedir hasta el próximo informe.')


def contains_report(final_text, key, slot):
    stored = reports.read_slot_text(key, slot)
    return bool(stored and report_render.normalise(stored) in report_render.normalise(final_text))


def note_final_text(owner, text, now=None):
    """The owner's final message holds an unpublished stored report as a block: that is delivery (`published_by:
    supervisor`). Called on every Stop of the owner, retries included. Never raises."""
    try:
        if not reports.generating(owner) or not text:
            return []
        now = time.time() if now is None else now
        done = []
        for sid, entry in sorted(reports.state_read(owner['key'])['slots'].items()):
            if entry.get('status') in ('generated', 'giveup') and contains_report(text, owner['key'], sid) \
                    and reports.mark_published(owner['key'], sid, 'supervisor', now):
                done.append(sid)
        return done
    except Exception:
        util.hook_log('hook-errors.log', 'reports-note-final\n' + traceback.format_exc().rstrip())
        return []


def due_block(owner, local, state, now):
    """Slots the reports session cannot deliver: ask the supervisor to put the stored report in its own final message,
    at most `DUE_BLOCKS_MAX` times per slot."""
    counts = state.setdefault('due_blocks', {})
    asked = []
    for sid, reason in reports.due_slots(owner, now):
        if counts.get(sid, 0) >= DUE_BLOCKS_MAX:
            continue
        counts[sid] = counts.get(sid, 0) + 1
        asked.append((sid, reason))
    if not asked:
        return ''
    rows = '\n'.join(f'- el de las {hour_of(sid)}: {reports.REASON_WORDS.get(reason, reason)}; `supervisor-lock report --show '
                     f'{sid} --session {local}`' for sid, reason in asked)
    return (f'Antes de terminar el turno: hay un informe de estado que el desarrollador no ha recibido:\n{rows}\n'
            f'Ejecuta ese comando y pon el texto que imprime, tal cual y entero, como mensaje final de este turno, sin '
            f'añadir ni quitar nada. Eso lo entrega como informe tuyo.')


def stop_reasons(owner, local, payload, session, now=None):
    """The reports links of one non-retry Stop, joined: '' when none has anything to say. Marks the stop for the
    next turn's developer-turn test. Never raises."""
    try:
        if not reports.covered(owner) or not reports.generating(owner):
            return ''
        now = time.time() if now is None else now
        key = owner['key']
        state = read_state(key)
        since = util.num(state.get('last_stop'))
        since = now - 3600 if since is None else since
        path = payload.get('transcript_path')
        recs = turn_records(path, since) if isinstance(path, str) else []
        parts = [open_block(owner, local, recs, now), full_block(owner, local, recs, now),
                 archive_block(owner, local, recs, state, now), lint_block(owner, local, state, now),
                 due_block(owner, local, state, now)]
        state['last_stop'] = now
        write_state(key, state)
        return '\n\n'.join(p for p in parts if p)
    except Exception:
        util.hook_log('hook-errors.log', 'reports-stop\n' + traceback.format_exc().rstrip())
        return ''


# ---------------------------------------------------------------- the reports session's own Stop

def reports_lock_of(session, locks):
    """(local id, lock) when the CLI session `session` is the registered reports session of one of `locks`, else
    (None, None). Only the current one: a previous reports session is not asked to deliver."""
    mine = {lock.get('reports'): lock for lock in locks.values()
            if isinstance(lock.get('reports'), str) and lock.get('reports')}
    if not mine:
        return None, None
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if rec.get('sessionId') == session and rec.get('hostSessionId') in mine:
            return rec['hostSessionId'], mine[rec['hostSessionId']]
    app_base = os.path.dirname(census.app_glob())
    for local, lock in mine.items():
        for rec in census.read_json_files(os.path.join(app_base, glob.escape(local) + '.json')):
            if rec.get('cliSessionId') == session:
                return local, lock
    return None, None


def record_text(rec):
    """The text a transcript record brings into the session: a user message or a queued one; '' for anything else
    (a tool result included)."""
    if rec.get('type') == 'attachment':
        att = rec.get('attachment')
        content = att.get('prompt') if isinstance(att, dict) and att.get('type') == 'queued_command' else None
    elif rec.get('type') == 'user':
        content = (rec.get('message') or {}).get('content')
        if isinstance(content, list) and any(isinstance(i, dict) and i.get('type') == 'tool_result' for i in content):
            return ''
    else:
        return ''
    return human_turns.block_text(content)[0]


def newest_incoming(recs):
    """('report', text) when the newest incoming message of the transcript carries the report marker, ('human', text)
    when it is the developer's, (None, '') when there is none. Other automatic notices are not messages."""
    for rec in reversed(recs):
        text = record_text(rec)
        if not text:
            continue
        if settings.REPORTS_MARKER in text:
            return 'report', text
        if human_turns.human_input(rec):
            return 'human', text
    return None, ''


def slot_of_message(key, text):
    """The slot whose stored report is the one inside the waking message, or None (an older or unknown message)."""
    body = reports.normalised(reports.wake_body(text))
    if not body:
        return None
    for sid, entry in sorted(reports.state_read(key)['slots'].items(), reverse=True):
        if entry.get('status') in ('generated', 'giveup') and reports.normalised(reports.read_slot_text(key, sid) or '') == body:
            return sid
    return None


def count_failure(key, slot, now):
    def change(state):
        entry = state['slots'].get(slot)
        if entry is not None:
            entry['failures'] = int(entry.get('failures') or 0) + 1
            entry['wrong_at'] = now
    reports.state_update(key, change)


def session_stop(owner, payload, session, now=None):
    """The Stop of the reports session: the answer to a waking message has to be the stored report, nothing else.
    Equal after normalising: published by the reports session. Different: one block asking for exactly the report,
    and on the retry a counted failure. A turn the developer opened is not judged. Returns the reason or ''. Never
    raises."""
    try:
        if not reports.generating(owner):
            return ''
        now = time.time() if now is None else now
        key = owner['key']
        path = payload.get('transcript_path')
        recs = turn_records(path, 0) if isinstance(path, str) else []
        kind, text = newest_incoming(recs)
        if kind != 'report':
            return ''
        slot = slot_of_message(key, text)
        if slot is None:
            return ''
        stored = reports.read_slot_text(key, slot)
        final = language.final_text(payload, session)
        if reports.normalised(final) == reports.normalised(stored):
            reports.mark_published(key, slot, 'reports', now)
            return ''
        if not helper_on(owner, REPORTS):
            return ''   # a leftover one, woken before they went off: the supervisor shows this report
        if payload.get('stop_hook_active'):
            count_failure(key, slot, now)
            util.hook_log('hook.log', f'{key} reports session answered {slot} with another text twice; not blocked again')
            return ''
        return (f'Tu mensaje final tiene que ser exactamente el informe de las {hour_of(slot)}: el texto que va entre '
                f'las dos líneas «---» del mensaje que te despertó, tal cual, sin resumirlo, sin añadir ni quitar nada '
                f'y sin usar herramientas. Escríbelo ahora como mensaje final.')
    except Exception:
        util.hook_log('hook-errors.log', 'reports-session-stop\n' + traceback.format_exc().rstrip())
        return ''
