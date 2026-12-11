#!/usr/bin/env python3
"""Which workflows of a repository run on their own: the triggers of `.github/workflows/*.yml|*.yaml`.

One reader for everything that enforces the `actions_manual_only` option of the config piece `supervision`:
`supervisor-lock workflows`, its `beat`, `wait` and Stop-hook signals, and the PreToolUse hook `actions-trigger-gate`.
Standard library only (the installed toolkit does not require PyYAML).

A workflow is automatic when its `on` lists a trigger other than `workflow_dispatch` and `workflow_call`. A project keeps one
automatic workflow when its supervisor declares it, with a real reason, in the project's own override
(`actions_auto_allowed` in `<project>/.claude/toolkit-override/supervision.json`, a `grant-each` key) AND the machine's
owner approved that entry (`project-override approve`, only on his order). An entry the project already declared when
approval became necessary keeps working (the baseline of `project_override`); a new or changed one is PENDING until he
approves it, and its workflow stays AUTO meanwhile. An entry without a real reason is a problem and never in force.

`triggers(text)` reads only the top-level `on` key, tolerantly, without loading YAML: a bare scalar, a flow or block
list, a flow or block mapping, a quoted key, comments, `---`, CRLF. It returns the names in order, or None when the
file has no readable `on` (no key, empty, an alias or a block scalar): a caller must not claim anything about it.
"""
from __future__ import annotations

import hashlib
import os
import re
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
try:
    import project_override as _po
except ImportError:  # a copy without the library: a project then declares nothing about itself
    _po = None

MANUAL = ('workflow_dispatch', 'workflow_call')
WORKFLOWS_DIR = os.path.join('.github', 'workflows')
SUFFIXES = ('.yml', '.yaml')
MAX_BYTES = 1 << 20

_ON_KEY = re.compile(r'''^(?:on|On|ON|"on"|'on')\s*:(?:\s+(.*))?$''')
_MAP_KEY = re.compile(r'''^("(?:[^"\\]|\\.)*"|'[^']*'|[^\s:#'"\-\[\]{},&*!|>?%@`][^:]*?)\s*:(?:\s|$)''')


def _strip_comment(line: str) -> str:
    """The line without a trailing ` # comment` (a `#` inside quotes stays)."""
    quote = ''
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ''
        elif ch in '"\'':
            quote = ch
        elif ch == '#' and (i == 0 or line[i - 1] in ' \t'):
            return line[:i].rstrip()
    return line.rstrip()


def _unquote(token: str) -> str:
    token = token.strip()
    if len(token) >= 2 and token[0] == token[-1] and token[0] in '"\'':
        return token[1:-1]
    return token


def _split_top(text: str) -> list[str]:
    """`text` split at the commas that are neither inside quotes nor inside brackets."""
    parts, depth, quote, start = [], 0, '', 0
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = ''
        elif ch in '"\'':
            quote = ch
        elif ch in '[{':
            depth += 1
        elif ch in ']}':
            depth -= 1
        elif ch == ',' and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def _balanced(text: str) -> bool:
    depth, quote = 0, ''
    for ch in text:
        if quote:
            if ch == quote:
                quote = ''
        elif ch in '"\'':
            quote = ch
        elif ch in '[{':
            depth += 1
        elif ch in ']}':
            depth -= 1
    return depth <= 0


def _flow(text: str) -> list[str] | None:
    """The names of a flow list `[a, b]` or the keys of a flow mapping `{a: {...}, b: }`."""
    text = text.strip()
    if text.startswith('[') and text.endswith(']'):
        return [_unquote(p) for p in _split_top(text[1:-1])]
    if text.startswith('{') and text.endswith('}'):
        keys = []
        for part in _split_top(text[1:-1]):
            quote, cut = '', len(part)
            for i, ch in enumerate(part):
                if quote:
                    if ch == quote:
                        quote = ''
                elif ch in '"\'':
                    quote = ch
                elif ch == ':':
                    cut = i
                    break
            keys.append(_unquote(part[:cut]))
        return keys
    return None


