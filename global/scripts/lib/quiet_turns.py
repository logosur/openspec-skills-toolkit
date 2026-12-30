"""Who opened a turn, how the session speaks in it, and how many texts broke that.

A session writes for the developer only in the turns he opened. In every other one (a task notification, a message from
another session, a scheduled task, a continuation of the app) it stays silent, except for three declared matters. Hook
`quiet-turns` gives the order at the start of each turn, `quiet-turns count` measures it, and the Stop hooks of the
supervision ask `automatic` and `with_ending`. A failure that affects him is never asked to be silent: every silence order
carries that duty, and whatever cannot be told apart is treated as his.

State, under ~/.claude/state/quiet-turns/:
  sessions/<id>.json  how far the transcript was read, the open turn, what is still to be told, the notices of 24 hours
  told/               breaches waiting for the supervisor of their session
  breaches.jsonl      one line per notice, of any role: the record other processes read (`at`, `session`, `cwd`, `role`,
                      `between`, `closing`, `long`, `notices_24h`)
  errors.log          one line per error of the hook (`at`, `error`)
"""
import contextlib
import fcntl
import glob
import json
import os
import re
import time
from datetime import datetime

from toolkit_config import load as load_config

TAIL = 8 << 20          # the most that one run reads of a transcript
DAY = 24 * 3600
KEEP = 1000             # lines kept in breaches.jsonl and errors.log
REPEATED = 2            # notices in a day from which the supervisor hears it

AUTO, HIS, REPORT, UNKNOWN = 'auto', 'his', 'report', 'unknown'

# ------------------------------------------------------------------------------------------------ who opened the turn

# How the text of a prompt that no person wrote begins, once the system reminders are taken away.
AUTOMATIC_PREFIXES = (
    '<task-notification', '<agent-message', '<cross-session-message', '<side-sessions-event', '<ci-monitor-event',
    '<scheduled-task', '<local-command', 'Another Claude session sent a message', '[Subagent hand-back]',
    '[SYSTEM NOTIFICATION', '[Cross-session delivery notice]', '[MESSAGE FROM NON-USER SOURCE',
    'Background (from the session', 'Task (from the session', 'This session is being continued from a previous conversation',
    'I hit my usage limit while you were working', 'The app was quit while you were working',
    '[cambio de cuenta]', '[activar Remote Control]')
# The origins with which the app marks a record that no person wrote, whatever its text says.
AUTOMATIC_ORIGINS = ('task_notification', 'task-notification', 'peer', 'scheduled', 'auto_continuation')
VOICE_NOTE, VOICE_START = 'came from a voice call', 'Spoken on a voice call'
MARKER_REACH = 500      # the report marker counts only where the message begins
_TAG = re.compile(r'</?system-reminder\b[^>]*>')
_CONTENT_MARK = re.compile(r'^(?:<artifact-content-authored-by-others\s*/>\s*)+')


def split_reminders(text):
    """(what is outside the <system-reminder> blocks, what is inside), nested blocks included."""
    outside, inside, depth, pos = [], [], 0, 0
    for tag in _TAG.finditer(text):
        (inside if depth else outside).append(text[pos:tag.start()])
        depth = max(0, depth - 1) if tag.group().startswith('</') else depth + 1
        pos = tag.end()
    (inside if depth else outside).append(text[pos:])
    return _CONTENT_MARK.sub('', ''.join(outside).strip()), ''.join(inside)


def text_of(content):
    """The text of a prompt or of a message: a string or a list of blocks."""
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else []
    return '\n'.join(b['text'] for b in blocks if isinstance(b, dict) and isinstance(b.get('text'), str))


def report_marker():
    reports = load_config('supervision').get('reports')
    marker = reports.get('marker') if isinstance(reports, dict) else None
    return marker if isinstance(marker, str) else '[informe de supervisión]'


