"""A content digest of everything a skill reload covers.

A supervisor records the digest it had when it loaded the skill (`skill_seen_hash`); a different digest later means that
a covered file changed CONTENT, whatever its mtime says (`cp -p` of an older copy, a restore from a backup and a
`touch -r` all leave an old mtime on new text). Standard library only: the message gate loads it too.
"""
import glob
import hashlib
import os


def config_file(piece='supervision'):
    """The override file of a config piece (the one the supervision settings come from)."""
    base = os.environ.get('CLAUDE_TOOLKIT_CONFIG_DIR')
    base = os.path.expanduser(base) if base else os.path.expanduser('~/.claude/toolkit/config')
    return os.path.join(base, f'{piece}.json')


def files(patterns, extra=()):
    """The sorted, de-duplicated regular files the glob `patterns` (and the `extra` paths) name."""
    found = set()
    for pattern in patterns:
        found.update(glob.glob(os.path.expanduser(pattern)))
    found.update(os.path.expanduser(p) for p in extra)
    return sorted(p for p in found if os.path.isfile(p))


def digest(patterns, extra=()):
    """sha256 over the path and the bytes of every covered file; an unreadable file counts as empty. Never raises."""
    total = hashlib.sha256()
    for path in files(patterns, extra):
        total.update(path.encode('utf-8', 'replace') + b'\0')
        try:
            with open(path, 'rb') as fh:
                total.update(hashlib.sha256(fh.read()).digest())
        except OSError:
            total.update(b'unreadable')
    return total.hexdigest()
