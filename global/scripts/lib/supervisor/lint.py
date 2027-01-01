"""The skill file a supervisor runs on: freshness and lint."""
import glob
import os
import re
import time
from datetime import datetime

from . import census, lock as lock_mod, providers, reloaddigest, settings, transcripts, util


def skill_file():
    return os.path.expanduser(os.environ.get('SUPERVISOR_SKILL_FILE', settings.SKILL_FILE))


def skill_mtime():
    """Newest mtime (float) of the skill file and of reference/*.md next to it, or None when SKILL.md is missing."""
    try:
        newest = os.stat(skill_file()).st_mtime
    except OSError:
        return None
    for path in glob.glob(os.path.join(glob.escape(os.path.dirname(skill_file())), 'reference', '*.md')):
        newest = max(newest, util.file_mtime(path))
    return newest


def skill_name():
    """Name of the supervisor's skill: the folder of the configured skill file (what the Skill tool is called with)."""
    return os.path.basename(os.path.dirname(os.path.expanduser(settings.SKILL_FILE)))


def reload_globs():
    """Broad reload globs (all skills, global rules, supervisor-lock and its libraries): kept for paused projects and
    explicit SUPERVISOR_RELOAD_GLOBS overrides."""
    value = os.environ.get('SUPERVISOR_RELOAD_GLOBS')
    return [p for p in value.split(os.pathsep) if p] if value else list(settings.RELOAD_GLOBS)


def text_reload_globs():
    """Globs of text a live supervisor loads beyond its own skill files (global rules); honors SUPERVISOR_RELOAD_GLOBS
    when a caller sets it explicitly."""
    value = os.environ.get('SUPERVISOR_RELOAD_GLOBS')
    return [p for p in value.split(os.pathsep) if p] if value else list(settings.TEXT_RELOAD_GLOBS)


def script_reload_globs():
    """Globs of supervisor-lock and its libraries: changes here rearm a running watcher instead of reloading the skill."""
    value = os.environ.get('SUPERVISOR_SCRIPT_GLOBS')
    return [p for p in value.split(os.pathsep) if p] if value else list(settings.SCRIPT_RELOAD_GLOBS)


def broad_reload(checkout):
    """Whether the broad check (scripts included) applies: a project the developer paused, whose watcher holds and
    cannot hear `WATCHER_REARM`. Not during a fallback episode that holds it too: nothing wakes it for a script change
    then."""
    return bool(providers.pause_of(checkout) and not providers.fallback_of(project=checkout))


def reload_floor(include_scripts=False):
    """Newest mtime of what a reload covers.

    With `include_scripts=False` (default, live supervisors): the supervisa-sesiones skill files and the global rules
    (`text_reload_globs`). With `include_scripts=True` (paused projects, the broad check): every `reload_globs` file,
    including supervisor-lock and its libraries. A load older than this missed an update."""
    newest = skill_mtime() or 0.0
    for pattern in (reload_globs() if include_scripts else text_reload_globs()):
        for path in glob.glob(os.path.expanduser(pattern)):
            newest = max(newest, util.file_mtime(path))
    return newest


def reload_digest(include_scripts=False):
    """Content digest of what a reload covers: the skill, its references, `text_reload_globs` (or broad `reload_globs`
    when `include_scripts=True`) and the supervision config (`skill_text_hash` / `skill_seen_hash` record them).
    Content, not mtime: a copy that keeps an old mtime still moves it."""
    skill = skill_file()
    patterns = reload_globs() if include_scripts else text_reload_globs()
    return reloaddigest.digest(patterns + [os.path.join(glob.escape(os.path.dirname(skill)), 'reference', '*.md')],
                               [skill, reloaddigest.config_file()])


def script_mtime():
    """Newest mtime (float) of supervisor-lock and its libraries (`script_reload_globs`), or None when none exist."""
    newest = None
    for pattern in script_reload_globs():
        for path in glob.glob(os.path.expanduser(pattern)):
            mt = util.file_mtime(path)
            if mt:
                newest = mt if newest is None else max(newest, mt)
    return newest


def script_digest():
    """Content digest of supervisor-lock and its libraries (`script_reload_globs`)."""
    return reloaddigest.digest(script_reload_globs())


