"""The pure half of the supervision reports: a stored snapshot in, the same text out, always.

`render(snapshot)` is a function of the snapshot alone. This module reads no clock, no environment variable, no locale
and no file, and it imports nothing of the package: the snapshot already holds every date, hour and count as the
words and numbers that are printed (the collector in `reports.py` formats them, in the configured time zone). That is
what makes two renders of one snapshot identical bytes under any `TZ` or `LANG`, and what `report --verify` checks.

The internal-code patterns (`find_codes`) are shared with `report --lint`, and `readable` is the composer's cleaning of
a registry cell: `collect` stores what it returns and the lint judges that same text, never the registry as written.
"""
import re
import unicodedata

VERSION = 1
WEEKDAYS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
MONTHS = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
          'noviembre', 'diciembre')

HEADINGS = ('## 1. Objetivos', '## 2. Qué se está haciendo', '## 3. Cola de la máquina y de la nube',
            '## 4. Lo que espera de ti', '## 5. Integración y despliegue', '## 6. La supervisión')
SECTION_7 = '## 7. '

NO_OBJECTIVES = 'La supervisora no tiene objetivos anotados.'
NO_WORK = 'Ninguna sesión trabaja ahora en el proyecto.'
NO_JOBS = 'No hay trabajos del proyecto en cola ni en la nube.'
NO_QUEUE = 'Esta máquina no tiene cola de trabajos pesados.'
NOTHING_WAITS = 'Nada espera de ti ahora.'
NO_INTEGRATION = 'Sin integraciones ni despliegues anotados en este ciclo.'
NO_REPORTS_SESSION = ('La supervisión aún no tiene su sesión de informes; los informes salen en la sesión '
                      'supervisora.')
SECTION_FAILED = 'La sección propia del proyecto no se pudo generar.'
MORE = 'y {n} más'

STATE_DONE = 'hecho y comprobado'
STATE_DONE_PLAIN = 'hecho'
STATE_AUTH = 'pendiente de una autorización'
STATE_THIRD = 'esperando a otra persona o servicio'
STATE_HARD = 'necesita una decisión tuya que no se puede tomar en tu lugar'

SUPERVISION_WORDS = {
    'working': 'trabajando',
    'guard': 'de guardia, sin trabajo autorizado pendiente',
    'paused': 'en pausa',
    'stale': 'sin dar señales de vida',
    'dead': 'parada: su sesión ya no tiene proceso',
    'none': 'sin estado conocido',
}
SUPERVISION_SHORT = {'working': 'trabajando', 'guard': 'de guardia', 'paused': 'en pausa', 'stale': 'sin señales',
                     'dead': 'parada', 'none': 'sin estado'}

REASON_WORDS = {
    'off': 'aquí no se usa sesión de informes y la supervisora no llegó a enseñarlo',
    'no-session': 'la supervisión no tenía sesión de informes',
    'archived': 'la sesión de informes estaba archivada',
    'declined': 'la app no dejó abrir la sesión de informes',
    'giveup': 'la sesión de informes no contestó tras varios intentos',
    'wrong-text': 'la sesión de informes no devolvió el texto tal cual',
    'held': 'la máquina estaba sin uso o en modo de reserva',
}
REASON_DEFAULT = 'no llegó a enviarse'


# ---------------------------------------------------------------- internal codes

# What a person must never have to read in a report: an app session id, a commit hash, a branch, a path, a task id.
# The path pattern comes before the hash one: a path is taken whole, never cut around a segment that looks like a hash.
# A path that starts with a dot is taken from the dot (`.claude/config.json`), never from its first letter, which
# left the dot behind in the report.
_PATTERNS = (
    ('session-id', re.compile(r'\blocal_[0-9A-Za-z-]{4,}')),
    ('branch', re.compile(r'\b(?:feature|fix|hotfix|release)/[\w./-]+')),
    ('path', re.compile(r'(?<![\w/])(?:~/|/)[\w.-]+(?:/[\w.-]+)*|(?<![\w/.])\.?[\w.-]+(?:/[\w.-]+)+'
                        r'\.[A-Za-z0-9]{1,6}\b|(?<![\w/.])\.[\w.-]+(?:/[\w.-]+)+')),
    ('hash', re.compile(r'(?<![0-9A-Za-z_])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{7,40}(?![0-9A-Za-z_])')),
    ('task-id', re.compile(r'\bT\d+(?:\.\d+)?\b')),
)


