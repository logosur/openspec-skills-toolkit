"""One bounded hand-off per supervision scope. The registry remains authoritative."""
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from . import lock, projects, settings, util

VERSION = 2
LIMIT = 1200
SECTION = '## Resumen operativo'
FIELDS = ('Objetivo', 'Responsable', 'Resultado', 'Evidencia', 'Pendiente', 'Siguiente')


def _source(path):
    if path is None:
        return None
    try:
        info = path.lstat()
        if stat.S_ISREG(info.st_mode):
            return [str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
    except OSError:
        pass
    return None


def _prefix(path, limit):
    with path.open('rb') as stream:
        return stream.read(limit).decode('utf-8', 'replace').splitlines()


def _summary(path):
    """Only explicit fields in the current record. Never excerpt an arbitrary log or a past objective."""
    fields = {}
    active = False
    lines = _prefix(path, 16384)
    for line in lines:
        if line.startswith('## '):
            if active:
                break
            active = line.strip() == SECTION
        elif active:
            name, _, value = line.removeprefix('- ').partition(':')
            if name in FIELDS and value.strip():
                fields[name] = ' '.join(value.split())[:130]
    if fields:
        return [f'{name}: {fields[name]}' for name in FIELDS if name in fields]
    # Pre-summary records: label the original goal as historical. Never guess a next action from a log.
    result = []
    for n, line in enumerate(lines, 1):
        if line.startswith('## Log de rondas') or len(result) >= 3:
            break
        if line == '## Meta (F0b)' and n < len(lines) and not lines[n].startswith('#'):
            result.append('Meta inicial: ' + ' '.join(lines[n].split())[:130])
        if line in ('## Trabajo en vuelo (§W)', '## Cola de decisiones'):
            result.append(f'{line[3:]} · línea {n}')
    return ['Registro anterior. Verifica el estado actual.', *result] if result else []


def _registry(project, owner):
    directory = Path(project['registry_dir']).resolve()
    path = Path(owner.get('registry') or '')
    if not path.is_absolute():
        path = Path(project['checkout']) / path
    if path.suffix != '.md':
        return None
    if path.parent.resolve() == directory:
        return path
    # Subproject migration leaves a link at the previous location in the parent directory.
    # Only read the canonical regular file in this exact scope, never an arbitrary link target.
    if project.get('subproject') and path.parent.resolve() == directory.parent and path.is_symlink():
        target = directory / path.name
        if path.readlink() in (Path(directory.name) / path.name, target):
            return target
    return None


def _notes(project, explicit):
    if explicit:
        return Path(explicit).expanduser() / 'Estado.md', None
    root = settings.CONFIG.get('brief_notes_root')
    if not root:
        return None, None
    base = Path(root).expanduser()
    if not base.is_absolute():
        return None, None
    directory = base / Path(project['checkout']).name
    if directory.is_symlink():
        return None, None
    return directory / 'Estado.md', directory / 'README.md'


def _matches(readme, checkout):
    lines = _prefix(readme, 4096)
    if not lines or lines[0] != '---' or '---' not in lines[1:]:
        return False
    return f'repositorio: {checkout}' in lines[1:lines.index('---', 1)]


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:20]


def _store(cache, token, text):
    cache.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=cache.parent, delete=False, encoding='utf-8') as stream:
        try:
            json.dump({'token': token, 'text': text}, stream)
            stream.flush()
            os.replace(stream.name, cache)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def render(project, owner, notes=None, since=None):
    """Return a versioned summary. No vault discovery, transcript reads or calls to an agent."""
    registry = _registry(project, owner)
    status, readme = _notes(project, notes)
    state = [owner.get(k) for k in ('session_id', 'phase', 'round', 'state')]
    files = [_source(registry), _source(status), _source(readme)]
    scope = _digest([project['key'], str(status), str(readme)])
    token = _digest([VERSION, scope, state, files])
    if since == token:
        return f'{token} sin cambios en el resumen'
    cache = Path(util.home()) / 'brief' / (scope + '.json')
    saved = util.read_json(cache)
    if isinstance(saved, dict) and saved.get('token') == token and isinstance(saved.get('text'), str):
        return saved['text'][:LIMIT]

    lines = [f'{token} · {project["key"]} · {owner.get("phase") or "-"} / {owner.get("round") or 0}',
             'Contexto orientativo. Verifica cambios y permisos en origen.']
    if files[0]:
        lines.append(registry.name[:96])
        try:
            fields = _summary(registry)
        except OSError:
            return 'Registro no disponible. Comprueba el estado antes de continuar.'
        lines.extend(fields or ['Sin resumen operativo. Consulta solo la sección activa.'])
    else:
        lines.append('Sin registro vigente.')
    if files[1]:
        # Only the newest entry title. The body of a private note never enters the cache or the hook.
        try:
            matched = readme is None or (files[2] and _matches(readme, project['checkout']))
            headings = _prefix(status, 4096) if matched else []
        except OSError:
            return '\n'.join(lines + ['Estado.md no disponible.'])[:LIMIT]
        title = next((line[3:] for line in headings if re.match(r'^## \d{4}-\d\d-\d\d\b', line)), '')
        if title:
            lines.append('Estado.md del proyecto · ' + title[:120])
    result = '\n'.join(lines)[:LIMIT]
    if files != [_source(registry), _source(status), _source(readme)]:
        return 'Registro o nota en edición. Vuelve a comprobar el resumen.'
    try:
        _store(cache, token, result)
    except OSError:
        pass  # a read-only cache must not lose the summary
    return result


def cmd_brief(args):
    project = projects.resolve_supervision(args.dir, args.subproject, args.session)
    owner = util.read_json(lock.Store.path(project['key']), {})
    print(render(project, owner if isinstance(owner, dict) else {}, args.notes, args.since))
    return 0


def resume(owner):
    if not owner.get('checkout') or not owner.get('registry'):
        return ''
    project = projects.project_of_lock(owner)
    if project['key'] != owner.get('key'):
        return ''
    return '\n' + render(project, owner)