def skill_load_proof(session, include_scripts=False):
    """Whether `session`'s own transcript shows it loaded the skill after the newest update (`reload_floor`).

    ('loaded', epoch of that load); ('not-loaded', floor) when a transcript was read and has none, or the scan ran over
    its budget, which the supervisor fixes by invoking the skill; ('no-transcript', None) when none can be found or
    read, which it cannot fix: the caller then fails open and says so."""
    floor = reload_floor(include_scripts=include_scripts)
    read_any = False
    for path in census.transcripts_of(session):
        try:
            when = transcripts.skill_load_after(path, skill_name(), floor)
        except TimeoutError:
            read_any = True
            continue
        except OSError:
            continue
        read_any = True
        if when is not None:
            return 'loaded', when
    return ('not-loaded', floor) if read_any else ('no-transcript', None)


GUARD_SECTION = settings.GUARD_SECTION


# ---------------------------------------------------------------- skill lint
# Fixes to the skill tend to grow its core past the 20,000 characters the app keeps after a compaction (the cut then
# falls before the sections that must survive it), and to leave in the detail files the text a fix replaced.
# `skill-lint` fails on both, and the self-test runs it on the installed skill.
SKILL_CORE_MAX_CHARS = 17500      # the body, without the frontmatter
SKILL_FILE_MAX_BYTES = 20000      # the whole file: the strictest reading of «the first 20,000»
SKILL_ANCHORS = settings.SKILL_ANCHORS   # what the core must keep within the part a compaction keeps
SKILL_STALE = (
    (r'TANDA FINAL`? y libera el cerrojo', 'tras la tanda final la raíz no libera el cerrojo: se queda de guardia'),
    (r'el cerrojo sin liberar', 'la raíz no libera el cerrojo al terminar: guardia'),
    (r'ni aunque (?:[eé]l )?acabe de escribir', 'una sesión que el desarrollador lleva en persona sí puede preguntarle'),
    (r'tambi[eé]n la deniega\s+aunque haya escrito', 'con el desarrollador delante la pregunta pasa'),
    (r'Al recargarla tras el (?:segundo )?cambio', 'los pasos de recarga van en reference/cambios.md, no en el núcleo'),
)