def find_codes(text):
    """[(start, end, kind)] of the internal codes in `text`, in order and without overlaps (the first kind of the list
    that claims a stretch keeps it)."""
    taken, found = [], []
    for kind, pattern in _PATTERNS:
        for match in pattern.finditer(text or ''):
            span = (match.start(), match.end())
            if any(span[0] < b and a < span[1] for a, b in taken):
                continue
            taken.append(span)
            found.append((span[0], span[1], kind))
    return sorted(found)


def plain(text):
    """`text` with each internal code replaced by an ellipsis (session titles, work units and queue labels: words the
    supervisor did not write for this report). The registry cells go through `readable` instead, which omits them."""
    out, last = [], 0
    for start, end, _ in find_codes(text):
        out.append(text[last:start])
        out.append('…')
        last = end
    out.append(text[last:])
    return re.sub(r'\s+', ' ', ''.join(out)).strip()


# What a dropped code leaves dangling in a registry cell: a preposition or article that had only the code after it
# («hecho en feature/x» -> «hecho»), a label that named only the code («Página: docs/a.html (72 audios)» ->
# «(72 audios)») and the separator that joined it to what comes next («en feature/x; luego» -> «en luego»).
_DANGLING_BEFORE = re.compile(r'\s*\b(?:de|del|la|las|el|los|en|a|con|por|para|desde|sobre|hasta|sin|al|y|o|e)$', re.I)
_LABEL_BEFORE = re.compile(r'\s*\b[\w-]+:$')
_SEPARATOR_AFTER = re.compile(r'\s*[:;,](?=\s)(?!\s*[)\]])')
# quotes left around nothing: an opening quote is one that no word or closing quote precedes
_EMPTY_QUOTES = re.compile(r'(?<![\w`])`[^\w`]*`|(?<![\w»])«[^«»\w]*»|(?<![\w"])"[^"\w]*"')
_EMPTY_GROUP = re.compile(r'[(\[]\s*[^()\[\]\w]*\s*[)\]]')
_JOIN_WORDS = re.compile(r'\b(?:y|e|o|ni)\b', re.I)
_QUOTE_OPEN = {'`': '`', '»': '«', '"': '"'}   # closing quote -> the one it closes


def _closes_quote(kept, after):
    """True when `kept` ends with the quote `after` starts with the closing mate of («`code`», ««code»»)."""
    opening = _QUOTE_OPEN.get(after[:1])
    return bool(kept and opening) and kept.endswith(opening)


def _only_join(gap):
    """True when `gap`, the text between two codes, holds no words but the connectors («+», «->», « y »): the two
    codes go and the join with them."""
    return not re.search(r'[^\W\d_]', _JOIN_WORDS.sub('', gap))


def omit_codes(text):
    """`text` with each internal code dropped, together with the brackets, quotes and separators it leaves empty:
    «Publicar (rama feature/x)» -> «Publicar (rama)», «hecho (verificado: tests/a.py)» -> «hecho (verificado)». Used
    on the registry cells the report prints, so a loose code the supervisor keeps for itself never reaches him."""
    text = text or ''
    codes = find_codes(text)
    kept, last, skipped = '', 0, False
    for index, (start, end, _) in enumerate(codes):
        if not skipped:
            kept += text[last:start]
        skipped = False
        last = end
        following = codes[index + 1][0] if index + 1 < len(codes) else len(text)
        after = text[end:following]
        if index + 1 < len(codes) and _only_join(after):
            skipped = True   # the next code goes too: nothing is left to clean between them
            continue
        if _closes_quote(kept, after):   # «`feature/x`»: the quotes quoted the code and go with it
            kept, after = kept[:-1], after[1:]
        tight = kept.rstrip()
        trimmed = _DANGLING_BEFORE.sub('', tight)
        dangling = trimmed != tight
        kept = trimmed if dangling else kept   # else the space before the code is kept for what follows
        if re.match(r'\s*(?:[(\[]|$)', after):
            kept = _LABEL_BEFORE.sub('', kept.rstrip())
        # the separator after the code goes only when a dangling word went too: else it still joins two clauses
        kept += _SEPARATOR_AFTER.sub('', after, count=1) if dangling else after
        last = following   # what came after the code until the next one is already in `kept`
    kept += text[last:]
    kept = _EMPTY_QUOTES.sub('', kept)
    kept = re.sub(r'\s*[:;,]\s*(?=[)\]])', '', kept)
    for _ in range(3):
        if not _EMPTY_GROUP.search(kept):
            break
        kept = _EMPTY_GROUP.sub('', kept)
    kept = re.sub(r'([(\[])\s+', r'\1', kept)
    kept = re.sub(r'\s+([,.;:)\]])', r'\1', kept)
    return re.sub(r'\s+', ' ', kept).strip().strip(' ,;:')


