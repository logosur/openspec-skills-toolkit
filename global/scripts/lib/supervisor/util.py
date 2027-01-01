"""Helpers shared by every module: clock, JSON files, text and process exits."""
import contextlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime


def home():
    return os.path.expanduser(os.environ.get('SUPERVISOR_LOCK_HOME', '~/.claude/supervisor'))


def die(message, code=2):
    print(message, file=sys.stderr)
    sys.exit(code)


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def age_seconds(stamp):
    try:
        return max(0, int((datetime.now().astimezone() - datetime.fromisoformat(stamp)).total_seconds()))
    except (TypeError, ValueError):
        return 10 ** 9


def hours(seconds):
    return '-' if seconds is None else f'{seconds / 3600:.1f} h'


def num(value):
    """A json number (epoch ms, count) or None; bools and strings are not numbers."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def file_mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return 0


def parse_ts(stamp):
    try:
        return datetime.fromisoformat(stamp.replace('Z', '+00:00')).timestamp()
    except (AttributeError, TypeError, ValueError):
        return None


TAIL_BYTES = 256 << 10


def tail_json_lines(path, limit=TAIL_BYTES):
    """The JSON objects of the last `limit` bytes of a one-object-per-line history file; lines that do not parse (the
    cut first one included) and a file that cannot be read are skipped. Never raises."""
    try:
        with open(path, 'rb') as fh:
            size = fh.seek(0, os.SEEK_END)
            fh.seek(max(0, size - limit))
            data = fh.read()
    except OSError:
        return []
    found = []
    for line in data.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            found.append(entry)
    return found


_LOOKING = [False]


def looking():
    """True while a command that only looks runs (`revive --look`): `hook_log` and `write_json_atomic` write nothing."""
    return _LOOKING[0]


@contextlib.contextmanager
def look_only():
    _LOOKING[0] = True
    try:
        yield
    finally:
        _LOOKING[0] = False


def write_json_atomic(path, data):
    if looking():
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + f'.{os.getpid()}.tmp'
    with open(tmp, 'w') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def span(seconds):
    seconds = max(0, int(seconds or 0))
    if seconds >= 2 * 86400:
        return f'{seconds // 86400} d'
    if seconds >= 3600:
        return f'{seconds // 3600} h {seconds % 3600 // 60:02d} min'
    return f'{seconds // 60} min'


def clock(stamp):
    try:
        return datetime.fromisoformat(stamp).strftime('%H:%M')
    except (TypeError, ValueError):
        return '??:??'


# ---------------------------------------------------------------- hook

def hook_log(name, text):
    """One line in a log of the home. A log that cannot be written never decides what its caller does or says."""
    if looking():
        return
    try:
        os.makedirs(home(), exist_ok=True)
        with open(os.path.join(home(), name), 'a') as fh:
            fh.write(f'{now_iso()} {text}\n')
    except OSError:
        pass


def fold_text(text):
    """Lower-case text without accents (NFKD), for matching human wording."""
    decomposed = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).lower()


def clip(text, limit=300):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text if len(text) <= limit else text[:limit - 1] + '…'


# What a title must never be: the literal output of a `supervisor-lock` status line pasted in by mistake
_STATUS_TITLE = re.compile(r'^\s*(HELD|STALE|MINE|FREE|ACQUIRED|RESUMED)\b')


def title_refusal(title):
    """Why `title` cannot name a session or a lock (it looks like `supervisor-lock` output), or None when it can."""
    text = str(title or '')
    if _STATUS_TITLE.match(text) or 'session=local_' in text or 'heartbeat_age' in text:
        return ('el título parece la salida de `supervisor-lock` (una línea de estado), no un nombre de sesión: '
                f'«{clip(text, 80)}»')
    return None


def reports_ids(owner):
    """The reports session of a lock and its previous ones (`reports`, `reports_previous`): ids of helper sessions."""
    if not isinstance(owner, dict):
        return []
    ids = [owner['reports']] if isinstance(owner.get('reports'), str) and owner['reports'] else []
    previous = owner.get('reports_previous')
    return ids + [i for i in (previous if isinstance(previous, list) else []) if isinstance(i, str) and i]


def reclaimed_id(lock):
    """The session a lock was reclaimed from, or None: written as its record or as its identifier alone."""
    former = lock.get('reclaimed_from')
    return former.get('session_id') if isinstance(former, dict) else former if isinstance(former, str) else None