# What each role reads to start, and how long each page may be, in characters. A page nobody finishes is a page nobody
# obeys; the whole is what an overlay left in place makes grow.
REFERENCE_MAX_CHARS = {
    'raiz.md': 14000, 'cometido.md': 16000, 'arranque.md': 20000, 'f4b-cierre-de-sesiones.md': 14000,
    'f5-decisiones.md': 15000, 'vigilancia.md': 47000, 'registro-y-cierre.md': 12000, 'informes.md': 13500,
    'modo-reserva.md': 14300, 'subsupervision-consumo.md': 5800, 'piezas-opcionales.md': 11700, 'cambios.md': 10000,
}
SKILL_MAX_CHARS = 205000
ROLE_READS = (
    ('raíz', ('SKILL.md', 'reference/raiz.md', 'reference/arranque.md'), 50000),
    ('sesión con cometido', ('SKILL.md', 'reference/cometido.md'), 32000),
)
RETIRED_REFERENCES = {
    'f1-f4.md': 'raiz.md', 'f6-f9.md': 'cometido.md', 'sesion-supervisada.md': 'cometido.md',
    'subproyectos.md': 'arranque.md', 'anti-patrones.md': 'la página de cada papel', 'modo-publicar-primero.md': 'cometido.md',
}
# A file the core names «if it is there»: a machine adds it in its own overlay, and no machine has to.
OPTIONAL_REFERENCES = ('reference/politica-de-la-maquina.md',)
# Sentences that are no longer true, or that sent a session to ask, to wait or to do the work itself. They are looked for
# sentence by sentence, without line breaks or emphasis: (pattern, what makes the sentence right, why).
ROOT_ONLY = r'ra[ií]z|\broot\b'
FORBIDDEN_SENTENCES = (
    (r'supervisora\b.{0,80}\b(?:nunca|no) se (?:cierra|archiva)|no se cierra ni se archiva|supervisor\b.{0,60}\bnever '
     r'(?:archived|closed)', ROOT_ONLY + r'|mientras|hasta que', 'solo la raíz es permanente'),
    (r'sesi[oó]n de (?:preguntas|informes|cierre)\b.{0,80}\bnunca se (?:cierra|archiva)', r'mientras',
     'una sesión auxiliar se archiva cuando ya no tiene nada que hacer'),
    (r'supervisora\b.{0,60}\b(?:conserva|mantiene|guarda)\b.{0,20}\bcerrojo', ROOT_ONLY, 'solo la raíz conserva el cerrojo'),
    (r'supervisora\b.{0,60}\b(?:queda|sigue|est[aá]) de guardia', ROOT_ONLY + r'|\bno (?:se )?(?:queda|sigue|est[aá])',
     'solo la raíz se queda de guardia'),
    (r'(?:despliega|integra)n? (?:solo |[uú]nicamente )?la supervisora|solo (?:la supervisora|ella) (?:despliega|integra)'
     r'|(?:integrar|desplegar|despliegue|integraci[oó]n)\b.{0,30}\b(?:es|son|siguen siendo) (?:solo )?de la supervisora'
     r'|desplegar no es tuyo|only the supervisor (?:deploys|integrates|merges)|\bthe supervisor does\W*$',
     None, 'quien lleva el cometido integra y despliega donde está autorizado; la raíz, nunca'),
    (r'(?:le puedes preguntar|puedes preguntarle|le preguntas) (?:aqu[ií]|all[ií])|escribiendo\b.{0,60}\bpuedes preguntarle',
     None, 'que él esté delante dice dónde se muestra una pregunta admitida, no que se pueda preguntar'),
    (r'«Confirmar» como opci[oó]n|para que (?:la|las|lo|los) confirme|decisi[oó]n(?:es)? (?:a|para|por) confirmar'
     r'|cada decisi[oó]n para confirmar', None, 'lo decidido se cuenta en la página; no se pide confirmarlo'),
    (r'¿Quieres modificar algo m[aá]s', None, 'no es una pregunta con motivo'),
    (r'con las opciones y la que recomiendas', None, 'si recomiendas una, la aplicas y lo cuentas'),
    (r'necesita una sesi[oó]n con cometido', None, 'una orden dice quién, qué y cuándo: «abre su cometido y lánzalo ahora»'),
    (r'toma(?:s)? t[uú] (?:el relevo|el trabajo)|\btake over the work yourself', None, 'la raíz releva al encargado, no lo sustituye'),
    (r'ask (?:the user |the developer |him )?once\b|ask which files belong', None,
     'se deduce, se dice cuál y se sigue; lo demás, el motivo de `ask-queue`'),
)


def lint_roots():
    env = os.environ.get('SUPERVISOR_LINT_ROOTS')
    if env is not None:
        return [p for p in env.split(os.pathsep) if p]
    claude = os.path.expanduser('~/.claude')
    return [os.path.dirname(skill_file()), os.path.join(claude, 'rules'),
            os.path.join(claude, 'commands', 'supervisa-sesiones.md')] + [os.path.expanduser(p) for p in settings.SKILL_LINT_ROOTS]


def chars_of(path):
    """Length of a text in characters, 0 when it is missing."""
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return len(handle.read())
    except OSError:
        return 0


def size_problems(folder):
    """What is longer than it may be: each reference, what a role reads to start, and the whole skill."""
    references = sorted(glob.glob(os.path.join(glob.escape(folder), 'reference', '*.md')))
    sizes = {os.path.basename(path): chars_of(path) for path in references}
    problems = [f'REFERENCE_TOO_LONG reference/{name} {size} caracteres (máximo {REFERENCE_MAX_CHARS[name]})'
                for name, size in sizes.items() if size > REFERENCE_MAX_CHARS.get(name, size)]
    for role, names, limit in ROLE_READS:
        total = sum(chars_of(os.path.join(folder, name)) for name in names)
        if total > limit:
            problems.append(f'ROLE_READS_TOO_MUCH {role}: {total} caracteres para empezar (máximo {limit}): {", ".join(names)}')
    total = chars_of(os.path.join(folder, 'SKILL.md')) + sum(sizes.values())
    if total > SKILL_MAX_CHARS:
        problems.append(f'SKILL_TOO_LONG {total} caracteres en toda la skill (máximo {SKILL_MAX_CHARS})')
    return problems