def clip_sentence(text, limit):
    """`text` cut to at most `limit` characters with sense: the whole sentences that fit when they are at least a third
    of the limit, else the whole words that fit with «…» after them."""
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    if len(text) <= limit:
        return text
    best = 0
    for match in re.finditer(r'[.!?;](?=\s)', text):
        if match.end() > limit:
            break
        best = match.end()
    if best >= limit // 3:
        cut = text[:best].rstrip()
        return cut[:-1] + '.' if cut.endswith(';') else cut
    cut = text[:limit - 1]
    space = cut.rfind(' ')
    if space >= limit // 2:
        cut = cut[:space]
    return cut.rstrip(' ,;:') + '…'


def readable(text, limit):
    """A registry cell as the report prints it: its loose internal codes omitted and its length cut with sense."""
    return clip_sentence(omit_codes(text), limit)


def clip(text, limit):
    """`text` with its whitespace squeezed and cut to `limit` characters, the last one an ellipsis when it was cut."""
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…' if limit > 1 else '…'


def clip_exact(text, limit):
    """Like `clip` but the cut text is exactly `limit` characters long (the ellipsis included)."""
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text if len(text) <= limit else text[:limit - 1] + '…'


def fold(text):
    """Lower case without accents, to read the state words of a registry."""
    decomposed = unicodedata.normalize('NFKD', str(text or ''))
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).lower().strip()


def objective_state(raw):
    """(words, done) of a registry state cell."""
    key = fold(raw)
    if key.startswith('hecho'):
        return (STATE_DONE if 'verificad' in key or 'comprobad' in key else STATE_DONE_PLAIN), True
    if key.startswith('espera autorizacion') or key.startswith('espera a autorizacion'):
        return STATE_AUTH, False
    if key.startswith('espera a un tercero') or key.startswith('espera a terceros'):
        return STATE_THIRD, False
    if key.startswith('limite duro'):
        return STATE_HARD, False
    return str(raw or '').strip(), False


def state_is_canonical(raw):
    """True for a registry state the report replaces by fixed words (its own text, a command included, is not shown)."""
    return objective_state(raw)[0] in (STATE_DONE, STATE_DONE_PLAIN, STATE_AUTH, STATE_THIRD, STATE_HARD)


def normalise(text):
    """The comparison form of a report: Unicode NFC, no trailing spaces on a line, no blank lines at either end."""
    lines = [line.rstrip() for line in unicodedata.normalize('NFC', str(text or '')).replace('\r\n', '\n').split('\n')]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return '\n'.join(lines)


# ---------------------------------------------------------------- the template

def _folded(items, cap, line):
    """The lines of a list cut to `cap` items with «y N más» after them."""
    shown = [line(i) for i in items[:cap]]
    if len(items) > cap:
        shown.append('- ' + MORE.format(n=len(items) - cap))
    return shown


def _span(minutes):
    minutes = max(0, int(minutes or 0))
    if minutes >= 2 * 1440:
        return f'{minutes // 1440} días'
    if minutes >= 60:
        return f'{minutes // 60} h {minutes % 60:02d} min'
    return f'{minutes} min'


def _section_objectives(snap, limits):
    obj = snap.get('objectives') or {}
    rows = obj.get('rows') or []
    out = []
    if obj.get('goal'):
        out.append('Meta: ' + clip_exact(obj['goal'], limits['objective_max_chars']))
        out.append('')
    if not rows:
        out.append(NO_OBJECTIVES)
        return out
    cap = limits['max_items']
    for row in rows[:cap]:
        words, done = objective_state(row.get('state'))
        text = clip_exact(row.get('objective'), limits['objective_max_chars'])
        out.append(f'- {text} — {words}')
        if row.get('criterion') and not done:
            out.append('  Se da por hecho cuando: ' + clip_exact(row['criterion'], limits['objective_max_chars']))
    if len(rows) > cap:
        out.append('- ' + MORE.format(n=len(rows) - cap))
    return out


