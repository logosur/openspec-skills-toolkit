"""The credential of the reserve provider never reaches a text the module writes (design D3).

`secret()` reads the token file the way the launcher does and keeps its value in memory for the life of the process;
`redact()` replaces that value in any text. Both fail open: without a configured, readable, one-line token file there
is nothing to hide and the text is returned as it is. The value is never logged, never printed and never stored.
"""
from __future__ import annotations

import os

_cache = {'key': None, 'secret': None}
MIN_LENGTH = 8


TOKEN_FILE_VAR = 'FALLBACK_MODE_TOKEN_FILE'


def token_file(cfg: dict | None):
    """The configured token file with `~` expanded, or None when the provider needs no credential.

    In a reserve process the home is a private one, where `~` names another file: the launcher resolves the path in
    the user's own environment and hands it down in FALLBACK_MODE_TOKEN_FILE, which wins there (an empty value: no
    credential configured)."""
    if os.environ.get('CLAUDE_FALLBACK_RUN') == '1' and TOKEN_FILE_VAR in os.environ:
        return os.environ[TOKEN_FILE_VAR] or None
    try:
        cfg = cfg if cfg is not None else _load()
        value = (cfg.get('provider') or {}).get('auth', {}).get('token_file')
    except Exception:
        return None
    return os.path.expanduser(value.strip()) if isinstance(value, str) and value.strip() else None


def read_token(path: str):
    """(token, None) or (None, reason): the file's single line without its trailing newline. The reason never holds
    the file's content. `path` None means no credential is configured: ('', None)."""
    if path is None:
        return '', None
    try:
        with open(path) as fh:
            text = fh.read()
    except FileNotFoundError:
        return None, 'the token file is missing'
    except OSError:
        return None, 'the token file cannot be read'
    if not isinstance(text, str):
        return None, 'the token file is not a text file'
    lines = text.splitlines()
    if not lines or not lines[0].strip():
        return None, 'the token file is empty'
    if len(lines) > 1:
        return None, 'the token file has more than one line'
    token = lines[0].strip()
    if len(token) < MIN_LENGTH:
        # A value this short would match ordinary words in every text the module redacts.
        return None, f'the token file has no credential of at least {MIN_LENGTH} characters'
    return token, None


def secret(cfg: dict | None = None) -> str | None:
    """The credential's value, or None. Read once per process and per token file; never raises."""
    path = token_file(cfg)
    try:
        changed = (os.stat(path).st_mtime_ns, os.stat(path).st_size) if path else None
    except OSError:
        changed = None
    key = (path, os.environ.get('HOME'), changed)
    if _cache['key'] != key:
        _cache.update(key=key, secret=None)
        try:
            token, problem = read_token(path)
        except Exception:
            token, problem = None, 'unreadable'
        _cache['secret'] = token if problem is None else None
    return _cache['secret']


def redact(text, cfg: dict | None = None):
    """`text` with the credential's value replaced; anything that is not a string is returned as it is."""
    value = secret(cfg)
    if not value or not isinstance(text, str):
        return text
    return text.replace(value, '[credential]')


def _load() -> dict:
    from . import config
    return config.load()
