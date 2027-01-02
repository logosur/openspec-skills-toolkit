"""Load a unique integrated archive as data when the mission checkout is gone."""
from pathlib import Path
import re
import tempfile
from contextlib import contextmanager

FILES = ('tasks.md', 'VERIFY.md', 'GAPS.md', 'READY-TO-APPLY.md', 'RUN-LOOP.md', 'proposal.md', 'design.md')


def locate(mission, git, belongs):
    root = mission.get('repo')
    slug = mission.get('slug')
    scope = mission.get('scope') or 'main'
    if not root or not slug or '/' in slug or slug in ('.', '..', 'archive'):
        return None
    if scope != 'main' and (Path(scope).is_absolute() or '..' in Path(scope).parts):
        return None
    prefix = ('' if scope == 'main' else scope + '/') + 'openspec/changes/archive'
    pattern = re.compile(r'\d{4}-\d\d-\d\d-' + re.escape(slug))
    for ref in ('refs/heads/main', 'refs/remotes/origin/main', 'refs/heads/master', 'refs/remotes/origin/master'):
        if ref == 'refs/heads/' + (mission.get('branch') or ''):
            continue
        sha = (git(root, 'rev-parse', '--verify', ref + '^{commit}') or '').strip()
        if not sha:
            continue
        names = git(root, 'ls-tree', '-d', '--name-only', sha + ':' + prefix)
        if names is None:
            continue
        matches = [name for name in names.splitlines() if pattern.fullmatch(name) and belongs(name, True, mission)]
        if len(matches) != 1:
            return None
        return sha + ':' + prefix + '/' + matches[0]
    return None


@contextmanager
def snapshot(mission, git, belongs, limit):
    """Materialize only bounded, regular evidence blobs from the same pinned commit."""
    tree = locate(mission, git, belongs)
    if not tree:
        yield None
        return
    repo = mission['repo']
    entries = git(repo, 'ls-tree', '-l', tree)
    if not entries:
        yield None
        return
    with tempfile.TemporaryDirectory() as tmp:
        for line in entries.splitlines():
            meta, _, name = line.partition('\t')
            if name not in FILES:
                continue
            mode, kind, oid, size = meta.split()
            if kind != 'blob' or mode not in ('100644', '100755') or int(size) > limit:
                raise ValueError('invalid archive evidence')
            text = git(repo, 'cat-file', 'blob', oid)
            if text is None:
                raise ValueError('missing archive evidence')
            (Path(tmp) / name).write_text(text, encoding='utf-8', errors='surrogateescape')
        yield tmp