def _section_work(snap, cap):
    work = snap.get('work') or {}
    sessions, flight = work.get('sessions') or [], work.get('in_flight') or []
    long, lost, failed = work.get('justified') or [], work.get('cut') or [], work.get('unstopped') or []
    if not any((sessions, flight, long, lost, failed)):
        return [NO_WORK]
    out = []
    if sessions:
        busy = sum(1 for s in sessions if s.get('working'))
        out.append(f'Sesiones abiertas: {len(sessions)}, de ellas {busy} trabajando ahora.')

        def line(s):
            if s.get('working'):
                return f'- {s.get("title")}: trabajando ahora'
            return f'- {s.get("title")}: quieta desde hace {_span(s.get("idle_min"))}'
        out += _folded(sessions, cap, line)
    if flight:
        if out:
            out.append('')
        out.append('Trabajo en curso que anota la supervisora:')
        out += _folded(flight, cap, lambda f: f'- {f.get("unit")}' + (f': {f["state"]}' if f.get('state') else ''))
    if long:
        if out:
            out.append('')
        out.append('Trabajo largo que sigue hasta una hora, con su motivo:')
        out += _folded(long, cap, lambda w: f'- {w.get("title")}: hasta las {w.get("until")}, {w.get("reason")}'
                       + (f'. Por lo que escribiste a las {w["ordered"]}: «{w["order"]}»' if w.get('order') else ''))
    if failed:
        if out:
            out.append('')
        out.append('Trabajo que la supervisión tenía que haber parado y sigue:')
        out += _folded(failed, cap, lambda w: f'- {w.get("title")}, se te avisó a las {w.get("at")}')
    if lost:
        if out:
            out.append('')
        out.append('Trabajo que se cortó porque su sesión se cerró:')
        out += _folded(lost, cap, lambda w: f'- {w.get("title")}, a las {w.get("at")}')
    return out


def _death_line(death):
    """One plain line about a death of the app (values already formatted by the collector)."""
    if death.get('cause') == 'oomd':
        head = f'La app se cerró por falta de memoria a las {death.get("at")}'
    else:
        head = f'La app se cerró a las {death.get("at")} (no se sabe por qué)'
    if not death.get('back'):
        return head + ' y todavía no ha vuelto.'
    verb = 'se relanzó' if death.get('by') == 'relaunch' else 'volvió a abrirse'
    return head + f' y {verb} a las {death["back"]}.'


def _section_queue(snap, cap):
    queue = snap.get('queue') or {}
    heavy, cloud = queue.get('heavy'), queue.get('cloud')
    items = [_death_line(d) for d in queue.get('app_deaths') or [] if isinstance(d, dict) and d.get('at')]
    for job in (heavy or []):
        if job.get('kind') == 'queued':
            items.append(f'En la cola de la máquina (puesto {job.get("place")}, lleva {_span(job.get("minutes"))} '
                         f'esperando): {job.get("label")}')
        else:
            items.append(f'Ocupa un hueco de la máquina desde hace {_span(job.get("minutes"))}: {job.get("label")}')
    for run in (cloud or []):
        items.append(f'En la nube, {run.get("state")}: {run.get("title")}')
    if items:
        return _folded(items, cap, lambda i: f'- {i}')
    return [NO_QUEUE if heavy is None else NO_JOBS]


def _section_asks(snap, cap):
    asks = snap.get('asks') or {}
    presented, unpresented = asks.get('presented') or [], int(asks.get('unpresented') or 0)
    out = []
    if presented:
        title = asks.get('questions_title') or 'la sesión de preguntas'
        if len(presented) == 1:
            out.append(f'Te he presentado 1 pregunta en «{title}» y sigue sin contestar:')
        else:
            out.append(f'Te he presentado {len(presented)} preguntas en «{title}» y siguen sin contestar:')
        out += _folded(presented, cap, lambda q: f'- {q}')
    if unpresented:
        if out:
            out.append('')
        if unpresented == 1:
            out.append('1 decisión anotada que aún no se te ha presentado: se te presentará en la tanda final.')
        else:
            out.append(f'{unpresented} decisiones anotadas que aún no se te han presentado: se te presentarán en '
                       f'la tanda final.')
    shown = snap.get('unshown')
    if isinstance(shown, int) and shown > 0:
        if out:
            out.append('')
        out.append(('1 entrega hecha (vídeo, audio, página de revisión o informe) que todavía no se te ha enseñado'
                    if shown == 1 else
                    f'{shown} entregas hechas (vídeos, audios, páginas de revisión o informes) que todavía no se te han '
                    f'enseñado') + ': hasta que se te enseñen, no se cierra ninguna sesión del proyecto.')
    return out or [NOTHING_WAITS]


def _section_integration(snap):
    integ = snap.get('integration') or {}
    out = []
    commit = integ.get('last_commit')
    if commit:
        out.append(f'Último cambio integrado: «{commit.get("subject")}» ({commit.get("date")}).')
    if integ.get('last_step'):
        out.append('Último paso anotado: ' + integ['last_step'])
    return out or [NO_INTEGRATION]