def _content_lines(text: str) -> list[tuple[int, str]]:
    """(indent, content) of the non-blank lines of the first YAML document, comments removed."""
    out = []
    for raw in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        if raw.startswith('---') and (len(raw) == 3 or raw[3] in ' \t'):
            if out:
                break
            continue
        if raw.startswith('...') and len(raw.rstrip()) == 3:
            break
        line = _strip_comment(raw.replace('\t', ' '))
        if not line.strip():
            continue
        out.append((len(line) - len(line.lstrip(' ')), line.strip()))
    return out


def triggers(text: str) -> list[str] | None:
    """The trigger names of a workflow file's top-level `on`, in order and without repeats; None when unreadable."""
    lines = _content_lines(text)
    for index, (indent, content) in enumerate(lines):
        if indent != 0:
            continue
        found = _ON_KEY.match(content)
        if not found:
            continue
        rest = (found.group(1) or '').strip()
        names = _value(lines, index + 1, rest)
        if not names:
            return None
        return list(dict.fromkeys(n for n in names if n))
    return None


def _value(lines, start: int, rest: str) -> list[str] | None:
    if rest:
        if rest[0] in '[{':
            joined, i = rest, start
            while not _balanced(joined) and i < len(lines):
                joined += ' ' + lines[i][1]
                i += 1
            return _flow(joined)
        if rest[0] in '&*!|>':
            return None
        return [_unquote(rest)]
    block = []
    for indent, content in lines[start:]:
        if indent == 0 and not content.startswith('-'):
            break
        block.append((indent, content))
    if not block:
        return None
    base = block[0][0]
    names = []
    if block[0][1].startswith('-'):
        for indent, content in block:
            if indent == base and content.startswith('-'):
                item = content[1:].strip()
                key = _MAP_KEY.match(item)
                names.append(_unquote(key.group(1)) if key else _unquote(item))
        return names
    for indent, content in block:
        if indent == base:
            key = _MAP_KEY.match(content)
            if key:
                names.append(_unquote(key.group(1)))
    return names


def automatic(names) -> list[str]:
    """The triggers in `names` that start a run with nobody asking."""
    return [n for n in names or [] if n not in MANUAL]


# ---------------------------------------------------------------- repositories

def is_workflow_path(path: str) -> bool:
    """True for `<anything>/.github/workflows/<file>.yml|.yaml` (a direct child of the folder)."""
    folder, _, name = str(path or '').replace(os.sep, '/').rpartition('/')
    return name.endswith(SUFFIXES) and (folder == WORKFLOWS_DIR.replace(os.sep, '/')
                                        or folder.endswith('/' + WORKFLOWS_DIR.replace(os.sep, '/')))


def workflow_files(root: str) -> list[str]:
    """The workflow files of one checkout, sorted (regular files only)."""
    folder = os.path.join(root, WORKFLOWS_DIR)
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
            if n.endswith(SUFFIXES) and os.path.isfile(os.path.join(folder, n))]


def roots_of(project: dict) -> list[str]:
    """The checkouts whose workflows belong to a project (`supervisor-lock project`): its checkout, and for a workspace
    (a folder that groups repositories) each repository directly inside it."""
    checkout = project.get('checkout')
    if not checkout:
        return []
    roots = [checkout]
    if project.get('kind') == 'workspace':
        try:
            for entry in sorted(os.scandir(checkout), key=lambda e: e.name):
                if entry.is_dir() and os.path.exists(os.path.join(entry.path, '.git')):
                    roots.append(entry.path)
        except OSError:
            pass
    return list(dict.fromkeys(roots))


def exempt(path: str, prefixes) -> bool:
    """True when `path` is one of the folders in `prefixes` or inside one (absolute directories of the config)."""
    if not path or not prefixes:
        return False
    here = os.path.realpath(os.path.expanduser(path))
    for prefix in prefixes:
        if not isinstance(prefix, str) or not prefix.strip() or not os.path.isabs(os.path.expanduser(prefix)):
            continue
        base = os.path.realpath(os.path.expanduser(prefix)).rstrip('/')
        if base and (here == base or here.startswith(base + '/')):
            return True
    return False