def sentences(content):
    """(line, sentence) of a text: each on one line, without emphasis. A blank line, a list item, a title, a row or a
    quote also ends a sentence."""
    start = 0
    for end in re.finditer(r'(?<=[.;:!?])\s+|\n\s*\n|\n(?=\s*(?:[-*>|#]|\d+\.)\s?)|\Z', content):
        piece = content[start:end.start()]
        if piece.strip():
            lead = len(piece) - len(piece.lstrip())
            yield content.count('\n', 0, start + lead) + 1, ' '.join(re.sub(r'[*_`]', '', piece).split())
        start = end.end()


def sentence_problems(name, content):
    """Sentences of `FORBIDDEN_SENTENCES` in one file."""
    return [f'STALE {name}:{line} «{found.group(0)}»: {why}'
            for line, sentence in sentences(content) for pattern, right, why in FORBIDDEN_SENTENCES
            for found in [re.search(pattern, sentence, re.I)]
            if found and not (right and re.search(right, sentence, re.I))]


def link_problems(name, content, folder):
    """Links of one file to a reference that was retired or that is not there."""
    problems = [f'REFERENCE_RETIRED {old} en {name}: ahora es {new}' for old, new in RETIRED_REFERENCES.items()
                if re.search(r'(?<![\w-])' + re.escape(old), content)]
    if os.path.dirname(name) == os.path.join(folder, 'reference'):
        problems += [f'REFERENCE_MISSING {link} en {name}' for link in sorted(set(re.findall(r'reference/[\w.-]+\.md', content)))
                     if os.path.basename(link) not in RETIRED_REFERENCES and link not in OPTIONAL_REFERENCES
                     and not os.path.isfile(os.path.join(folder, link))]
    return problems


def skill_lint():
    """Problems of the installed skill, as lines; [] when it is sound."""
    problems = []
    path = skill_file()
    try:
        raw = open(path, 'rb').read()
    except OSError:
        return [f'MISSING {path}']
    text = raw.decode('utf-8', errors='replace')
    body = text.split('\n---\n', 1)[1] if text.startswith('---\n') and '\n---\n' in text else text
    if len(body) > SKILL_CORE_MAX_CHARS:
        problems.append(f'CORE_TOO_LONG {len(body)} caracteres de núcleo (máximo {SKILL_CORE_MAX_CHARS})')
    if len(raw) > SKILL_FILE_MAX_BYTES:
        problems.append(f'FILE_TOO_LONG {len(raw)} bytes (máximo {SKILL_FILE_MAX_BYTES}: la app corta ahí al compactar)')
    kept = raw[:SKILL_FILE_MAX_BYTES].decode('utf-8', errors='replace')
    for anchor in SKILL_ANCHORS:
        if anchor not in kept:
            problems.append(f'ANCHOR_MISSING «{anchor}» no está en la parte del núcleo que sobrevive a una compactación')
    for ref in sorted(set(re.findall(r'reference/[\w.-]+\.md', text))):
        if ref not in OPTIONAL_REFERENCES and not os.path.isfile(os.path.join(os.path.dirname(path), ref)):
            problems.append(f'REFERENCE_MISSING {ref}')
    folder = os.path.dirname(path)
    problems += size_problems(folder)
    files = []
    for root in lint_roots():
        if os.path.isfile(root):
            files.append(root)
        else:
            files += [f for f in glob.glob(os.path.join(glob.escape(root), '**', '*.md'), recursive=True)]
    for name in sorted(set(files)):
        if '.bak' in os.path.basename(name):
            continue
        try:
            content = open(name, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        problems += link_problems(name, content, folder)
        if os.path.basename(name) == 'cambios.md':
            continue  # a history of the fixes quotes what each one replaced
        problems += sentence_problems(name, content)
        for pattern, why in SKILL_STALE:
            for m in re.finditer(pattern, content, re.I):
                line = content.count('\n', 0, m.start()) + 1
                problems.append(f'STALE {name}:{line} «{m.group(0)}»: {why}')
    return problems


# ------------------------------------------------------------ coverage lint
# A watch duty that exists only as text looks specified while nothing enforces it. Two checks over the vigilance reference:
# the signals of its table against the list the code keeps (`watch.SIGNALS`), and a detector for every deadline.
VIGILANCE_REFERENCE = os.path.join('reference', 'vigilancia.md')
SIGNAL_SECTION = '### Señales y qué se hace con cada una'
DEADLINE_SECTION = '### Plazos por defecto'
TEXT_ONLY = 'ninguno (solo texto)'
SIGNAL_NAME = re.compile(r'^[A-Z][A-Z_]+(?:-[A-Z]+)*$')   # a hyphen joins the parts of a name: RECYCLE-ROLE
SIGNAL_SOURCES_EXCLUDED = ('selftest.py', 'lint.py')


def table_rows(text, heading):
    """The rows of the first table under `heading` (an `### ` title), each as its cells; the header is the first row."""
    rows, inside = [], False
    for line in text.splitlines():
        if not inside:
            inside = line.strip() == heading
            continue
        if line.startswith('#'):
            break
        stripped = line.strip()
        if not stripped.startswith('|'):
            if rows:
                break
            continue
        cells = [c.strip() for c in re.split(r'(?<!\\)\|', stripped.strip('|'))]
        if all(re.fullmatch(r':?-{2,}:?', c) for c in cells if c):
            continue
        rows.append(cells)
    return rows


def documented_signals(text):
    """The signal names in the first column of the signal table: the code spans that open the cell, first word each."""
    names = []
    for cells in table_rows(text, SIGNAL_SECTION)[1:]:
        lead = re.match(r'\s*((?:`[^`]+`\s*,?\s*)+)', cells[0] if cells else '')
        if not lead:
            continue
        for span in re.findall(r'`([^`]+)`', lead.group(1)):
            word = span.split(' ', 1)[0]
            if SIGNAL_NAME.match(word) and word not in names:
                names.append(word)
    return names


def source_has_signal(name, sources):
    pattern = re.compile('''['"]''' + re.escape(name) + '''[ '"]''')
    return any(pattern.search(text) for text in sources)


def code_sources():
    folder = os.path.dirname(os.path.abspath(__file__))
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), '*.py'))):
        if os.path.basename(path) in SIGNAL_SOURCES_EXCLUDED:
            continue
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                out.append(fh.read())
        except OSError:
            continue
    return out