def _section_supervision(snap, cap):
    sup = snap.get('supervision') or {}
    state = sup.get('state') if sup.get('state') in SUPERVISION_WORDS else 'none'
    out = [f'La supervisora está {SUPERVISION_WORDS[state]}.']
    if sup.get('heartbeat') and state in ('stale', 'dead'):
        out.append(f'Su última señal fue a las {sup["heartbeat"]}.')
    if not sup.get('reports_session') and not sup.get('reports_off'):
        out.append(NO_REPORTS_SESSION)
    # a slot nobody generated (a machine switched off at night, a pause) is not announced as a failure: only a report
    # that was generated and did not reach him is named
    notes = [n for n in snap.get('notes') or [] if n.get('kind') != 'missed']

    def note(n):
        return (f'El informe de las {n.get("time")} no se pudo entregar: '
                f'{REASON_WORDS.get(n.get("reason"), REASON_DEFAULT)}.')
    out += _folded(notes, cap, note) if notes else []
    return out


def _summary(snap):
    rows = (snap.get('objectives') or {}).get('rows') or []
    done = sum(1 for r in rows if objective_state(r.get('state'))[1])
    asks = snap.get('asks') or {}
    waiting = len(asks.get('presented') or [])
    state = (snap.get('supervision') or {}).get('state')
    state = state if state in SUPERVISION_SHORT else 'none'
    if rows:
        objectives = f'{done} de {len(rows)} objetivos hechos'
    else:
        objectives = 'sin objetivos anotados'
    if waiting:
        questions = f'{waiting} pregunta{"s" if waiting != 1 else ""} esperando tu respuesta'
    else:
        questions = 'nada espera de ti'
    return f'{objectives} · {questions} · supervisión {SUPERVISION_SHORT[state]}'


def _assemble(snap, cap, limits):
    when, nxt = snap['when'], snap['next']
    out = [f'# Informe de {snap["project"]} — {when["weekday"]} {when["day"]} de {when["month"]}, {when["time"]}', '',
           _summary(snap), '']
    sections = (_section_objectives(snap, limits), _section_work(snap, cap), _section_queue(snap, cap),
                _section_asks(snap, cap), _section_integration(snap), _section_supervision(snap, cap))
    for heading, body in zip(HEADINGS, sections):
        out += [heading, ''] + body + ['']
    section = snap.get('project_section')
    head_len = len('\n'.join(out))
    if section:
        out += [SECTION_7 + section['heading'], '', section['text'] if section.get('text') else SECTION_FAILED, '']
    out.append(f'Datos tomados a las {snap["data_time"]}. Próximo informe: {nxt["weekday"]} a las {nxt["time"]}.')
    return '\n'.join(out) + '\n', head_len


def render(snapshot):
    """The report text of a snapshot. Lists fold to `max_items` and then shrink together until the part before the
    project's section fits `max_chars`; section 1 is never shortened to make room."""
    limits = snapshot['limits']
    cap = limits['max_items']
    text, head_len = _assemble(snapshot, cap, limits)
    while head_len > limits['max_chars'] and cap > 0:
        cap -= 1
        text, head_len = _assemble(snapshot, cap, limits)
    return text


def report_body(text):
    """The report without its project section (the part `max_chars` bounds) and without the closing line."""
    cut = text.find('\n' + SECTION_7)
    return text if cut < 0 else text[:cut + 1]


def shape_problems(text):
    """The reasons a stored report does not have the fixed shape: a heading missing or out of order, no title line, no
    closing line. Empty when it has it."""
    problems = []
    lines = text.split('\n')
    if not lines or not lines[0].startswith('# Informe de '):
        problems.append('title')
    position = -1
    for heading in HEADINGS:
        if heading not in lines:
            problems.append(heading)
            continue
        index = lines.index(heading)
        if index < position:
            problems.append(heading + ' (fuera de orden)')
        position = max(position, index)
    last = [line for line in lines if line.strip()]
    if not last or not last[-1].startswith('Datos tomados a las '):
        problems.append('closing line')
    return problems


def author_free_text(text):
    """The report with the parts the supervisor or the project wrote (the goal and objectives, section 1, and the
    project's section) taken out: what is left is the renderer's own text."""
    lines, keep, skipping = text.split('\n'), [], False
    for line in lines:
        if line.startswith('## '):
            skipping = line == HEADINGS[0] or line.startswith(SECTION_7)
        if not skipping:
            keep.append(line)
    return '\n'.join(keep)