def opener_of(content):
    """AUTO, HIS or REPORT (the message that asks for the ordered status report), by the text alone: it is all a hook gets."""
    text, _ = split_reminders(text_of(content))
    marker = report_marker()
    if marker and marker in text[:MARKER_REACH] and (text.startswith(marker) or text.startswith(AUTOMATIC_PREFIXES)):
        return REPORT
    return AUTO if text.startswith(AUTOMATIC_PREFIXES) else HIS


def spoken(content):
    text, reminders = split_reminders(text_of(content))
    return VOICE_NOTE in reminders or text.startswith(VOICE_START)


def record_opener(record):
    """The same for a transcript record, where the app says who it was."""
    origin = record.get('origin')
    origin = record.get('turnOrigin') or (origin.get('kind') if isinstance(origin, dict) else None)
    if origin == 'human':
        return HIS
    by_text = opener_of((record.get('message') or {}).get('content'))
    if by_text != HIS or not origin:
        return by_text
    return AUTO if origin in AUTOMATIC_ORIGINS else UNKNOWN


# --------------------------------------------------------------------------------------------- the turns of a transcript

DECLARED = {'terminado': 'done', 'fallo': 'failure', 'decisión': 'decision', 'decision': 'decision'}
_LABEL = re.compile(r'^\W*(terminado|fallo|decisi[oó]n)\W*:\W*', re.I)
FAILED_TASK = '<status>failed</status>'
FEEDBACK = 'Stop hook feedback'
ANSWER_HIM = 'el desarrollador te ha escrito'
# What a Stop reason says when it asks for words to him: the ordered report and the deliverables he has not seen.
ASKED = ('toca parte de estado', 'informe de estado', 'no consta que el desarrollador haya visto')
SILENT_MARK, HIS_MARK = '[turno automático]', '[turno suyo]'
BREACHES = ('between', 'closing', 'long')


def declared(text):
    """(kind of the declared exception or None, the text without its word)."""
    label = _LABEL.match(text)
    return (DECLARED[label.group(1).lower()], text[label.end():]) if label else (None, text)


def sentences(text):
    return sum(1 for part in re.split(r'(?<=[.!?…])\s+|\n+', text) if re.search(r'\w', part))


