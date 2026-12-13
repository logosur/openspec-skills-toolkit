"""Refresh a project's copy of the OpenSpec catalog from a toolkit commit.

    python3 -m scripts.catalog_copies list [--projects-base DIR] [--depth N] [--ref REF] [--source DIR] [--json]
    python3 -m scripts.catalog_copies plan --target DIR... [--only SLUG]... [--with-new] [--ref REF] [--source DIR] [--json]
    python3 -m scripts.catalog_copies apply --target DIR... [--only SLUG]... [--with-new] [--ref REF] [--source DIR] [--json]

Exit codes:
    0  everything asked was done (held and busy units are reported, not errors)
    1  a target was refused or a file could not be written or read back
    2  wrong usage or unreadable source ref

`--history-ref REF` (repeatable, in the three) also takes as earlier versions those another branch of the toolkit had.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_SOURCE = Path(__file__).resolve().parent.parent
DEFAULT_REF = 'origin/main'
DEFAULT_DEPTH = 3

CATALOG_PATHSPECS = (
    '.claude/commands',
    '.claude/skills',
    '.claude/scripts/openspec-list.sh',
    '.cursor/commands',
    '.cursor/skills',
    '.cursor/rules',
    '.cursor/scripts/openspec-list.sh',
    'docs/openspec',
)

ZERO_OID = '0' * 40

IN_PROGRESS_MARKERS = (
    ('MERGE_HEAD', 'merge in progress'),
    ('REBASE_HEAD', 'rebase in progress'),
    ('rebase-merge', 'rebase in progress'),
    ('rebase-apply', 'rebase in progress'),
    ('CHERRY_PICK_HEAD', 'cherry-pick in progress'),
    ('REVERT_HEAD', 'revert in progress'),
)

SKIP_WALK_DIRS = frozenset({'.git', 'worktrees', 'node_modules', '__pycache__', '.venv', 'venv'})


# ---------------------------------------------------------------------------------------------------------- data types

@dataclass(frozen=True)
class SourceEntry:
    path: str
    blob: str
    executable: bool


@dataclass(frozen=True)
class CatalogSource:
    root: Path
    ref: str
    commit: str
    entries: dict[str, SourceEntry]
    history: dict[str, frozenset[str]]


@dataclass(frozen=True)
class FileCheck:
    path: str
    state: str  # current | outdated | adapted | missing | unsafe
    blob: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Unit:
    id: str
    tree: str
    slug: str
    paths: tuple[str, ...]


@dataclass
class UnitDecision:
    unit: Unit
    action: str  # current | update | add | skip_new | held | busy
    write_paths: list[str] = field(default_factory=list)
    reason: str | None = None
    holding_files: list[str] = field(default_factory=list)


@dataclass
class TargetReport:
    target: Path
    status: str  # ok | refused
    reason: str | None = None
    counts: dict[str, int] = field(default_factory=dict)
    would_write: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)
    held: list[dict[str, object]] = field(default_factory=list)
    busy: list[dict[str, object]] = field(default_factory=list)
    retired: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            'target': str(self.target),
            'status': self.status,
            'counts': dict(self.counts),
            'would_write': list(self.would_write),
            'written': list(self.written),
            'held': list(self.held),
            'busy': list(self.busy),
            'retired': list(self.retired),
            'errors': list(self.errors),
        }
        if self.reason is not None:
            data['reason'] = self.reason
        return data


# -------------------------------------------------------------------------------------------------------- git helpers

def _run_git(
    repo: Path,
    args: list[str],
    *,
    read_only_target: bool = False,
    stdin_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    cmd = ['git', '-C', str(repo)]
    if read_only_target:
        cmd.append('--no-optional-locks')
    cmd.extend(['-c', 'core.quotepath=off'])
    cmd.extend(args)
    return subprocess.run(cmd, input=stdin_bytes, capture_output=True)


def git_blob_id(data: bytes) -> str:
    header = f'blob {len(data)}\0'.encode('ascii')
    return hashlib.sha1(header + data).hexdigest()


def resolve_commit(source: Path, ref: str) -> str | None:
    r = _run_git(source, ['rev-parse', '--verify', f'{ref}^{{commit}}'])
    if r.returncode != 0:
        return None
    return r.stdout.decode('utf-8', 'replace').strip()


def git_common_dir(repo: Path, *, read_only_target: bool = False) -> Path | None:
    r = _run_git(repo, ['rev-parse', '--git-common-dir'], read_only_target=read_only_target)
    if r.returncode != 0:
        return None
    raw = r.stdout.decode('utf-8', 'replace').strip()
    p = Path(raw)
    return (p if p.is_absolute() else repo / p).resolve()


# ---------------------------------------------------------------------------------------------------- source & history

def read_source_entries(source: Path, commit: str) -> dict[str, SourceEntry]:
    r = _run_git(source, ['ls-tree', '-r', '-z', commit, '--', *CATALOG_PATHSPECS])
    if r.returncode != 0:
        return {}
    entries: dict[str, SourceEntry] = {}
    for record in r.stdout.split(b'\0'):
        if not record:
            continue
        meta, sep, path_b = record.partition(b'\t')
        if not sep:
            continue
        parts = meta.decode('ascii', 'replace').split()
        if len(parts) != 3:
            continue
        mode, obj_type, oid = parts
        if obj_type != 'blob' or mode not in ('100644', '100755'):
            continue
        rel = path_b.decode('utf-8', 'replace')
        entries[rel] = SourceEntry(path=rel, blob=oid, executable=(mode == '100755'))
    return entries


def read_catalog_history(
    source: Path, commits: list[str], current_entries: dict[str, SourceEntry],
) -> dict[str, frozenset[str]]:
    r = _run_git(
        source,
        ['log', '--raw', '--no-abbrev', '--no-renames', '-m', '-z', '--format=', *commits, '--', *CATALOG_PATHSPECS],
    )
    blobs_by_path: dict[str, set[str]] = {p: {e.blob} for p, e in current_entries.items()}
    if r.returncode != 0:
        return {p: frozenset(s) for p, s in blobs_by_path.items()}

    tokens = r.stdout.split(b'\0')
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i].lstrip(b'\n')
        if not tok:
            i += 1
            continue
        if tok.startswith(b':') and i + 1 < n:
            parts = tok[1:].decode('ascii', 'replace').split()
            rel = tokens[i + 1].decode('utf-8', 'replace')
            if len(parts) >= 5 and rel:
                old_oid, new_oid = parts[2], parts[3]
                bucket = blobs_by_path.setdefault(rel, set())
                if old_oid != ZERO_OID:
                    bucket.add(old_oid)
                if new_oid != ZERO_OID:
                    bucket.add(new_oid)
            i += 2
            continue
        i += 1
    return {p: frozenset(s) for p, s in blobs_by_path.items()}


def load_catalog_source(source: Path, ref: str, history_refs: list[str] | None = None) -> CatalogSource:
    """The catalog of `ref`, with its history and that of `history_refs`. Raises ValueError naming a ref that is not a commit."""
    commits = []
    for name in (ref, *(history_refs or ())):
        commit = resolve_commit(source, name)
        if commit is None:
            raise ValueError(name)
        commits.append(commit)
    commit = commits[0]
    entries = read_source_entries(source, commit)
    history = read_catalog_history(source, commits, entries)
    return CatalogSource(root=source.resolve(), ref=ref, commit=commit, entries=entries, history=history)


def read_source_blobs(source: Path, blob_ids: list[str]) -> dict[str, bytes]:
    unique = list(dict.fromkeys(blob_ids))
    if not unique:
        return {}
    stdin_bytes = ('\n'.join(unique) + '\n').encode('ascii')
    r = _run_git(source, ['cat-file', '--batch'], stdin_bytes=stdin_bytes)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode('utf-8', 'replace').strip() or 'git cat-file --batch failed')

    out = r.stdout
    pos = 0
    result: dict[str, bytes] = {}
    for expected in unique:
        nl = out.find(b'\n', pos)
        if nl == -1:
            raise RuntimeError(f'truncated cat-file output for {expected}')
        header = out[pos:nl].decode('ascii', 'replace')
        pos = nl + 1
        parts = header.split()
        if len(parts) < 3 or parts[1] == 'missing':
            raise RuntimeError(f'missing blob {expected}')
        oid, _kind, size = parts[0], parts[1], int(parts[2])
        data = out[pos:pos + size]
        if len(data) != size:
            raise RuntimeError(f'truncated blob body for {oid}')
        result[oid] = data
        pos += size + 1  # trailing LF
    return result


# ------------------------------------------------------------------------------------------------- safe file reading

def _safe_read_file(target: Path, rel: str) -> tuple[str, bytes | None, str | None]:
    """Read `target / rel` without following symlinks in any component.

    Returns (status, data, reason) where status is 'ok', 'missing', or 'unsafe'.
    """
    parts = Path(rel).parts
    cur = target
    for part in parts[:-1]:
        cur = cur / part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            return 'missing', None, None
        except OSError as exc:
            return 'unsafe', None, f'unreadable directory: {exc}'
        if stat.S_ISLNK(st.st_mode):
            return 'unsafe', None, 'symlink in path'
        if not stat.S_ISDIR(st.st_mode):
            return 'unsafe', None, 'non-directory in path'

    dest = cur / parts[-1]
    try:
        st = os.lstat(dest)
    except FileNotFoundError:
        return 'missing', None, None
    except OSError as exc:
        return 'unsafe', None, f'unreadable file: {exc}'
    if stat.S_ISLNK(st.st_mode):
        return 'unsafe', None, 'symlink'
    if not stat.S_ISREG(st.st_mode):
        return 'unsafe', None, 'not a regular file'

    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(dest, flags)
    except OSError as exc:
        return 'unsafe', None, f'cannot open: {exc}'
    try:
        with os.fdopen(fd, 'rb') as fh:
            data = fh.read()
    except OSError as exc:
        return 'unsafe', None, f'cannot read: {exc}'
    return 'ok', data, None


def classify_file(target: Path, rel: str, catalog: CatalogSource) -> FileCheck:
    status, data, reason = _safe_read_file(target, rel)
    if status == 'missing':
        return FileCheck(path=rel, state='missing')
    if status == 'unsafe' or data is None:
        return FileCheck(path=rel, state='unsafe', reason=reason or 'unsafe')

    blob = git_blob_id(data)
    entry = catalog.entries.get(rel)
    if entry is not None and blob == entry.blob:
        return FileCheck(path=rel, state='current', blob=blob)
    if blob in catalog.history.get(rel, ()):
        return FileCheck(path=rel, state='outdated', blob=blob)
    return FileCheck(path=rel, state='adapted', blob=blob)


def find_retired_files(target: Path, catalog: CatalogSource) -> list[str]:
    retired: list[str] = []
    for rel in sorted(catalog.history.keys() - catalog.entries.keys()):
        status, data, _reason = _safe_read_file(target, rel)
        if status == 'ok' and data is not None:
            if git_blob_id(data) in catalog.history[rel]:
                retired.append(rel)
    return retired


# ------------------------------------------------------------------------------------------------------------- units

def _skill_dirs_by_tree(paths: list[str]) -> dict[str, list[str]]:
    by_tree: dict[str, list[str]] = {'.claude': [], '.cursor': []}
    for rel in paths:
        for tree in ('.claude', '.cursor'):
            prefix = f'{tree}/skills/'
            if rel.startswith(prefix) and rel.endswith('/SKILL.md'):
                skill_dir = rel[len(prefix):-len('/SKILL.md')]
                if skill_dir:
                    by_tree[tree].append(skill_dir)
    for tree in by_tree:
        by_tree[tree].sort(key=len, reverse=True)
    return by_tree


def unit_key_for_path(rel: str, skill_dirs: dict[str, list[str]]) -> tuple[str, str]:
    """Return (tree, slug) for a catalog path."""
    if rel.startswith('docs/openspec/'):
        return 'docs/openspec', rel

    for tree in ('.claude', '.cursor'):
        prefix = f'{tree}/'
        if not rel.startswith(prefix):
            continue
        rest = rel[len(prefix):]
        if rest == 'scripts/openspec-list.sh':
            return tree, 'scripts/openspec-list.sh'
        if rest == 'skills/README.md':
            return tree, 'skills/README.md'
        if rest.startswith('commands/') and rest.endswith('.md'):
            return tree, Path(rest).stem
        if rest.startswith('rules/') and rest.endswith('.mdc'):
            return tree, Path(rest).stem
        if rest.startswith('skills/'):
            sub = rest[len('skills/'):]
            for sdir in skill_dirs.get(tree, ()):
                if sub.startswith(sdir + '/'):
                    return tree, Path(sdir).name
            first = sub.split('/', 1)[0]
            return tree, first
        return tree, rest
    return 'other', rel


def group_units(catalog: CatalogSource) -> list[Unit]:
    all_paths = sorted(catalog.entries.keys())
    skill_dirs = _skill_dirs_by_tree(all_paths)
    grouped: dict[tuple[str, str], list[str]] = {}
    for rel in all_paths:
        key = unit_key_for_path(rel, skill_dirs)
        grouped.setdefault(key, []).append(rel)
    units: list[Unit] = []
    for (tree, slug), paths in sorted(grouped.items()):
        unit_id = f'{tree}:{slug}' if tree != 'docs/openspec' else slug
        units.append(Unit(id=unit_id, tree=tree, slug=slug, paths=tuple(paths)))
    return units


# --------------------------------------------------------------------------------------------------- target checks

def validate_target(target: Path, source_common: Path | None) -> tuple[bool, str | None]:
    if not target.exists():
        return False, 'target does not exist'
    if not target.is_dir():
        return False, 'target is not a directory'

    r = _run_git(target, ['rev-parse', '--show-toplevel', '--git-dir', '--git-common-dir'], read_only_target=True)
    if r.returncode != 0:
        return False, 'not a git working tree'

    lines = r.stdout.decode('utf-8', 'replace').splitlines()
    if len(lines) < 3:
        return False, 'cannot inspect git repository'

    toplevel = Path(lines[0]).resolve()
    if toplevel != target.resolve():
        return False, 'not the top folder of a git working tree'

    git_dir_raw = Path(lines[1])
    git_dir = (git_dir_raw if git_dir_raw.is_absolute() else target / git_dir_raw).resolve()

    common_raw = Path(lines[2])
    target_common = (common_raw if common_raw.is_absolute() else target / common_raw).resolve()
    if source_common is not None and target_common == source_common:
        return False, 'target belongs to the toolkit repository'

    for marker, reason in IN_PROGRESS_MARKERS:
        if (git_dir / marker).exists():
            return False, reason

    return True, None


def dirty_tracked_paths(target: Path) -> set[str] | None:
    """Tracked paths with uncommitted changes, staged or not; None when git could not tell."""
    r = _run_git(
        target,
        ['status', '--porcelain=v1', '-z', '--untracked-files=no'],
        read_only_target=True,
    )
    if r.returncode != 0:
        return None
    dirty: set[str] = set()
    tokens = r.stdout.split(b'\0')
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if len(tok) < 4:
            i += 1
            continue
        xy = tok[:2].decode('ascii', 'replace')
        path = tok[3:].decode('utf-8', 'replace')
        if path:
            dirty.add(path)
        if ('R' in xy or 'C' in xy) and i + 1 < n:
            orig = tokens[i + 1].decode('utf-8', 'replace')
            if orig:
                dirty.add(orig)
            i += 2
            continue
        i += 1
    return dirty


# -------------------------------------------------------------------------------------------------------- decisions

def decide_units(
    units: list[Unit],
    checks: dict[str, FileCheck],
    dirty: set[str],
    *,
    with_new: bool = False,
    only: set[str] | None = None,
) -> list[UnitDecision]:
    trees_present: set[str] = set()
    for unit in units:
        if any(checks[p].state != 'missing' for p in unit.paths):
            trees_present.add(unit.tree)

    decisions: list[UnitDecision] = []
    for unit in units:
        if only and unit.slug not in only and unit.id not in only:
            continue

        unit_checks = [checks[p] for p in unit.paths]
        unsafe_files = [c.path for c in unit_checks if c.state == 'unsafe']
        if unsafe_files:
            decisions.append(UnitDecision(unit=unit, action='held', reason='unsafe', holding_files=unsafe_files))
            continue

        busy_files = [p for p in unit.paths if p in dirty]
        if busy_files:
            decisions.append(UnitDecision(unit=unit, action='busy', reason='uncommitted changes', holding_files=busy_files))
            continue

        adapted_files = [c.path for c in unit_checks if c.state == 'adapted']
        if adapted_files:
            decisions.append(UnitDecision(unit=unit, action='held', reason='adapted', holding_files=adapted_files))
            continue

        all_missing = all(c.state == 'missing' for c in unit_checks)
        if all_missing:
            if with_new and unit.tree in trees_present:
                decisions.append(UnitDecision(unit=unit, action='add', write_paths=list(unit.paths)))
            else:
                decisions.append(UnitDecision(unit=unit, action='skip_new'))
            continue

        to_write = [c.path for c in unit_checks if c.state in ('outdated', 'missing')]
        if to_write:
            decisions.append(UnitDecision(unit=unit, action='update', write_paths=to_write))
        else:
            decisions.append(UnitDecision(unit=unit, action='current'))
    return decisions


# ---------------------------------------------------------------------------------------------------- atomic writing

def _ensure_safe_dir(target: Path, rel_parent: Path) -> None:
    cur = target
    for part in rel_parent.parts:
        cur = cur / part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            os.mkdir(cur)
            continue
        if stat.S_ISLNK(st.st_mode):
            raise OSError(f'symlink in path: {cur}')
        if not stat.S_ISDIR(st.st_mode):
            raise OSError(f'not a directory: {cur}')


def _write_and_verify_file(target: Path, entry: SourceEntry, content: bytes, judged: FileCheck) -> None:
    rel_path = Path(entry.path)
    _status, now, _reason = _safe_read_file(target, entry.path)
    if (git_blob_id(now) if now is not None else None) != judged.blob:
        raise OSError('changed while the command ran; not written')
    _ensure_safe_dir(target, rel_path.parent)
    dest = target / rel_path
    try:
        st = os.lstat(dest)
    except FileNotFoundError:
        st = None
    if st is not None:
        if stat.S_ISLNK(st.st_mode):
            raise OSError(f'refusing to overwrite symlink: {dest}')
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f'refusing to overwrite non-regular file: {dest}')

    fd, tmp_name = tempfile.mkstemp(prefix='.catalog-copy-', dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(content)
            fh.flush()
        os.chmod(tmp_path, 0o755 if entry.executable else 0o644)
        os.replace(tmp_path, dest)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    status, read_back, reason = _safe_read_file(target, entry.path)
    if status != 'ok' or read_back is None:
        raise OSError(f'read-back failed for {entry.path}: {reason}')
    if git_blob_id(read_back) != entry.blob:
        raise OSError(f'blob mismatch after writing {entry.path}')


# ------------------------------------------------------------------------------------------------- target evaluation

def evaluate_target(
    target: Path,
    catalog: CatalogSource,
    units: list[Unit],
    source_common: Path | None,
    *,
    do_apply: bool = False,
    with_new: bool = False,
    only: set[str] | None = None,
) -> TargetReport:
    ok, reason = validate_target(target, source_common)
    if not ok:
        return TargetReport(target=target, status='refused', reason=reason)

    dirty = dirty_tracked_paths(target)
    if dirty is None:
        return TargetReport(target=target, status='refused', reason='git status failed')
    checks = {rel: classify_file(target, rel, catalog) for rel in catalog.entries}
    decisions = decide_units(units, checks, dirty, with_new=with_new, only=only)
    retired = find_retired_files(target, catalog)

    counts = {
        'current': 0,
        'outdated': 0,
        'adapted': 0,
        'missing': 0,
        'unsafe': 0,
        'new_units': 0,
        'retired': len(retired),
        'held': 0,
        'busy': 0,
        'would_write': 0,
        'written': 0,
    }
    for chk in checks.values():
        counts[chk.state] += 1

    would_write: list[str] = []
    held: list[dict[str, object]] = []
    busy: list[dict[str, object]] = []
    for dec in decisions:
        if dec.action in ('update', 'add'):
            would_write.extend(dec.write_paths)
        elif dec.action == 'skip_new':
            counts['new_units'] += 1
        elif dec.action == 'held':
            counts['held'] += 1
            held.append({
                'unit': dec.unit.id,
                'slug': dec.unit.slug,
                'tree': dec.unit.tree,
                'reason': dec.reason,
                'files': list(dec.holding_files),
            })
        elif dec.action == 'busy':
            counts['busy'] += 1
            busy.append({
                'unit': dec.unit.id,
                'slug': dec.unit.slug,
                'tree': dec.unit.tree,
                'reason': dec.reason,
                'files': list(dec.holding_files),
            })

    would_write.sort()
    counts['would_write'] = len(would_write)

    written: list[str] = []
    errors: list[str] = []
    if do_apply and would_write:
        needed_blobs = [catalog.entries[p].blob for p in would_write]
        try:
            blob_data = read_source_blobs(catalog.root, needed_blobs)
        except RuntimeError as exc:
            errors.append(str(exc))
            blob_data = {}
        if not errors:
            for rel in would_write:
                entry = catalog.entries[rel]
                try:
                    _write_and_verify_file(target, entry, blob_data[entry.blob], checks[rel])
                    written.append(rel)
                except OSError as exc:
                    errors.append(f'{rel}: {exc}')
    counts['written'] = len(written)

    return TargetReport(
        target=target,
        status='ok',
        counts=counts,
        would_write=would_write,
        written=written,
        held=held,
        busy=busy,
        retired=retired,
        errors=errors,
    )


# ------------------------------------------------------------------------------------------------------ discovery

def default_base(source: Path, source_common: Path | None) -> Path:
    """The folder that holds the main checkout, also when the command runs from a linked worktree."""
    main = source_common.parent if source_common is not None and source_common.name == '.git' else source
    return main.parent


def discover_projects(base: Path, depth: int, source_common: Path | None) -> list[Path]:
    found: list[Path] = []
    base = base.resolve()
    if not base.is_dir():
        return found

    def _walk(cur: Path, level: int) -> None:
        if level > depth:
            return
        try:
            entries = sorted(os.scandir(cur), key=lambda e: e.name)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                continue
            if entry.name in SKIP_WALK_DIRS:
                continue
            child = Path(entry.path)
            git_entry = child / '.git'
            try:
                st = os.lstat(git_entry)
            except FileNotFoundError:
                st = None
            except OSError:
                continue
            if st is not None:
                # Linked worktrees have a `.git` file, not a directory.
                if stat.S_ISDIR(st.st_mode):
                    common = git_common_dir(child, read_only_target=True)
                    if source_common is None or common != source_common:
                        found.append(child)
                continue
            _walk(child, level + 1)

    _walk(base, 1)
    return found


# ------------------------------------------------------------------------------------------------------ presentation

def format_text(command: str, catalog: CatalogSource, reports: list[TargetReport]) -> str:
    lines: list[str] = []
    for rep in reports:
        if rep.status == 'refused':
            lines.append(f'{rep.target}  REFUSED ({rep.reason})')
            continue
        c = rep.counts
        parts = [
            f'current={c["current"]}',
            f'outdated={c["outdated"]}',
            f'adapted={c["adapted"]}',
            f'missing={c["missing"]}',
            f'retired={c["retired"]}',
            f'held={c["held"]}',
            f'busy={c["busy"]}',
        ]
        if command == 'apply':
            parts.append(f'written={c["written"]}')
        elif command == 'plan':
            parts.append(f'would_write={c["would_write"]}')
        lines.append(f'{rep.target}  ' + ' '.join(parts))

        for rel in rep.written if command == 'apply' else rep.would_write if command == 'plan' else ():
            lines.append(f'  write  {rel}')
        for item in rep.held:
            files = ', '.join(item['files'])  # type: ignore[arg-type]
            lines.append(f'  held  {item["unit"]} ({item["reason"]}): {files}')
        for item in rep.busy:
            files = ', '.join(item['files'])  # type: ignore[arg-type]
            lines.append(f'  busy  {item["unit"]} ({item["reason"]}): {files}')
        for rel in rep.retired:
            lines.append(f'  retired  {rel}')
        for err in rep.errors:
            lines.append(f'  error  {err}')
    return '\n'.join(lines)


def format_json(command: str, catalog: CatalogSource, reports: list[TargetReport]) -> str:
    doc = {
        'command': command,
        'source': str(catalog.root),
        'ref': catalog.ref,
        'commit': catalog.commit,
        'targets': [rep.to_dict() for rep in reports],
    }
    return json.dumps(doc, indent=2)


# -------------------------------------------------------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--ref', default=DEFAULT_REF, help=f'source commit or ref (default: {DEFAULT_REF})')
    common.add_argument('--history-ref', action='append', default=[], metavar='REF',
                        help='another ref whose versions also count as earlier versions of the toolkit (repeatable)')
    common.add_argument('--source', type=Path, default=DEFAULT_SOURCE, help='path to the toolkit repository')
    common.add_argument('--json', action='store_true', help='emit one JSON document')

    parser = argparse.ArgumentParser(prog='catalog_copies', description="Refresh a project's copy of the OpenSpec catalog.")
    sub = parser.add_subparsers(dest='command', required=True)

    p_list = sub.add_parser('list', parents=[common], help='list repositories with catalog copies')
    p_list.add_argument('--projects-base', type=Path, default=None, help='base directory to scan')
    p_list.add_argument('--depth', type=int, default=DEFAULT_DEPTH, help=f'max scan depth (default: {DEFAULT_DEPTH})')

    p_plan = sub.add_parser('plan', parents=[common], help='show what apply would do without writing')
    p_plan.add_argument('--target', type=Path, action='append', required=True, help='target project directory')
    p_plan.add_argument('--only', action='append', default=[], help='restrict to one or more unit slugs')
    p_plan.add_argument('--with-new', action='store_true', help='include units absent from the project')

    p_apply = sub.add_parser('apply', parents=[common], help='update clean catalog units in target projects')
    p_apply.add_argument('--target', type=Path, action='append', required=True, help='target project directory')
    p_apply.add_argument('--only', action='append', default=[], help='restrict to one or more unit slugs')
    p_apply.add_argument('--with-new', action='store_true', help='add units absent from the project')

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    source = args.source.resolve()
    try:
        catalog = load_catalog_source(source, args.ref, args.history_ref)
    except ValueError as exc:
        print(f'error: cannot resolve ref {str(exc)!r} in {source}', file=sys.stderr)
        return 2

    source_common = git_common_dir(source)
    units = group_units(catalog)

    reports: list[TargetReport] = []
    if args.command == 'list':
        base = args.projects_base.resolve() if args.projects_base is not None else default_base(source, source_common)
        if not base.is_dir():
            print(f'error: projects base does not exist: {base}', file=sys.stderr)
            return 2
        for repo in discover_projects(base, args.depth, source_common):
            rep = evaluate_target(repo, catalog, units, source_common)
            if rep.status == 'ok':
                present = rep.counts['current'] + rep.counts['outdated'] + rep.counts['adapted'] + rep.counts['unsafe']
                if present > 3:
                    reports.append(rep)
    else:
        only = set(args.only) if args.only else None
        do_apply = args.command == 'apply'
        for target in args.target:
            reports.append(
                evaluate_target(
                    target,
                    catalog,
                    units,
                    source_common,
                    do_apply=do_apply,
                    with_new=args.with_new,
                    only=only,
                )
            )

    if args.json:
        print(format_json(args.command, catalog, reports))
    else:
        out = format_text(args.command, catalog, reports)
        if out:
            print(out)

    has_error = any(rep.status == 'refused' or bool(rep.errors) for rep in reports)
    return 1 if has_error else 0


if __name__ == '__main__':
    raise SystemExit(main())