def signal_problems(text, signals, sources=None):
    """Names present in only one of the table and `signals`, and names of `signals` no code prints."""
    documented = documented_signals(text)
    problems = [f'SIGNAL_NOT_EMITTED {name} está en la tabla de señales y watch.SIGNALS no lo incluye'
                for name in documented if name not in signals]
    problems += [f'SIGNAL_NOT_DOCUMENTED {name} está en watch.SIGNALS y la tabla de señales no tiene su fila'
                 for name in signals if name not in documented]
    if sources is not None:
        problems += [f'SIGNAL_NOT_IN_CODE {name} está en watch.SIGNALS y ningún módulo lo imprime'
                     for name in signals if not source_has_signal(name, sources)]
    return problems


def deadline_problems(text):
    """(problems, how many deadlines are text only) for the table «Plazos por defecto»."""
    rows = table_rows(text, DEADLINE_SECTION)
    if not rows:
        return [f'DEADLINES_MISSING no encuentro la tabla «{DEADLINE_SECTION[4:]}»'], 0
    header = [c.lower() for c in rows[0]]
    if 'detector' not in header:
        return ['DETECTOR_COLUMN_MISSING la tabla «Plazos por defecto» no tiene la columna Detector'], 0
    column = header.index('detector')
    problems, text_only = [], 0
    for cells in rows[1:]:
        cell = cells[column] if column < len(cells) else ''
        label = cells[0] if cells else '?'
        if not cell:
            problems.append(f'DETECTOR_EMPTY «{label}» no dice qué detecta su plazo (una señal, un comando o «{TEXT_ONLY}»)')
        elif cell == TEXT_ONLY:
            text_only += 1
        elif not (re.search(r'`[^`]+`', cell) or re.search(r'\b[A-Z][A-Z_]{2,}\b', cell)):
            problems.append(f'DETECTOR_UNNAMED «{label}» el detector «{cell}» no nombra una señal ni un comando')
    return problems, text_only


