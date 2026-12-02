"""Merge hook fragments into settings.json without touching anything else.

A hook command is identified by (event, normalised command): a leading interpreter (python3/bash/sh) is
ignored and $HOME or the absolute home is written as ~. The matcher is not part of the identity of an entry the
toolkit wrote: when a source changes it, `reconcile` updates the live entry in place instead of adding a second
one. One command may still run under several matchers (a source declares each of them); the override's
declaration wins over the toolkit's for the same (event, command). An entry the toolkit did not write (it is not
in `hooks_added`) is never touched.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

INTERPRETER_RE = re.compile(r'^(?:python3?|bash|sh)\s+')


class SettingsError(Exception):
    pass


def normalise(command: str, home: str | None = None) -> str:
    cmd = INTERPRETER_RE.sub('', command.strip())
    home = home or os.path.expanduser('~')
    cmd = cmd.replace('$HOME/', '~/').replace('${HOME}/', '~/')
    if home and home != '/':
        cmd = cmd.replace(home.rstrip('/') + '/', '~/')
    return cmd


def identities(hooks_block: dict) -> list[tuple[str, str, str]]:
    out = []
    for event, entries in (hooks_block or {}).items():
        for entry in entries or []:
            for hook in entry.get('hooks') or []:
                out.append((event, entry.get('matcher', ''), normalise(hook.get('command', ''))))
    return out


def fragment_entries(fragment: dict, target: Path) -> list[dict]:
    """Flatten a fragment into one record per command, retargeting ~/.claude/ to TARGET."""
    out = []
    default_dir = os.path.expanduser('~/.claude')
    for event, entries in fragment.items():
        for entry in entries or []:
            for hook in entry.get('hooks') or []:
                h = dict(hook)
                if target != Path(default_dir):
                    h['command'] = h['command'].replace('~/.claude/', f'{target}/')
                out.append({'event': event, 'matcher': entry.get('matcher'), 'hook': h,
                            'disabled': bool(entry.get('disabled'))})
    return out


def read(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise SettingsError(f'{path} is not valid JSON ({exc}); nothing was written') from exc
    if not isinstance(data, dict):
        raise SettingsError(f'{path} is not a JSON object; nothing was written')
    return data


def _key(rec: dict) -> tuple[str, str, str]:
    return (rec['event'], rec.get('matcher') or '', normalise(rec['hook']['command']))


def plan_add(settings: dict, records: list[dict]) -> list[dict]:
    """Records not yet present (and not disabled), in order, without duplicates."""
    present = set(identities(settings.get('hooks') or {}))
    disabled = {_key(r) for r in records if r['disabled']}
    out, seen = [], set()
    for rec in records:
        k = _key(rec)
        if rec['disabled'] or k in present or k in seen or k in disabled:
            continue
        seen.add(k)
        out.append(rec)
    return out


def add(settings: dict, records: list[dict]) -> dict:
    hooks = settings.setdefault('hooks', {})
    for rec in records:
        entry = {'hooks': [rec['hook']]}
        if rec.get('matcher') is not None:
            entry = {'matcher': rec['matcher'], **entry}
        hooks.setdefault(rec['event'], []).append(entry)
    return settings


def remove(settings: dict, keys: list[tuple[str, str, str]]) -> tuple[dict, int]:
    """Remove hook commands whose identity is in KEYS; drop entries and events left empty."""
    wanted = set(map(tuple, keys))
    removed = 0
    hooks = settings.get('hooks') or {}
    for event in list(hooks):
        kept_entries = []
        for entry in hooks[event] or []:
            kept = []
            for hook in entry.get('hooks') or []:
                if (event, entry.get('matcher', '') or '', normalise(hook.get('command', ''))) in wanted:
                    removed += 1
                else:
                    kept.append(hook)
            if kept:
                kept_entries.append({**entry, 'hooks': kept})
        if kept_entries:
            hooks[event] = kept_entries
        else:
            del hooks[event]
    if 'hooks' in settings and not settings['hooks']:
        del settings['hooks']
    return settings, removed


def dumps(settings: dict) -> bytes:
    return (json.dumps(settings, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def key_of(rec: dict) -> list[str]:
    return list(_key(rec))


def normalise_identity(ident: tuple[str, str, str], home: str) -> tuple[str, str, str]:
    event, matcher, command = ident
    return (event, matcher or '', normalise(command, home))


def _entry_matcher(entry: dict) -> str:
    return entry.get('matcher') or ''


def reconcile(settings: dict, records: list[dict], owned: set[tuple[str, str]]) -> dict:
    """Bring the hooks block to RECORDS, mutating SETTINGS. OWNED is the set of (event, command) the toolkit wrote.

    Returns {'add': [record], 'retarget': [(event, command, old, new)], 'drop': [(event, command, matcher)],
    'dedupe': [(event, command, matcher)], 'warn': [str]}. A group is one (event, normalised command):
      - a group any record of which is `disabled` is left alone;
      - the desired matchers are those of the override's records when it declares the group, else the toolkit's;
      - no live entry: every desired matcher is added;
      - live entries the toolkit did not write: left alone (a warning when a desired matcher is missing);
      - live entries the toolkit wrote: a stale matcher becomes a missing one in place, an exact duplicate or a
        stale one with nothing to become is removed, a missing one is added.
    """
    groups: dict[tuple[str, str], list[dict]] = {}
    for rec in records:
        groups.setdefault((rec['event'], normalise(rec['hook']['command'])), []).append(rec)
    hooks = settings.get('hooks') or {}
    result = {'add': [], 'retarget': [], 'drop': [], 'dedupe': [], 'warn': []}
    for (event, cmd), recs in groups.items():
        if any(r['disabled'] for r in recs):
            continue
        winners = [r for r in recs if r.get('source') == 'override'] or recs
        desired: dict[str, dict] = {}
        for r in winners:
            desired.setdefault(r.get('matcher') or '', r)
        live = [(entry, hook) for entry in hooks.get(event) or [] for hook in entry.get('hooks') or []
                if normalise(hook.get('command', '')) == cmd]
        if not live:
            result['add'].extend(desired.values())
            continue
        if (event, cmd) not in owned:
            missing = [m or '*' for m in desired if m not in {_entry_matcher(e) for e, _ in live}]
            if missing:
                result['warn'].append(f'hook {cmd} ({event}) is in settings.json by hand without matcher '
                                      f'{", ".join(missing)}; left as it is (remove the entry to let the toolkit own it)')
            continue
        seen: set[str] = set()
        stale, duplicate = [], []
        for entry, hook in live:
            m = _entry_matcher(entry)
            if m in desired and m not in seen:
                seen.add(m)
            elif m in desired:
                duplicate.append((entry, hook))
            else:
                stale.append((entry, hook))
        missing_matchers = [m for m in desired if m not in seen]
        for entry, hook in duplicate:
            _drop(hooks, event, entry, hook)
            result['dedupe'].append((event, cmd, _entry_matcher(entry)))
        for entry, hook in stale:
            old = _entry_matcher(entry)
            if missing_matchers:
                new = missing_matchers.pop(0)
                _retarget(hooks, event, entry, hook, new)
                result['retarget'].append((event, cmd, old, new))
            else:
                _drop(hooks, event, entry, hook)
                result['drop'].append((event, cmd, old))
        result['add'].extend(desired[m] for m in missing_matchers)
    if result['add']:
        add(settings, result['add'])
    if 'hooks' in settings and not settings['hooks']:
        del settings['hooks']
    return result


def _drop(hooks: dict, event: str, entry: dict, hook: dict) -> None:
    entry['hooks'] = [h for h in entry['hooks'] if h is not hook]
    if not entry['hooks']:
        hooks[event] = [e for e in hooks[event] if e is not entry]
        if not hooks[event]:
            del hooks[event]


def _retarget(hooks: dict, event: str, entry: dict, hook: dict, matcher: str) -> None:
    if len(entry['hooks']) == 1:
        if matcher:
            entry['matcher'] = matcher
        else:
            entry.pop('matcher', None)
        return
    entry['hooks'] = [h for h in entry['hooks'] if h is not hook]
    new = {'hooks': [hook]}
    if matcher:
        new = {'matcher': matcher, **new}
    entries = hooks[event]
    entries.insert([i for i, e in enumerate(entries) if e is entry][0] + 1, new)


def owned_groups(previous_keys: list) -> set[tuple[str, str]]:
    return {(k[0], normalise(k[2])) for k in previous_keys}


def preview(settings: dict, records: list[dict], owned: set[tuple[str, str]]) -> dict:
    """What `reconcile` would do, without touching SETTINGS."""
    return reconcile(copy.deepcopy(settings), records, owned)


def keys_after(previous_keys: list, result: dict) -> list[list[str]]:
    """The recorded keys after RESULT: retargeted and dropped ones replaced, added ones appended, no duplicates."""
    gone = {(e, m, c) for e, c, m, _ in result['retarget']} | {(e, m, c) for e, c, m in result['drop']}
    out, seen = [], set()
    for k in [list(k) for k in previous_keys] + [key_of(r) for r in result['add']] + \
            [[e, new, c] for e, c, _, new in result['retarget']]:
        t = (k[0], k[1] or '', normalise(k[2]))
        if t in seen or (t in gone and k in [list(x) for x in previous_keys]):
            continue
        seen.add(t)
        out.append(k)
    return out