def epoch(stamp):
    try:
        return datetime.fromisoformat(str(stamp).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return 0.0


class Walk:
    """The turns of a transcript, fed record by record in the order they were written. `state` is plain data, so a hook can
    leave it and go on in its next run; `tally(name, at)` hears each thing worth counting."""

    FRESH = {'kind': None, 'running': False, 'asked': False, 'failed': False, 'ordered': False, 'ended': True,
             'dialogs': [], 'closed_at': 0.0}

    def __init__(self, tally, state=None):
        self.tally = tally
        self.state = dict(self.FRESH, dialogs=[]) if state is None else state

    def feed(self, record):
        message = record.get('message')
        kind = record.get('type')
        if record.get('isSidechain'):
            return
        at = epoch(record.get('timestamp'))
        if kind == 'assistant' and isinstance(message, dict):
            self._assistant(record, message, at)
        elif kind == 'user' and isinstance(message, dict):
            self._user(record, message.get('content'), at)
        elif kind == 'attachment' and isinstance(record.get('attachment'), dict):
            self._attachment(record['attachment'])
        elif kind == 'system' and record.get('subtype') in ('stop_hook_summary', 'turn_duration'):
            self._end(at)

    def _user(self, record, content, at):
        now = self.state
        if record.get('isCompactSummary'):
            return                                      # the turn goes on
        results = [b for b in content if isinstance(b, dict) and b.get('type') == 'tool_result'] \
            if isinstance(content, list) else []
        if results:
            if any(b.get('tool_use_id') in now['dialogs'] and not b.get('is_error') for b in results):
                now['kind'] = HIS                       # he answered a dialog
            return
        text = text_of(content)
        if record.get('isMeta'):
            if text.startswith(FEEDBACK):
                now['running'] = True
                now['asked'] = any(part in text for part in ASKED)
                if ANSWER_HIM in text:
                    now['kind'] = HIS
            return
        if text.startswith('[Request interrupted'):
            return self._end(at)
        if text.startswith('<local-command'):
            return                                      # the output of a command of the app opens nothing
        now.update(kind=record_opener(record), running=True, ended=False, asked=False)
        now['failed'] = now['kind'] == AUTO and FAILED_TASK in text
        if now['kind'] == AUTO:
            self.tally('automatic_turns', at)

    def _attachment(self, attachment):
        now, origin = self.state, attachment.get('origin')
        if attachment.get('type') == 'hook_additional_context':
            if SILENT_MARK in str(attachment.get('content')):
                now['ordered'] = True
        elif attachment.get('type') == 'queued_command':
            if attachment.get('humanTurn') is True or isinstance(origin, dict) and origin.get('kind') == 'human':
                now['kind'] = HIS
            elif now['kind'] == AUTO and FAILED_TASK in text_of(attachment.get('prompt')):
                now['failed'] = True

    def _assistant(self, record, message, at):
        now = self.state
        if record.get('isApiErrorMessage') or message.get('model') == '<synthetic>':
            if now['kind'] != HIS:
                self._end(at)                           # an error cut the turn; if it was his, he is still owed the answer
            return
        between = message.get('stop_reason') == 'tool_use'
        for block in message.get('content') or []:
            if not isinstance(block, dict):
                continue
            if block.get('type') == 'tool_use':
                now['running'] = True
                if block.get('name') == 'AskUserQuestion':
                    now['dialogs'] = (now['dialogs'] + [block.get('id')])[-5:]
            elif block.get('type') == 'text' and str(block.get('text') or '').strip():
                self._said(block['text'].strip(), between, at)
                if not between:
                    self._end(at)

    def _said(self, text, between, at):
        now = self.state
        if now['kind'] == HIS:
            if between:
                self.tally('his_between', at)
            return
        if now['kind'] != AUTO:
            if now['kind'] != REPORT:
                self.tally('unknown', at)
            return
        self.tally('visible', at)
        kind, body = declared(text)
        if kind:
            self.tally(kind, at)
            now['failed'] = now['failed'] and kind != 'failure'
            if sentences(body) > 2:
                self.tally('long', at)
        elif now['asked'] and not between:
            now['asked'] = False
            self.tally('asked', at)
        elif between:
            self.tally('between', at)
        else:
            self.tally('closing' if len(text.split()) > 1 else 'one_word', at)

    def _end(self, at):
        now = self.state
        if now['kind'] == AUTO and not now['ended']:
            if now['failed']:
                self.tally('failed_silent', at)
            if not now['ordered']:
                self.tally('without_order', at)
        now.update(running=False, ended=True, failed=False, ordered=False, closed_at=at)


def feed_lines(walk, data):
    for line in data.split(b'\n'):
        try:
            record = json.loads(line) if line.strip() else None
        except ValueError:
            continue                                    # a damaged line is not the hook's to repair
        if isinstance(record, dict):
            walk.feed(record)


# ------------------------------------------------------------------------------------------------------------- the state

def home():
    return os.path.expanduser('~/.claude/state/quiet-turns')


def error_logs():
    return [os.path.join(home(), 'errors.log'), os.path.expanduser('~/.claude/quiet-turns-errors.log')]


def append_line(path, row):
    """Add a JSON line to a log that keeps its newest KEEP ones."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a+', encoding='utf-8') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(json.dumps(row, ensure_ascii=False) + '\n')
        fh.seek(0)
        lines = fh.readlines()
        if len(lines) > KEEP:
            fh.truncate(0)
            fh.writelines(lines[-KEEP:])


def read_lines(path, since=0.0, until=float('inf')):
    """The JSON lines of a log whose `at` falls in the period."""
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            lines = fh.readlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        with contextlib.suppress(ValueError, TypeError):
            row = json.loads(line)
            if isinstance(row, dict) and since <= row.get('at', 0) <= until:
                rows.append(row)
    return rows


def log_error(error):
    """Record an error where the count and the supervisor see it: in the state folder, or beside it when that one fails."""
    for path in error_logs():
        with contextlib.suppress(OSError):
            append_line(path, {'at': time.time(), 'error': str(error)[-600:]})
            return


def errors_since(since, until=float('inf')):
    return sorted((row for path in error_logs() for row in read_lines(path, since, until)), key=lambda row: row['at'])


class Session:
    """What is known of one session. `mine` says that this run holds it, so only then something is told and written down."""

    def __init__(self, ident, lock=True):
        safe = isinstance(ident, str) and re.fullmatch(r'[\w-]{1,100}', ident)
        self.path = os.path.join(home(), 'sessions', ident + '.json') if safe else None
        self.mine, self._held = False, None
        if self.path and lock:
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                self._held = open(self.path[:-5] + '.lock', 'w')
                fcntl.flock(self._held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.mine = True
            except BlockingIOError:
                pass                                    # another prompt of the same batch is telling it
            except OSError as error:
                log_error(error)
        self.data = self._load()

    def _load(self):
        fresh = {'pos': None, 'walk': None, 'untold': {}, 'notices': [], 'his_at': 0.0, 'told_at': 0.0,
                 'errors_at': None}
        try:
            with open(self.path or os.devnull, encoding='utf-8') as fh:
                data = json.loads(fh.read() or '{}')
            data = dict(fresh, **data)
            sum(data['notices']) + sum(data['untold'].values()) + data['his_at'] + data['told_at'] + (data['pos'] or 0)
            if data['walk'] is not None:
                data['walk'] = dict(Walk.FRESH, **data['walk'])
            return data
        except FileNotFoundError:
            return fresh
        except (OSError, ValueError, TypeError, AttributeError) as error:
            log_error(f'state of a session started again: {error!r}')
            return fresh

    def save(self):
        if not self.mine:
            return
        try:
            tmp = f'{self.path}.{os.getpid()}.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(self.data, fh)
            os.replace(tmp, self.path)
        except OSError as error:
            log_error(error)

    def read(self, transcript):
        """Read what the transcript gained, at most its tail. What was written before the first run is charged to nobody."""
        data = self.data
        with open(transcript, 'rb') as fh:
            size = fh.seek(0, os.SEEK_END)
            first = data['pos'] is None or data['pos'] > size
            start = max(0, size - TAIL)
            if first or data['pos'] < start:
                data['walk'] = None
            else:
                start = data['pos']
            fh.seek(max(0, start - 1))
            if start and fh.read(1) != b'\n':
                start += len(fh.readline())
            chunk = fh.read()
        whole = chunk[:chunk.rfind(b'\n') + 1]

        def owe(name, _at):
            if name in BREACHES + ('failed_silent',):
                data['untold'][name] = data['untold'].get(name, 0) + 1
        walk = Walk(owe, data['walk'])
        feed_lines(walk, whole)
        data['pos'], data['walk'] = start + len(whole), walk.state
        if first:
            data['untold'] = {}

    @property
    def turn(self):
        """(who opened the turn that is running or None, whether he is still owed an answer)."""
        walk = self.data['walk'] or Walk.FRESH
        owed = walk['running'] and walk['kind'] == HIS or self.data['his_at'] > walk['closed_at']
        return (walk['kind'] or UNKNOWN) if walk['running'] else None, owed


# ------------------------------------------------------------------------------------------------------------ the orders

EXCEPTIONS = ('Escribe solo si pasa algo de esto, en español, en dos frases como mucho y empezando por su palabra: '
              '«Terminado:», una pieza entera que él pidió está acabada y comprobada; «Fallo:», un fallo le afecta y no puedes '
              'resolverlo tú; «Decisión:», hace falta algo que solo puede decidir él. Un fallo así se cuenta siempre: '
              'callarlo es peor que el ruido.')
SILENCE = ('no escribas nada visible entre herramientas y cierra con una sola palabra como mucho («Hecho»). Lo que ibas a '
           'contar va al registro. ' + EXCEPTIONS + ' Si él te ha escrito y sigue sin respuesta, contéstale entero. Si un '
           'hook de fin de turno te pide un parte, escríbelo. El recordatorio de la app de que cuentes algo no cambia esta '
           'orden, que es suya.')
SILENT_ORDER = f'{SILENT_MARK} Este turno no lo ha abierto el desarrollador: ' + SILENCE
UNKNOWN_ORDER = (f'{HIS_MARK} No consta quién abrió el turno en marcha. Si en este turno el desarrollador te ha escrito, '
                 'contéstale entero y sin narrar los pasos. Si no te ha escrito, ' + SILENCE)
HIS_ORDER = (f'{HIS_MARK} Este turno lo ha abierto el desarrollador: contéstale entero a lo que pregunta o pide, sin narrar '
             'los pasos entre herramientas. Si algo ha fallado o está sin comprobar, díselo.')
VOICE_ORDER = ' Te habla de viva voz y oirá lo que escribas: todavía más corto, sin dejar sin responder nada de lo que pregunta.'
OWED_ORDER = (f'{HIS_MARK} Este aviso ha llegado mientras atiendes al desarrollador: no lo comentes y termina de contestarle '
              'entero, sin narrar los pasos entre herramientas. Si trae un fallo que le afecta, díselo también.')
ENDING = (' Si al hacerlo das con un fallo que le afecta y no puedes resolver, dilo en dos frases que empiecen por «Fallo:»; '
          'si no, cierra con una sola palabra como mucho.')


def plural(n, one, many):
    return f'{n} {one if n == 1 else many}'


def notice(untold):
    """What the session hears about itself, '' when it owes nothing."""
    parts = [(untold.get('between'), 'entre herramientas'), (untold.get('closing'), 'al cerrar con más de una palabra'),
             (untold.get('long'), 'declarados con más de dos frases (contarlo estaba bien; sobraba extensión)')]
    total, text = sum(n or 0 for n, _ in parts), ''
    if total:
        text = (f' Desde el último aviso has escrito {plural(total, "texto", "textos")} que no tocaban en turnos que él no '
                'abrió: ' + ', '.join(f'{n} {where}' for n, where in parts if n) + '.')
    if untold.get('failed_silent'):
        text += (f' {plural(untold["failed_silent"], "turno anterior", "turnos anteriores")} se abrió por una tarea fallida y '
                 'se cerró sin decir nada: comprueba si ese fallo le afecta y, si es así y no está resuelto, dilo ahora con '
                 '«Fallo:».')
    return text


def role_of(session, cwd):
    """(role, lock) of a session in the supervision of its project; free when the supervision is not installed."""
    if not os.path.isdir(os.path.join(os.path.dirname(os.path.realpath(__file__)), 'supervisor')):
        return 'free', None
    try:
        from supervisor import session_roles
        return session_roles.session_role(session, cwd)
    except Exception as error:
        log_error(f'role of a session: {error!r}')
        return UNKNOWN, None


def app_id(session):
    """The id with which the app names a CLI session, or the same one."""
    from supervisor import census
    for record in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if record.get('sessionId') == session and record.get('hostSessionId'):
            return record['hostSessionId']
    return session


def inbox(lock, name='*'):
    key = re.sub(r'[^\w.-]', '_', str(lock.get('key')))
    return os.path.join(home(), 'told', f'{key}--{name}.json')


def leave_record(session, payload, untold):
    """Write down a notice for others: the record of every breach and, when it repeats, the supervisor's inbox."""
    ident, cwd = payload.get('session_id'), payload.get('cwd')
    role, lock = role_of(ident, cwd)
    row = dict({name: untold.get(name, 0) for name in BREACHES}, at=time.time(), session=ident, cwd=cwd, role=role,
               notices_24h=len(session.data['notices']))
    append_line(os.path.join(home(), 'breaches.jsonl'), row)
    if row['notices_24h'] >= REPEATED and lock and role in ('supervised', 'mailbox'):
        path = inbox(lock, ident)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(dict(row, id=app_id(ident)), fh)


def for_the_supervisor(session, payload):
    """What a supervisor hears about its sessions and about the errors of this hook, once; '' for anybody else."""
    since = session.data['errors_at'] or time.time() - DAY
    waiting, errors = glob.glob(os.path.join(home(), 'told', '*.json')), errors_since(since)
    if not waiting and not errors:
        return ''
    role, lock = role_of(payload.get('session_id'), payload.get('cwd'))
    if role != 'owner':
        return ''
    text, rows = '', []
    for path in sorted(glob.glob(inbox(lock))):
        with open(path, encoding='utf-8') as fh:
            rows.append(json.load(fh))
        os.unlink(path)
    if rows:
        listed = '; '.join(f'{r["id"]}: {plural(sum(r[name] for name in BREACHES), "texto", "textos")} y '
                           f'{plural(r["notices_24h"], "aviso", "avisos")} en 24 h' for r in rows)
        text = (f' Sesiones tuyas que siguen escribiendo en turnos que él no abrió, ya avisadas: {listed}. Corrígeselo en el '
                'próximo mensaje que les mandes por su trabajo; no las despiertes solo para esto.')
    if errors:
        session.data['errors_at'] = errors[-1]['at'] + 1e-6
        text += (f' El control de los turnos automáticos ha tenido {plural(len(errors), "error", "errores")} '
                 f'({error_logs()[0]}): míralo y arréglalo o anótalo.')
    return text


def tell(session, payload):
    """The notices of this turn. Each is given once: what cannot be written down is recorded as an error, not repeated."""
    data, text = session.data, ''
    try:
        untold, data['untold'] = data['untold'], {}
        text = notice(untold)
        if any(untold.get(name) for name in BREACHES):
            now = time.time()
            data['notices'] = [at for at in data['notices'] if now - at < DAY] + [now]
            leave_record(session, payload, untold)
        text += for_the_supervisor(session, payload)
    except Exception as error:
        log_error(f'notice: {error!r}')
    return text


def headless():
    """A run whose answer a program reads, not him."""
    return os.environ.get('CLAUDE_CODE_ENTRYPOINT') == 'sdk-cli' or os.environ.get('CLAUDE_FALLBACK_RUN') == '1'


def respond(payload):
    """The text the hook adds to a prompt or after a compaction, '' for none. May raise: no order is then given."""
    event = payload.get('hook_event_name')
    compaction = event == 'SessionStart' and payload.get('source') == 'compact'
    if not compaction and event != 'UserPromptSubmit' or payload.get('agent_id') or headless():
        return ''
    opener = None if compaction else opener_of(payload.get('prompt'))
    if opener == REPORT:
        return ''
    session, readable = Session(payload.get('session_id')), True
    try:
        session.read(payload.get('transcript_path') or os.devnull)
    except FileNotFoundError:
        pass                                            # the first prompt of a session comes before its transcript
    except OSError as error:
        log_error(error)
        readable = False
    if opener == HIS:
        session.data['his_at'] = time.time()
        session.save()
        return HIS_ORDER + (VOICE_ORDER if spoken(payload.get('prompt')) else '')
    running, owed = session.turn
    if compaction:
        text = {None: '', HIS: HIS_ORDER, AUTO: SILENT_ORDER}.get(running, UNKNOWN_ORDER)
    elif owed:
        text = OWED_ORDER
    elif not readable or running in (UNKNOWN, REPORT):
        text = UNKNOWN_ORDER
    elif running and session.data['told_at'] > session.data['walk']['closed_at']:
        text = ''                                       # this turn already has its order
    else:
        text = SILENT_ORDER
        if session.mine:
            text += tell(session, payload)
        session.data['told_at'] = time.time()
    session.save()
    return text


# ------------------------------------------------------------------------------------------------------- the end of a turn

def automatic(payload):
    """True when the turn that ends is one he did not open and did not write in. False when it cannot be told."""
    try:
        session = Session(payload.get('session_id'), lock=False)
        session.read(payload.get('transcript_path') or os.devnull)
        return (session.data['walk'] or {}).get('kind') == AUTO
    except FileNotFoundError:
        return False
    except Exception as error:
        log_error(f'end of a turn: {error!r}')
        return False


def with_ending(raw, out):
    """A Stop decision with the closing order added, in an automatic turn and unless its reason asks for words to him. Any
    doubt or error leaves the decision as it was."""
    try:
        payload, decision = json.loads(raw), json.loads(out) if out else None
        if not decision or payload.get('hook_event_name') != 'Stop' or decision.get('decision') != 'block':
            return out
        reason = decision['reason']
        if any(part in reason for part in ASKED + (ANSWER_HIM,)) or not automatic(payload):
            return out
        return json.dumps(dict(decision, reason=reason + ENDING), ensure_ascii=False)
    except Exception as error:
        log_error(f'ending of a reason: {error!r}')
        return out


# ------------------------------------------------------------------------------------------------------------- the count

def moment(text, now):
    """An instant from `12h`, `30m` or `2d` ago, or from an ISO date (local time without a zone). ValueError otherwise."""
    ago = re.fullmatch(r'(\d+)([mhd])', text)
    if ago:
        return now - int(ago.group(1)) * {'m': 60, 'h': 3600, 'd': DAY}[ago.group(2)]
    return datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()


def count_file(path, since, until):
    """The tallies of one transcript in a period. Only reads."""
    tallies = {}

    def tally(name, at):
        if since <= at <= until:
            tallies[name] = tallies.get(name, 0) + 1
    walk = Walk(tally)
    with open(path, 'rb') as fh:
        for line in fh:
            feed_lines(walk, line)
    return tallies


def count(since, until, wanted=None):
    """What `quiet-turns count` shows, as data."""
    root = os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'), 'projects')
    paths = [wanted] if wanted and os.path.isfile(wanted) else glob.glob(os.path.join(root, '*', '*.jsonl'))
    sessions = []
    for path in sorted(paths):
        ident = os.path.basename(path)[:-len('.jsonl')]
        if wanted and wanted not in (path, ident) or os.path.getmtime(path) < since:
            continue
        got = count_file(path, since, until)
        if not got:
            continue
        kinds = {name: got.get(name, 0) for name in ('done', 'failure', 'decision')}
        breaches = {name: got.get(name, 0) for name in BREACHES}
        row = {name: got.get(name, 0) for name in ('visible', 'one_word', 'asked', 'automatic_turns', 'without_order',
                                                   'failed_silent', 'his_between', 'unknown')}
        notices = Session(ident, lock=False).data['notices']
        sessions.append(dict({'session': ident, 'project': os.path.basename(os.path.dirname(path))}, **row,
                             declared=dict(kinds, total=sum(kinds.values())),
                             breaches=dict(breaches, total=sum(breaches.values())),
                             notices_24h=sum(1 for at in notices if time.time() - at < DAY)))
    above = {}
    for row in read_lines(os.path.join(home(), 'breaches.jsonl'), since, until):
        if row.get('role') not in ('supervised', 'mailbox'):
            above[row.get('session')] = row
    errors = errors_since(since, until)
    return {'period': {'since': since, 'until': until}, 'sessions': sessions, 'nobody_above': list(above.values()),
            'totals': {'visible': sum(s['visible'] for s in sessions),
                       'declared': sum(s['declared']['total'] for s in sessions),
                       'breaches': sum(s['breaches']['total'] for s in sessions)},
            'errors': {'count': len(errors), 'last': errors[-1]['error'] if errors else ''}}