def coverage_lint(skill_path):
    """(problems, notes) of the vigilance reference next to `skill_path`; nothing when it has none."""
    path = os.path.join(os.path.dirname(skill_path), VIGILANCE_REFERENCE)
    try:
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
    except OSError:
        return [], []   # a missing reference is REFERENCE_MISSING's business
    from . import watch
    problems = signal_problems(text, watch.SIGNALS, code_sources())
    more, text_only = deadline_problems(text)
    notes = [f'DEADLINES_WITHOUT_DETECTOR {text_only} plazos sin detector ({TEXT_ONLY})'] if text_only else []
    return problems + more, notes


def cmd_skill_lint(args):
    problems = skill_lint()
    notes = []
    if os.path.isfile(skill_file()):
        more, notes = coverage_lint(skill_file())
        problems += more
    for line in problems + notes:
        print(line)
    print(f'SKILL_LINT {"FAIL" if problems else "ok"} {len(problems)}')
    return 1 if problems else 0


def skill_newer(lock, include_scripts=False):
    """A time (float) when the lock's owner has not read the skill or read an older version, else None.

    Without `skill_seen` the owner never read it (acquire/reclaim do not record it): any existing skill file counts.
    With `include_scripts=False` (default, live active supervisors): only text a supervisor loads counts (the
    supervisa-sesiones skill files, the global rules and the supervision config, stored in `skill_text_hash`).
    With `include_scripts=True` (paused projects, the broad check): every `reload_globs` file counts, including
    supervisor-lock and its libraries (stored in `skill_seen_hash`). A lock from before the digests is judged by mtime
    only.
    """
    mtime = skill_mtime()
    if mtime is None:
        return None
    seen = util.num(lock.get('skill_seen'))
    if seen is None:
        return mtime
    if mtime > seen + 1e-6:
        return mtime   # the skill files are newer than the read: the old rule, kept
    if include_scripts:
        stored = lock.get('skill_seen_hash')
        if isinstance(stored, str) and stored and reload_digest(include_scripts=True) != stored:
            return reload_floor(include_scripts=True) or mtime
        return None
    stored = lock.get('skill_text_hash')
    if isinstance(stored, str) and stored:
        if reload_digest(include_scripts=False) != stored:
            return reload_floor(include_scripts=False) or mtime
        return None
    # A lock written before `skill_text_hash` existed (it holds the broad `skill_seen_hash`, not the text-only digest):
    # judge rules by mtime so script-only changes never fire SKILL_CHANGED before the first reload after upgrade.
    if isinstance(lock.get('skill_seen_hash'), str) and lock.get('skill_seen_hash'):
        floor = reload_floor(include_scripts=False)
        read_at = max(seen, util.num(lock.get('skill_seen_at')) or 0.0)
        if floor > read_at + 1e-6:
            return floor
    return None


def settling(lock, changed_at, now=None):
    """Whether a change of `changed_at` is too recent to ask for a reload (`skill_quiet_min`): the file may still be
    being edited. Never for an owner that has not read the skill at all, nor for a time in the future."""
    if util.num(lock.get('skill_seen')) is None:
        return False
    age = (time.time() if now is None else now) - changed_at
    return 0 <= age < settings.SKILL_QUIET_MIN * 60


def skill_changed_line(project, owner_id):
    """SKILL_CHANGED line when `owner_id` holds the project lock and the skill file is newer than what it has read."""
    lock = lock_mod.Store().read(project['key'])
    if lock is None or lock.get('session_id') != owner_id:
        return None
    mtime = skill_newer(lock)
    if mtime is None or settling(lock, mtime):
        return None
    stamp = datetime.fromtimestamp(mtime).astimezone().isoformat(timespec='seconds')
    if util.num(lock.get('skill_seen')) is None:
        return (f'SKILL_CHANGED {stamp} (the skill has not been read since the lock was taken: invoke supervisa-sesiones, '
                f'open the question mailbox (F0b-F0c), then: supervisor-lock beat --session {owner_id} --skill-seen)')
    return (f'SKILL_CHANGED {stamp} (re-invoke supervisa-sesiones and re-read the reference files you are using, then: '
            f'supervisor-lock beat --session {owner_id} --skill-seen)')
