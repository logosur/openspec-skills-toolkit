"""The non-hook keys of settings.json: a toolkit base layer plus the override's own `settings.json`.

Both files have the same shape: `{"defaults": {...}, "managed": {...}}`.

- `defaults`: a key is written only when the live file does not have it; a key that is there is never touched, so
  a machine that tuned its own value keeps it. Objects merge key by key (a missing leaf is added, a present one is kept).
- `managed`: the override says "this value is mine": it is written even over a different live value (objects
  merge key by key, any other value is replaced). Keep it for what must be the same on every machine.

Layers are applied in this order, the later one winning on the same key: toolkit bases of the installed modules,
then the override. A key that is both a default and managed is managed. `hooks` never goes through here: hook
fragments have their own merge (settings_merge). Every change is recorded with the value it replaced, so `uninstall`
removes only what install added and puts back what it replaced, and leaves a value the user changed after install.
Values are never printed: only key paths are.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path

from .settings_merge import SettingsError

LAYER_KEYS = ('defaults', 'managed')
ABSENT = {'absent': True}


class LayerError(SettingsError):
    pass


@dataclass
class Change:
    path: list[str]
    op: str            # add (key was absent) | set (managed value replaced a different one)
    before: dict       # {'absent': True} or {'value': <the live value that was replaced>}
    after: object

    def label(self) -> str:
        return '.'.join(self.path)

    def record(self) -> dict:
        return {'path': list(self.path), 'op': self.op, 'before': self.before, 'after': self.after}


def load_layer(path: Path) -> dict:
    """A layer file as {'defaults': {...}, 'managed': {...}}; a missing file is an empty layer."""
    if not path.is_file():
        return {'defaults': {}, 'managed': {}}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise LayerError(f'{path} is not valid JSON ({exc}); nothing was written') from exc
    if not isinstance(data, dict):
        raise LayerError(f'{path} is not a JSON object; nothing was written')
    extra = sorted(set(data) - set(LAYER_KEYS))
    if extra:
        raise LayerError(f'{path}: unknown top-level key(s) {", ".join(extra)}; use only "defaults" and "managed"')
    out = {}
    for key in LAYER_KEYS:
        section = data.get(key, {})
        if not isinstance(section, dict):
            raise LayerError(f'{path}: "{key}" must be a JSON object')
        if 'hooks' in section:
            raise LayerError(f'{path}: "hooks" cannot be set here; hook fragments are merged separately')
        out[key] = section
    return out


def deep_merge(base: dict, top: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in top.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def combine(layers: list[dict]) -> dict:
    """Layers in order (later wins) into one {'defaults', 'managed'}."""
    out = {'defaults': {}, 'managed': {}}
    for layer in layers:
        for key in LAYER_KEYS:
            out[key] = deep_merge(out[key], layer.get(key) or {})
    return out


def _defaults(live: dict, spec: dict, path: list[str], out: list[Change]) -> None:
    for key, value in spec.items():
        if key not in live:
            out.append(Change(path + [key], 'add', dict(ABSENT), copy.deepcopy(value)))
        elif isinstance(value, dict) and isinstance(live[key], dict):
            _defaults(live[key], value, path + [key], out)


def _managed(live: dict, spec: dict, path: list[str], out: list[Change]) -> None:
    for key, value in spec.items():
        if key not in live:
            out.append(Change(path + [key], 'add', dict(ABSENT), copy.deepcopy(value)))
        elif isinstance(value, dict) and isinstance(live[key], dict):
            _managed(live[key], value, path + [key], out)
        elif live[key] != value:
            out.append(Change(path + [key], 'set', {'value': copy.deepcopy(live[key])}, copy.deepcopy(value)))


def plan(live: dict, combined: dict) -> list[Change]:
    """What to write into LIVE: managed first (it also wins a key that is both), then the defaults that are still absent."""
    changes: list[Change] = []
    _managed(live, combined['managed'], [], changes)
    trial = copy.deepcopy(live)
    apply(trial, changes)
    defaults: list[Change] = []
    _defaults(trial, combined['defaults'], [], defaults)
    return changes + defaults


def _parent(settings: dict, path: list[str], create: bool = False) -> dict | None:
    node = settings
    for key in path[:-1]:
        nxt = node.get(key)
        if not isinstance(nxt, dict):
            if not create:
                return None
            nxt = node[key] = {}
        node = nxt
    return node


def apply(settings: dict, changes: list[Change]) -> dict:
    for ch in changes:
        _parent(settings, ch.path, create=True)[ch.path[-1]] = copy.deepcopy(ch.after)
    return settings


def merge_records(previous: list[dict], changes: list[Change]) -> list[dict]:
    """The manifest list after this install: a path touched again keeps the first `before` (what was there before the
    toolkit) and takes the new `after`."""
    out = [dict(r) for r in previous]
    index = {tuple(r['path']): i for i, r in enumerate(out)}
    for ch in changes:
        rec = ch.record()
        i = index.get(tuple(ch.path))
        if i is None:
            index[tuple(ch.path)] = len(out)
            out.append(rec)
        else:
            out[i] = {**rec, 'before': out[i]['before'], 'op': out[i]['op']}
    return out


def revert(settings: dict, records: list[dict]) -> tuple[dict, list[str]]:
    """Undo RECORDS, last first. A value that is no longer the one install wrote is kept and reported."""
    report: list[str] = []
    for rec in reversed(records):
        path = list(rec['path'])
        label = '.'.join(path)
        parent = _parent(settings, path)
        if parent is None or path[-1] not in parent:
            report.append(f'gone      settings.json {label}')
            continue
        if parent[path[-1]] != rec['after']:
            report.append(f'kept      settings.json {label} (changed after install)')
            continue
        if rec['before'].get('absent'):
            del parent[path[-1]]
            report.append(f'remove    settings.json {label}')
        else:
            parent[path[-1]] = copy.deepcopy(rec['before']['value'])
            report.append(f'restore   settings.json {label}')
    return settings, report
