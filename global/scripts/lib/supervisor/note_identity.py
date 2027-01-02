"""Resolve a single configured vault folder. Identical names alone never establish identity."""
import json
from pathlib import Path


def directory(root, checkout, aliases):
    base = Path(root).expanduser()
    name = aliases.get(str(checkout), Path(checkout).name) if isinstance(aliases, dict) else Path(checkout).name
    if not base.is_absolute() or not isinstance(name, str) or not name or name in ('.', '..') or Path(name).name != name:
        return None
    folder = base / name
    return None if folder.is_symlink() else folder


def matches(lines, checkout, pinned=None):
    if not lines or lines[0] != '---' or '---' not in lines[1:]:
        return False
    header = lines[1:lines.index('---', 1)]
    if f'repositorio: {checkout}' in header:
        return True
    if isinstance(pinned, str) and pinned.startswith('https://') and f'repositorio: {pinned}' in header:
        return True
    for line in header:
        if line.startswith('rutas:'):
            try:
                paths = json.loads(line.partition(':')[2])
            except ValueError:
                continue
            if isinstance(paths, list) and str(checkout) in paths:
                return True
    return False
