"""Execute a plan (install) or undo the last install (uninstall)."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import SCHEMA, settings_layer, settings_merge
from .paths import BACKUPS_REL, MANIFEST_REL
from .plan import Plan, block_strip, read_manifest, sha

PREEXISTING = '@preexisting'


def write_atomic(path: Path, data: bytes, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(data)
        if mode is not None:
            os.chmod(tmp, mode)
        elif path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _backup_dir(target: Path, stamp: str) -> Path:
    # two installs in the same second must not share a folder: the second copy would replace the first
    base = target / BACKUPS_REL / f'toolkit-{stamp}'
    path, n = base, 1
    while path.exists():
        n += 1
        path = base.with_name(f'{base.name}-{n}')
    return path


def _lib_first(action) -> int:
    """0 for a create or update whose destination has a `lib` directory in its path, else 1. Sorting by it is stable, so
    each group keeps the plan's order (and the removals, which the plan puts last, stay last). The files under `lib` are
    the modules the scripts import: written first, a script started during the install never meets a new script over old
    modules. (The exec bit cannot tell a module from a program: some modules are installed 0755.)"""
    return 0 if action.kind in ('create', 'update') and 'lib' in Path(action.dest).parts[:-1] else 1


def install(plan: Plan, toolkit_version: str) -> dict:
    target = plan.target
    stamp = time.strftime('%Y%m%d-%H%M%S')
    previous = plan.previous
    originals: dict[str, str | None] = dict(previous.get('originals', {}))
    backup_dir = _backup_dir(target, stamp)
    for action in sorted(plan.actions, key=_lib_first):
        dest, path = action.dest, target / action.dest
        if action.kind == 'create':
            originals.setdefault(dest, None)
            write_atomic(path, action.desired.content, action.desired.mode)
        elif action.kind == 'update':
            if action.backup:
                bpath = backup_dir / dest
                bpath.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, bpath)
                # first backup only: uninstall restores what was there before the toolkit, not a later edit
                originals.setdefault(dest, str(bpath.relative_to(target)))
            write_atomic(path, action.desired.content, action.desired.mode)
        elif action.kind == 'chmod':
            # the content was already there before the toolkit: uninstall leaves it (and its new mode)
            originals.setdefault(dest, PREEXISTING)
            os.chmod(path, action.desired.mode)
        elif action.kind == 'unchanged':
            # identical content was already there before the toolkit: uninstall must leave it
            originals.setdefault(dest, PREEXISTING)
        elif action.kind == 'remove':
            if path.is_file():
                path.unlink()
                # a module left out leaves no folder of its own behind, as uninstall does
                for cache in _compiled_caches(path):
                    cache.unlink()
                _prune_empty(path.parent / '__pycache__', target)
                _prune_empty(path.parent, target)
    settings_path = target / 'settings.json'
    hooks_added = list(previous.get('hooks_added', []))
    if plan.hooks_to_add or plan.hooks_changed() or plan.settings_changes:
        settings = settings_merge.read(settings_path)
        if settings_path.exists() and 'settings.json' not in originals:
            bpath = backup_dir / 'settings.json'
            bpath.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(settings_path, bpath)
            originals['settings.json'] = str(bpath.relative_to(target))
        elif not settings_path.exists():
            originals.setdefault('settings.json', None)
        changed = settings_merge.reconcile(settings, plan.hook_records)
        gone = plan.hook_result.get('gone', [])
        if gone:
            settings, _ = settings_merge.remove(settings, [(event, matcher, cmd) for event, cmd, matcher in gone])
            changed['drop'] += gone
        hooks_added = settings_merge.keys_after(hooks_added, changed)
        settings_layer.apply(settings, plan.settings_changes)
        write_atomic(settings_path, settings_merge.dumps(settings), 0o600 if not settings_path.exists() else None)
    # after the hooks are gone, so that nothing of the module writes its records again
    for action in plan.actions:
        if action.kind == 'purge':
            _delete(target / action.dest, target)
        elif action.kind == 'forget':
            _forget(Path(action.dest), action.keys)
    manifest = {
        'schema': SCHEMA,
        'toolkit_version': toolkit_version,
        'installed_at': stamp,
        'modules': plan.modules,
        'files': {a.dest: {'sha256': sha(a.desired.content), 'source': a.desired.source,
                           'module': a.desired.module, 'merge': a.desired.merge}
                  for a in plan.actions if a.desired is not None},
        'hooks_added': hooks_added,
        'settings_added': settings_layer.merge_records(previous.get('settings_added', []), plan.settings_changes),
        'originals': originals,
        'on_removal': plan.on_removal,
    }
    write_atomic(target / MANIFEST_REL, (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode())
    if any(action.kind in ('purge', 'forget') for action in plan.actions):   # something of theirs went: it is said
        _note_removed(target, set(previous.get('modules') or []) - set(plan.modules))
    return manifest


def _note_removed(target: Path, gone: set) -> None:
    """Leave word of the modules that this install took out, for the supervision to tell once (lib/supervisor/removed)."""
    if not gone:
        return
    path = target / 'state' / 'toolkit-removed.json'
    try:
        notes = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        notes = []
    notes = notes if isinstance(notes, list) else []
    notes.append({'at': time.time(), 'modules': sorted(gone)})
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, (json.dumps(notes[-20:]) + '\n').encode())


def _delete(path: Path, target: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    elif path.exists() or path.is_symlink():
        path.unlink()
    _prune_empty(path.parent, target)


def _forget(path: Path, keys: tuple) -> None:
    """Take out of an override file the keys a module wrote there itself; a file with nothing else in it goes."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return
    kept = {key: value for key, value in data.items() if key not in keys}
    if kept:
        write_atomic(path, (json.dumps(kept, indent=2, ensure_ascii=False) + '\n').encode())
    else:
        path.unlink()


