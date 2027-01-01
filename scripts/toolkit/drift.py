"""Drift between the live Claude dir, the install plan and the override; pull live changes back."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from . import modules, overlay, plan as plan_mod
from .modules import DEFAULT_MODULES
from .paths import REPO_ROOT, resolve_override, resolve_target

LOCK = 'override.lock.json'
SCOPES = ('CLAUDE.md', 'rules', 'rules-detail', 'skills', 'commands', 'agents', 'scripts', 'hooks',
          'scheduled-tasks', 'docs', 'toolkit/config')
ALWAYS_EXCLUDED = ('*.bak*', '*.last-good', '*/__pycache__/*', '*.pyc', '*/node_modules/*', 'skills/synced/*', 'skills/.trash/*')


def scope_files(root: Path, ov: overlay.Override) -> dict[str, Path]:
    import fnmatch
    out = {}
    for scope in SCOPES:
        base = root / scope
        paths = [base] if base.is_file() else (sorted(base.rglob('*')) if base.is_dir() else [])
        for path in paths:
            if path.is_dir():
                continue
            rel = path.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, g) for g in ALWAYS_EXCLUDED) or ov.is_excluded(rel):
                continue
            out[rel] = path
    return out


def read_lock(ov_root: Path | None) -> dict:
    if not ov_root or not (ov_root / LOCK).is_file():
        return {}
    return json.loads((ov_root / LOCK).read_text(encoding='utf-8'))


def write_lock(ov_root: Path, lock: dict) -> None:
    (ov_root / LOCK).write_text(json.dumps(lock, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def shadowing(desired: dict) -> dict[str, Path]:
    """dest -> the toolkit file, for every override file that replaces a toolkit file (its base)."""
    return {dest: Path(d.src_path) for dest, d in desired.items() if d.source == 'override' and d.src_path}


def record_bases(ov_root: Path | None, desired: dict) -> list[str]:
    """Write into the override's lock the sha256 of the toolkit file each shadowing override file replaces, only where
    there is no entry yet: an existing base says which toolkit version the override was last ported from, and only
    `drift --adopt` (after a human ported the changes) moves it."""
    if ov_root is None:
        return []
    lock = read_lock(ov_root)
    files = lock.setdefault('files', {})
    added = []
    for dest, src in sorted(shadowing(desired).items()):
        if dest not in files and src.is_file():
            files[dest] = plan_mod.sha(src.read_bytes())
            added.append(dest)
    if added:
        write_lock(ov_root, lock)
    return added


def toolkit_commits_since(src: Path, base_sha: str, limit: int = 8) -> list[str]:
    """`<short hash> <subject>` of the toolkit commits that changed SRC after the version whose content hashes to
    BASE_SHA (newest first), or a one-line explanation when the checkout has no such history."""
    try:
        rel = src.relative_to(REPO_ROOT).as_posix()
        log = subprocess.run(['git', '-C', str(REPO_ROOT), 'log', '--format=%H %h %s', '--', rel],
                             capture_output=True, text=True, check=True, timeout=30).stdout.splitlines()
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    newer = []
    for line in log:
        parts = line.split(' ', 2)
        full, short, subject = parts[0], parts[1], (parts[2] if len(parts) > 2 else '')
        blob = subprocess.run(['git', '-C', str(REPO_ROOT), 'show', f'{full}:{rel}'], capture_output=True, timeout=30)
        if blob.returncode == 0 and plan_mod.sha(blob.stdout) == base_sha:
            return newer[:limit]
        newer.append(f'{short} {subject}'.rstrip())
    return ['(the base is not in this checkout\'s history of that file)'] if log else []


def toolkit_sources(mods) -> dict[str, Path]:
    return {f.dest: f.src for m in mods for f in m.files}


def classify(target: Path, mods, ov) -> list[tuple[str, str]]:
    p = plan_mod.build(target, mods, ov)
    manifest = p.previous.get('files', {})
    lock = read_lock(ov.root)
    out = []
    for a in p.actions:
        if a.kind == 'unchanged':
            state = 'in-sync'
        elif a.kind == 'create':
            state = 'missing'
        elif a.kind == 'update':
            live = (target / a.dest).read_bytes()
            info = manifest.get(a.dest)
            if info and plan_mod.sha(live) == info['sha256']:
                state = 'toolkit-changed'
            else:
                state = 'live-changed'
        else:
            state = a.kind
        out.append((a.dest, state))
    for dest, src in sorted(shadowing(p.desired).items()):
        base = lock.get('files', {}).get(dest)
        if base is None:
            out.append((dest, 'override-unlocked'))
        elif src.is_file() and plan_mod.sha(src.read_bytes()) != base:
            out.append((dest, 'override-base-changed'))
    desired = set(p.desired)
    for rel in scope_files(target, ov):
        if rel not in desired:
            out.append((rel, 'untracked'))
    return out


def cmd_drift(args) -> int:
    target = resolve_target(args.target)
    ov = overlay.load(resolve_override(args.override))
    mods = modules.load_many(args.modules.split(',') if args.modules else (ov.modules or DEFAULT_MODULES))
    if args.paths and not args.adopt:
        print('ERROR paths are only for --adopt')
        return 2
    if args.adopt:
        return adopt(ov, mods, target, args.paths, args.dry_run)
    rows = classify(target, mods, ov)
    counts: dict[str, int] = {}
    shadows = shadowing(plan_mod.build(target, mods, ov).desired)
    lock = read_lock(ov.root)
    for dest, state in rows:
        counts[state] = counts.get(state, 0) + 1
        if state != 'in-sync' and (args.verbose or state != 'untracked'):
            print(f'{state:<22} {dest}')
            if state == 'override-base-changed':
                for line in toolkit_commits_since(shadows[dest], lock['files'][dest]):
                    print(f'{"":<22}   {line}')
    if counts.get('override-unlocked'):
        print('drift: an override file with no base is blind to toolkit changes; port the toolkit text into it, then '
              '`./install.sh drift --adopt <path>` (or `install`, which records a base for a new one)')
    print('drift: ' + ', '.join(f'{k} {v}' for k, v in sorted(counts.items())))
    return 0 if set(counts) <= {'in-sync'} else 1


def adopt(ov: overlay.Override, mods, target: Path, paths: list[str], dry_run: bool) -> int:
    """`drift --adopt [PATH...]`: record the toolkit version each named override file (all of them with no PATH) is now
    based on. Run it after porting the toolkit's changes into the override by hand: it only moves the marker."""
    if ov.root is None:
        print('ERROR no override directory (create ~/.config/claude-toolkit or pass --override)')
        return 2
    shadows = shadowing(plan_mod.build(target, mods, ov).desired)
    wanted = [p.strip('/') for p in paths] or sorted(shadows)
    unknown = [p for p in wanted if p not in shadows]
    if unknown:
        for p in unknown:
            print(f'ERROR {p} is not an override file that replaces a toolkit file')
        return 2
    lock = read_lock(ov.root)
    files = lock.setdefault('files', {})
    for dest in wanted:
        new = plan_mod.sha(shadows[dest].read_bytes())
        state = 'unchanged' if files.get(dest) == new else ('refreshed' if dest in files else 'recorded')
        files[dest] = new
        print(f'{state:<10} {dest}')
    if not dry_run:
        write_lock(ov.root, lock)
    print(f'adopt: {len(wanted)} file(s)' + (' (dry run: nothing written)' if dry_run else ''))
    return 0


