"""One bounded hand-off per supervision scope. The registry remains authoritative."""
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from . import lock, projects, util

VERSION = 1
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
    for line in _prefix(path, 16384):
        if line.startswith('## '):
            if active:
                break
            active = line.strip() == SECTION
        elif active:
            name, _, value = line.removeprefix('- ').partition(':')
            if name in FIELDS and value.strip():
                fields[name] = ' '.join(value.split())[:130]
    return [f'{name}: {fields[name]}' for name in FIELDS if name in fields]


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
    directory = Path(project['registry_dir']).resolve()
    registry = Path(owner.get('registry') or '')
    if not registry.is_absolute():
        registry = Path(project['checkout']) / registry
    if registry.parent.resolve() != directory or registry.suffix != '.md':
        registry = None
    status = Path(notes).expanduser() / 'Estado.md' if notes else None
    state = [owner.get(k) for k in ('session_id', 'phase', 'round', 'state')]
    files = [_source(registry), _source(status)]
    scope = _digest([project['key'], str(status)])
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
            headings = _prefix(status, 4096)
        except OSError:
            return '\n'.join(lines + ['Estado.md no disponible.'])[:LIMIT]
        title = next((line[3:] for line in headings if re.match(r'^## \d{4}-\d\d-\d\d\b', line)), '')
        if title:
            lines.append('Estado.md · ' + title[:120])
    result = '\n'.join(lines)[:LIMIT]
    if files != [_source(registry), _source(status)]:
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