def uninstall(target: Path, dry_run: bool = False, override_root: Path | None = None) -> list[str]:
    """Undo the install recorded in the manifest. Returns report lines."""
    manifest = read_manifest(target)
    if not manifest:
        return ['nothing to uninstall: no toolkit manifest in ' + str(target)]
    from . import services      # the units `services` wrote are undone first: their pieces are still installed
    report: list[str] = services.undo(target, dry_run)
    originals = manifest.get('originals', {})
    for dest, info in sorted(manifest.get('files', {}).items()):
        path = target / dest
        if not path.is_file():
            report.append(f'gone      {dest}')
            continue
        current = path.read_bytes()
        if sha(current) != info['sha256']:
            report.append(f'kept      {dest} (edited after install)')
            continue
        orig = originals.get(dest)
        if orig == PREEXISTING:
            report.append(f'kept      {dest} (was already there, identical)')
            continue
        if info.get('merge') == 'block' and orig is None:
            stripped = block_strip(current)
            report.append(f'unblock   {dest}')
            if not dry_run:
                if stripped.strip():
                    write_atomic(path, stripped)
                else:
                    path.unlink()
            continue
        if orig:
            report.append(f'restore   {dest}')
            if not dry_run:
                write_atomic(path, (target / orig).read_bytes())
        else:
            report.append(f'remove    {dest}')
            if not dry_run:
                path.unlink()
                for cache in _compiled_caches(path):
                    cache.unlink()
                _prune_empty(path.parent / '__pycache__', target)
                _prune_empty(path.parent, target)
    keys = [tuple(k) for k in manifest.get('hooks_added', [])]
    rules = [rule for _, rule in sorted(manifest.get('on_removal', {}).items())]
    records = manifest.get('settings_added', [])
    settings_path = target / 'settings.json'
    if (keys or records) and settings_path.exists():
        settings = settings_merge.read(settings_path)
        if keys:
            settings, n = settings_merge.remove(settings, keys)
            report.append(f'hooks     removed {n} of {len(keys)} toolkit entries from settings.json')
        if records:
            settings, lines = settings_layer.revert(settings, records)
            report.extend(lines)
        if not dry_run:
            if not settings and originals.get('settings.json', 'x') is None:
                settings_path.unlink()
            else:
                write_atomic(settings_path, settings_merge.dumps(settings))
    for rule in rules:
        for dest in rule.get('delete', []):
            if (target / dest).exists():
                report.append(f'purge     {dest}')
                if not dry_run:
                    _delete(target / dest, target)
        for piece, forgotten in rule.get('forget', {}).items():
            path = override_root / 'config' / f'{piece}.json' if override_root else None
            if path and path.is_file():
                report.append(f'forget    {path}')
                if not dry_run:
                    _forget(path, tuple(forgotten))
    if not dry_run:
        (target / MANIFEST_REL).unlink()
        _prune_empty((target / MANIFEST_REL).parent, target)
    return report


def _compiled_caches(path: Path) -> list[Path]:
    """The bytecode Python wrote for PATH when a piece imported it, for any interpreter version, named the way
    importlib names it: `__pycache__/x.<tag>.pyc` for `x.py`, `__pycache__/x<tag>.pyc` for a script `x` without a
    suffix loaded as a module. Python made them, not the user: once their source is gone they only keep folders alive."""
    cache_dir = path.parent / '__pycache__'
    if not cache_dir.is_dir():
        return []
    base, dot, rest = path.name.rpartition('.')
    head = re.escape(base or rest) + re.escape(dot)
    pattern = re.compile(head + r'(?:cpython-[0-9]+|pypy[0-9]+)(?:\.opt-[0-9])?\.pyc')
    return [c for c in cache_dir.iterdir() if c.is_file() and pattern.fullmatch(c.name)]


def _prune_empty(directory: Path, stop: Path) -> None:
    while directory != stop and directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()
        directory = directory.parent
