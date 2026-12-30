"""Build the desired state (files, configs, hooks) and the actions that reach it."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import config as config_mod
from . import settings_layer, settings_merge
from .modules import Module
from .overlay import Override
from .paths import CONFIG_REL, MANIFEST_REL

BLOCK_BEGIN = '<!-- claude-toolkit:begin (managed block, edit through the toolkit or its override) -->'
BLOCK_END = '<!-- claude-toolkit:end -->'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Desired:
    dest: str
    content: bytes
    mode: int
    source: str           # toolkit | toolkit+append | override | override-extra | config
    module: str
    merge: str = 'replace'
    src_path: str = ''


@dataclass
class Action:
    kind: str             # create | update | chmod | unchanged | remove | keep-edited | purge | forget
    dest: str
    desired: Desired | None = None
    backup: bool = False
    edited: bool = False  # update of a file the toolkit wrote and someone changed since: install refuses by default
    keys: tuple = ()      # forget: the keys to take out of the override file at `dest`


@dataclass
class Plan:
    target: Path
    modules: list[str]
    desired: dict[str, Desired]
    actions: list[Action]
    hook_records: list[dict]
    hooks_to_add: list[dict]
    previous: dict
    configs: dict[str, dict] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    settings_changes: list[settings_layer.Change] = field(default_factory=list)   # non-hook keys of settings.json
    warnings: list[str] = field(default_factory=list)
    hook_result: dict = field(default_factory=dict)   # settings_merge.reconcile: add, retarget, drop, dedupe, warn
    on_removal: dict = field(default_factory=dict)    # module -> what leaves with it, kept in the manifest

    def hooks_changed(self) -> int:
        r = self.hook_result
        return len(r.get('retarget', [])) + len(r.get('drop', [])) + len(r.get('dedupe', []))

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for a in self.actions:
            out[a.kind] = out.get(a.kind, 0) + 1
        out['hooks-add'] = len(self.hooks_to_add)
        if self.hooks_changed():
            out['hooks-update'] = self.hooks_changed()
        out['settings-keys'] = len(self.settings_changes)
        return out

    def changes(self) -> bool:
        return any(a.kind in ('create', 'update', 'chmod', 'remove', 'purge', 'forget') for a in self.actions) or bool(self.hooks_to_add) or bool(self.hooks_changed()) or bool(self.settings_changes)

    def edited(self) -> list[str]:
        return [a.dest for a in self.actions if a.edited]


def read_manifest(target: Path) -> dict:
    path = target / MANIFEST_REL
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))


def block_merge(existing: bytes | None, block: bytes) -> bytes:
    body = block.decode('utf-8').rstrip('\n')
    managed = f'{BLOCK_BEGIN}\n{body}\n{BLOCK_END}\n'
    if existing is None:
        return managed.encode('utf-8')
    text = existing.decode('utf-8')
    if BLOCK_BEGIN in text and BLOCK_END in text:
        head, rest = text.split(BLOCK_BEGIN, 1)
        _, tail = rest.split(BLOCK_END, 1)
        return (head + managed.rstrip('\n') + tail).encode('utf-8')
    sep = '' if text.endswith('\n\n') else ('\n' if text.endswith('\n') else '\n\n')
    return (text + sep + managed).encode('utf-8')


def block_strip(content: bytes) -> bytes:
    text = content.decode('utf-8')
    if BLOCK_BEGIN not in text:
        return content
    head, rest = text.split(BLOCK_BEGIN, 1)
    _, tail = rest.split(BLOCK_END, 1)
    return (head.rstrip('\n') + ('\n' if head.strip() else '') + tail.lstrip('\n')).encode('utf-8')


def desired_files(mods: list[Module], ov: Override) -> tuple[dict[str, Desired], dict[str, dict]]:
    out: dict[str, Desired] = {}
    for mod in mods:
        for f in mod.files:
            if ov.removed(f.dest):
                continue
            data = f.src.read_bytes()
            source, merge = 'toolkit', f.merge
            if f.dest in ov.files:
                data, source, merge = ov.files[f.dest].read_bytes(), 'override', 'replace'
            elif f.dest in ov.appends:
                extra = ov.appends[f.dest].read_bytes()
                data = data.rstrip(b'\n') + b'\n\n' + extra
                source = 'toolkit+append'
            out[f.dest] = Desired(f.dest, data, f.mode, source, mod.name, merge, str(f.src))
    for dest, path in ov.files.items():
        if dest not in out and not ov.removed(dest):
            mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
            out[dest] = Desired(dest, path.read_bytes(), mode, 'override-extra', 'override', 'replace', str(path))
    pieces = [p for m in mods for p in m.config]
    configs = config_mod.resolve(pieces, ov.configs)
    for piece, values in configs.items():
        dest = f'{CONFIG_REL}/{piece}.json'
        out[dest] = Desired(dest, config_mod.render(values), 0o644, 'config', 'config')
    return out, configs


def hook_records(mods: list[Module], ov: Override, target: Path) -> list[dict]:
    records = []
    for frag_path in [h for m in mods for h in m.hooks] + list(ov.hooks):
        fragment = json.loads(frag_path.read_text(encoding='utf-8'))
        for rec in settings_merge.fragment_entries(fragment, target):
            cmd = settings_merge.normalise(rec['hook']['command'])
            if any(ov.removed(r) and r.rstrip('/') in cmd for r in ov.remove):
                continue
            rec['fragment'] = frag_path.name
            rec['source'] = 'override' if frag_path in ov.hooks else 'toolkit'
            records.append(rec)
    return records


def _leaving(target: Path, previous: dict, mods: list[Module], ov: Override) -> tuple[Override, list[Action]]:
    """What leaves with the modules that were installed and no longer are: their records, and the keys they wrote in the
    override, which is read without them from here on."""
    names = {m.name for m in mods}
    actions, configs = [], dict(ov.configs)
    for module, rule in sorted(previous.get('on_removal', {}).items()):
        if module in names:
            continue
        actions += [Action('purge', dest) for dest in rule.get('delete', []) if (target / dest).exists()]
        for piece, keys in rule.get('forget', {}).items():
            written = [key for key in keys if key in configs.get(piece, {})]
            if not written:
                continue
            kept = {key: value for key, value in configs.pop(piece).items() if key not in written}
            if kept:
                configs[piece] = kept
            actions.append(Action('forget', str(ov.root / 'config' / f'{piece}.json'), keys=tuple(written)))
    return (replace(ov, configs=configs) if actions else ov), actions


def build(target: Path, mods: list[Module], ov: Override) -> Plan:
    previous = read_manifest(target)
    ov, leaving = _leaving(target, previous, mods, ov)
    desired, configs = desired_files(mods, ov)
    prev_files = previous.get('files', {})
    actions: list[Action] = []
    for dest, d in sorted(desired.items()):
        path = target / dest
        current = path.read_bytes() if path.is_file() else None
        if d.merge == 'block':
            d.content = block_merge(current, d.content)
        if current is None:
            actions.append(Action('create', dest, d))
        elif current == d.content and (path.stat().st_mode & 0o777) == d.mode:
            actions.append(Action('unchanged', dest, d))
        elif current == d.content:
            # same bytes, other permission bits: fix the mode only. Rewriting would bump the mtime, and running
            # sessions read a newer mtime as a changed skill or hook.
            actions.append(Action('chmod', dest, d))
        else:
            ours = dest in prev_files and sha(current) == prev_files[dest]['sha256']
            # Written by an earlier install and changed in place since: replacing it would lose that edit, and
            # `originals` only keeps what was there before the first install. A block-merged file keeps everything
            # outside its markers, so only the block itself (the toolkit's zone) is replaced there.
            edited = dest in prev_files and not ours and d.merge != 'block'
            needs_backup = edited or (not ours and dest not in previous.get('originals', {}))
            actions.append(Action('update', dest, d, backup=needs_backup, edited=edited))
    for dest, info in sorted(prev_files.items()):
        if dest in desired:
            continue
        path = target / dest
        if path.is_file() and sha(path.read_bytes()) != info['sha256']:
            actions.append(Action('keep-edited', dest))
        else:
            actions.append(Action('remove', dest))
    records = hook_records(mods, ov, target)
    settings = settings_merge.read(target / 'settings.json')
    hook_result = settings_merge.preview(settings, records)
    to_add = hook_result['add']
    # a module left out: the entries the installer added for its hooks go with their files
    hook_result['gone'] = settings_merge.orphaned(settings, previous.get('hooks_added', []),
                                                  [target / a.dest for a in actions if a.kind == 'remove'])
    hook_result['drop'] = hook_result['drop'] + hook_result['gone']
    layers = [settings_layer.load_layer(path) for m in mods for path in m.settings] + [ov.settings]
    settings_changes = settings_layer.plan(settings, settings_layer.combine(layers))
    notes = [n for m in mods for n in m.notes]
    return Plan(target, [m.name for m in mods], desired, actions + leaving, records, to_add, previous, configs, notes,
                settings_changes, list(ov.warnings), hook_result, {m.name: m.on_removal for m in mods if m.on_removal})
