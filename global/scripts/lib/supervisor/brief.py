"""One bounded hand-off per supervision scope. The registry remains authoritative."""
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from . import lock, note_identity, projects, settings, summary_fields, summary_missions, util

VERSION = 4
LIMIT = 1200
FIELDS = summary_fields.FIELDS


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
    return summary_fields.summary(_prefix(path, 16384))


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
    directory = note_identity.directory(root, project['checkout'], settings.CONFIG.get('brief_notes_aliases'))
    if directory is None:
        return None, None
    return directory / 'Estado.md', directory / 'README.md'


def _matches(readme, checkout):
    pins = settings.CONFIG.get('brief_notes_repositories')
    pin = pins.get(str(checkout)) if isinstance(pins, dict) else None
    return note_identity.matches(_prefix(readme, 4096), checkout, pin)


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


def _delta(text, since):
    if since and text.startswith(since + ' · '):
        return f'{since} sin cambios en el resumen'
    return text


def render(project, owner, notes=None, since=None):
    """Return a versioned summary. No vault discovery, transcript reads or calls to an agent."""
    registry = _registry(project, owner)
    status, readme = _notes(project, notes)
    state = [owner.get(k) for k in ('session_id', 'phase', 'round', 'state')]
    recent = summary_missions.recent(util.home(), project, owner)
    files = [_source(path) for path in (registry, status, readme, *recent)]
    scope = _digest([project['key'], str(project['checkout']), str(status), str(readme),
                     settings.CONFIG.get('brief_notes_repositories')])
    token = _digest([VERSION, scope, state, files])
    cache = Path(util.home()) / 'brief' / (scope + '.json')
    saved = util.read_json(cache)
    if isinstance(saved, dict) and saved.get('token') == token and isinstance(saved.get('text'), str):
        return _delta(saved['text'][:LIMIT], since)

    lines = [f'{token} · {project["key"]} · {owner.get("phase") or "-"} / {owner.get("round") or 0}',
             'Contexto orientativo. Verifica cambios y permisos en origen.']
    if files[0]:
        lines.append(registry.name[:96])
        try:
            fields = _summary(registry)
        except OSError:
            return 'Registro no disponible. Comprueba el estado antes de continuar.'
        missing = [name for name in FIELDS if not any(row.startswith(name + ':') for row in fields)]
        if missing and recent:
            details = summary_missions.fields(recent, project['key'])
            fields.extend(f'{name}: {details[name][:98]}' for name in missing if name in details)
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
    # Fingerprint what the recipient sees. Appending history invalidates disk reads,
    # but only a semantic change should make the model ingest the packet again.
    version = _digest([VERSION, scope, state, lines[1:]])
    result = (version + '\n'.join(lines)[len(token):])[:LIMIT]
    if files != [_source(path) for path in (registry, status, readme, *recent)]:
        return 'Registro o nota en edición. Vuelve a comprobar el resumen.'
    try:
        _store(cache, token, result)
    except OSError:
        pass  # a read-only cache must not lose the summary
    return _delta(result, since)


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
