"""The credential of the reserve provider never reaches a text the module writes (design D3).

`secret()` reads the token file the way the launcher does and keeps its value in memory for the life of the process;
`redact()` replaces that value in any text. Both fail open: without a configured, readable, one-line token file there
is nothing to hide and the text is returned as it is. The value is never logged, never printed and never stored.
"""
from __future__ import annotations

import os
import re

_cache = {'key': None, 'secret': None}
MIN_LENGTH = 8


TOKEN_FILE_VAR = 'FALLBACK_MODE_TOKEN_FILE'
PROVIDER_VAR = 'FALLBACK_MODE_PROVIDER'


def selected(cfg: dict | None):
    """`cfg` as seen for the provider this reserve process was started on. With a chain of providers (`providers`),
    the launcher names the one it chose in FALLBACK_MODE_PROVIDER and only that provider's credential exists in the
    process; the whole chain's config has no single `provider` to read. Without a chain, or outside a reserve
    process, `cfg` stands as it is."""
    from . import config
    cfg = cfg if cfg is not None else config.load()
    name = os.environ.get(PROVIDER_VAR, '') if os.environ.get('CLAUDE_FALLBACK_RUN') == '1' else ''
    if name and config.explicit(cfg) and name in config.names(cfg):
        return config.for_provider(cfg, name)
    return cfg


def token_file(cfg: dict | None):
    """The configured token file with `~` expanded, or None when the provider needs no credential.

    In a reserve process the home is a private one, where `~` names another file: the launcher resolves the path in
    the user's own environment and hands it down in FALLBACK_MODE_TOKEN_FILE, which wins there (an empty value: no
    credential configured)."""
    if os.environ.get('CLAUDE_FALLBACK_RUN') == '1' and TOKEN_FILE_VAR in os.environ:
        return os.environ[TOKEN_FILE_VAR] or None
    try:
        cfg = selected(cfg)
        value = (cfg.get('provider') or {}).get('auth', {}).get('token_file')
    except Exception:
        return None
    return os.path.expanduser(value.strip()) if isinstance(value, str) and value.strip() else None


_ASSIGNMENT = re.compile(r'^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$')


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in '\'"':
        return value[1:-1]
    return value


def _read_text(path: str):
    """(text, None) or (None, reason): the file as text. The reason never holds the file's content."""
    try:
        with open(path) as fh:
            text = fh.read()
    except FileNotFoundError:
        return None, 'the token file is missing'
    except OSError:
        return None, 'the token file cannot be read'
    if not isinstance(text, str):
        return None, 'the token file is not a text file'
    return text, None


def _assignment_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith('#')]


def _assigned(lines: list[str], name: str):
    """The value of the last `NAME=value` line (an optional `export `, optional quotes) whose NAME is `name`, or None
    when there is none: the last assignment wins, as in a shell. The other lines are never looked at beyond names."""
    found = None
    for line in lines:
        match = _ASSIGNMENT.match(line)
        if match and match.group(1) == name:
            found = _unquote(match.group(2))
    return found


def read_variable(path: str | None, name: str):
    """(value, None) or (None, reason): the value of the variable `name` in an env file (the same lines and quoting as
    `read_token`). Used for what is not a credential, such as a base URL. `path` None or an empty `name` is a reason.
    The reason never holds the file's content."""
    if path is None:
        return None, 'no file is configured (auth.token_file is empty)'
    text, problem = _read_text(path)
    if problem:
        return None, problem
    lines = _assignment_lines(text)
    if not lines:
        return None, 'the token file is empty'
    found = _assigned(lines, name)
    if found is None:
        return None, f'the token file has no line for the variable {name}'
    if not found.strip():
        return None, f'the variable {name} is empty in the token file'
    return found, None


def read_token(path: str | None, name: str | None = None):
    """(token, None) or (None, reason). The reason never holds the file's content. `path` None means no credential is
    configured: ('', None).

    Two formats. Without `name` (the variable `provider.auth.token_env` names), the file is one bare line. With it, the
    file may also be an env file: the line `NAME=value` (an optional `export `, optional single or double quotes around
    the value; blank lines and `#` comments ignored) whose NAME equals `name` gives the token, and the other lines are
    never looked at beyond their names. A file with one bare line keeps working with a name too."""
    if path is None:
        return '', None
    text, problem = _read_text(path)
    if problem:
        return None, problem
    if name:
        lines = _assignment_lines(text)
        if not lines:
            return None, 'the token file is empty'
        found = _assigned(lines, name)
        if found is not None:
            if not found:
                return None, f'the variable {name} is empty in the token file'
            if len(found) < MIN_LENGTH:
                return None, f'the variable {name} holds no credential of at least {MIN_LENGTH} characters'
            return found, None
        if len(lines) > 1 or _ASSIGNMENT.match(lines[0]):
            return None, f'the token file has no line for the variable {name}'
        text = lines[0]   # one bare line: the original format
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


def token_env(cfg: dict | None):
    """`provider.auth.token_env` as configured ('' when none): the name of the credential's line in an env file, and
    the CLI's variable only when the CLI reads that name (`cli_token_env`)."""
    try:
        cfg = selected(cfg)
        value = (cfg.get('provider') or {}).get('auth', {}).get('token_env')
    except Exception:
        return ''
    return value.strip() if isinstance(value, str) else ''


# The variables the Claude CLI takes its credential from for a custom endpoint: ANTHROPIC_AUTH_TOKEN (sent as a bearer
# token) and ANTHROPIC_API_KEY (sent as an API key). Any other name reaches the CLI as nothing: "Not logged in".
CLI_CREDENTIAL_VARS = ('ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_API_KEY')
CLI_DEFAULT_VAR = 'ANTHROPIC_AUTH_TOKEN'


def cli_token_env(cfg: dict | None):
    """The variable of the CLI's environment that receives the credential ('' when `token_env` is empty): `token_env`
    when the CLI reads that name, else ANTHROPIC_AUTH_TOKEN. An env file that belongs to another tool keeps its own
    line name, and the CLI still gets the value under a name it reads."""
    name = token_env(cfg)
    if not name:
        return ''
    return name if name in CLI_CREDENTIAL_VARS else CLI_DEFAULT_VAR


def secret(cfg: dict | None = None) -> str | None:
    """The credential's value, or None. Read once per process and per token file; never raises."""
    path = token_file(cfg)
    try:
        changed = (os.stat(path).st_mtime_ns, os.stat(path).st_size) if path else None
    except OSError:
        changed = None
    key = (path, os.environ.get('HOME'), changed, token_env(cfg))
    if _cache['key'] != key:
        _cache.update(key=key, secret=None)
        try:
            token, problem = read_token(path, token_env(cfg) or None)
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