def declared(cwd: str):
    """({workflow file name: why} in force, [pending entry], note) for the project at `cwd`.

    In force: the entries the machine's owner approved, and those of the project's baseline (`project_override`). Pending:
    the other well formed entries, which wait for his approval. An entry the library rejects (no real reason, a path
    instead of a file name) voids only itself and the note names it. Never raises."""
    try:
        if _po is None:
            return {}, [], None
        state = _po.entries_state('supervision', 'actions_auto_allowed', cwd)
        if state is None:
            return {}, [], None
        mine = state['problems']
        note = (f'{state["path"]}: actions_auto_allowed is not in force for some entries ({"; ".join(mine)}): the '
                f'workflows they name stay AUTO until the supervisor writes a real reason') if mine else None
        allowed = {item['workflow']: item['why'] for item, _source in state['in_force']}
        pending = [dict(item, file=state['path']) for item in state['pending'] if item['workflow'] not in allowed]
        return allowed, pending, note
    except Exception:
        return {}, [], None


def allow_list(cwd: str):
    """({workflow file name: why} in force, note) for the project at `cwd` (see `declared`). Never raises."""
    allowed, _pending, note = declared(cwd)
    return allowed, note


def scan(roots, exempt_paths=()) -> dict:
    """{'auto': [{path, triggers[, pending]}], 'allowed': [{path, triggers, why}], 'pending': [{workflow, why, path,
    file}], 'notes': [..]} for the checkouts `roots`.

    `triggers` are the automatic ones. `pending` lists every declared entry that waits for the owner's approval, whether
    or not its workflow exists or starts on its own (`path` is where the workflow would be); an AUTO workflow whose
    declaration is pending carries `pending` (its reason). A root inside `exempt_paths` is skipped. A file with no
    readable `on` is a note, never an AUTO. Each root reads its own declaration."""
    auto, allowed, pending, notes = [], [], [], []
    for root in roots:
        if exempt(root, exempt_paths):
            continue
        files = workflow_files(root)
        allow, waiting, problems = declared(root)
        for item in waiting:
            pending.append({'workflow': item['workflow'], 'why': item['why'], 'file': item['file'],
                            'path': os.path.join(root, WORKFLOWS_DIR, item['workflow'])})
        asked = {item['workflow']: item['why'] for item in waiting}
        offending = False
        for path in files:
            try:
                with open(path, encoding='utf-8', errors='replace') as handle:
                    text = handle.read(MAX_BYTES)
            except OSError:
                continue
            names = triggers(text)
            if names is None:
                notes.append(f'{path}: no readable `on:` trigger, not checked')
                continue
            found = automatic(names)
            if not found:
                continue
            name = os.path.basename(path)
            why = allow.get(name)
            if why is not None:
                allowed.append({'path': path, 'triggers': found, 'why': why})
            else:
                row = {'path': path, 'triggers': found}
                if name in asked:
                    row['pending'] = asked[name]
                auto.append(row)
                offending = True
        if problems and offending:
            notes.append(problems)
    return {'auto': auto, 'allowed': allowed, 'pending': pending, 'notes': notes}


def digest(auto) -> str:
    """A short hash of a set of offending workflows (their paths and automatic triggers), '' for none."""
    rows = sorted(f'{row["path"]}:{",".join(row["triggers"])}' for row in auto or [])
    return hashlib.sha1('\n'.join(rows).encode()).hexdigest()[:12] if rows else ''


def lines(result: dict) -> list[str]:
    """The `AUTO`, `ALLOWED` and `PENDING` lines of a scan, in file order."""
    out = [f'AUTO {row["path"]} {",".join(row["triggers"])}' for row in result['auto']]
    out += [f'ALLOWED {row["path"]} {",".join(row["triggers"])} — {row["why"]}' for row in result['allowed']]
    out += [f'PENDING {row["path"]} — {row["why"]} (declared; waits for the owner\'s approval)'
            for row in result.get('pending') or []]
    return out