def _privacy_checker():
    spec = importlib.util.spec_from_file_location('privacy_check', REPO_ROOT / 'scripts' / 'privacy-check.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules['privacy_check'] = mod
    spec.loader.exec_module(mod)
    return mod


def cmd_pull(args) -> int:
    target = resolve_target(args.target)
    ov_root = resolve_override(args.override)
    ov = overlay.load(ov_root)
    mods = modules.load_many(args.modules.split(',') if args.modules else (ov.modules or DEFAULT_MODULES))
    live = target / args.dest
    if not live.is_file():
        print(f'ERROR {live} does not exist')
        return 2
    data = live.read_bytes()
    sources = toolkit_sources(mods)
    if args.to == 'toolkit':
        src = sources.get(args.dest)
        if not src:
            print(f'ERROR {args.dest} is not a toolkit file; pull it to the override instead')
            return 2
        pc = _privacy_checker()
        override_dir = ov_root or Path('~/.config/claude-toolkit').expanduser()
        terms, quotes = pc.load_private(override_dir / 'privacy-denylist.txt', override_dir)
        checker = pc.Checker(pc.load_patterns(REPO_ROOT), pc.load_allowlist(REPO_ROOT), terms, quotes)
        checker.check_text(str(src.relative_to(REPO_ROOT)), data.decode('utf-8', 'replace'))
        if checker.findings:
            for f in checker.findings:
                print(f.render())
            print('pull refused: the content is not publishable; pull it to the override instead')
            return 1
        if args.dry_run:
            print(f'would write {src.relative_to(REPO_ROOT)}')
            return 0
        src.write_bytes(data)
        print(f'wrote {src.relative_to(REPO_ROOT)} (privacy check clean)')
        return 0
    if not ov_root:
        print('ERROR no override directory (create ~/.config/claude-toolkit or pass --override)')
        return 2
    dest = ov_root / 'files' / args.dest
    if args.dry_run:
        print(f'would write {dest}')
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    dest.chmod(live.stat().st_mode & 0o777)
    lock = read_lock(ov_root)
    if args.dest in sources:
        # the base of an override file is the toolkit version it was last ported from: pulling a live edit does not port
        lock.setdefault('files', {}).setdefault(args.dest, plan_mod.sha(sources[args.dest].read_bytes()))
        write_lock(ov_root, lock)
    print(f'wrote {dest}')
    return 0


def register(sub, common) -> None:
    p = sub.add_parser('drift', help='compare the live Claude dir with what an install would produce')
    common(p)
    p.add_argument('-v', '--verbose', action='store_true', help='also list untracked files')
    p.add_argument('--adopt', action='store_true',
                   help='record the toolkit version the named override files (all with no PATH) are now based on; '
                        'run it after porting the toolkit changes into them')
    p.add_argument('--dry-run', action='store_true', help='with --adopt: show, write nothing')
    p.add_argument('paths', nargs='*', help='with --adopt: destinations relative to the Claude dir, e.g. rules/x.md')
    p.set_defaults(func=cmd_drift)
    q = sub.add_parser('pull', help='bring a live file back to the override (default) or to the toolkit')
    common(q)
    q.add_argument('dest', help='path relative to the Claude dir, e.g. rules/x.md')
    q.add_argument('--to', choices=('override', 'toolkit'), default='override')
    q.add_argument('--dry-run', action='store_true')
    q.set_defaults(func=cmd_pull)
