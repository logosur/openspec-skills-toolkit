#!/usr/bin/env python3
"""Per-piece configuration for toolkit scripts and hooks.

Each piece reads only its own file, ~/.claude/toolkit/config/<piece>.json, written by the
installer from the toolkit defaults overlaid by the user's override. The directory can be
redirected with CLAUDE_TOOLKIT_CONFIG_DIR (tests). A missing or corrupt file never breaks a
piece: load() falls back to the defaults the piece passes in, so hooks fail open.

Python:  from toolkit_config import load; cfg = load('worktree-location', {'root': '~/worktrees'})
Shell:   python3 ~/.claude/scripts/lib/toolkit_config.py get worktree-location root [default]
"""
from __future__ import annotations

import json
import math
import os
import sys

TYPE_CHECKING = False   # pathlib takes 5 ms to load and every hook loads this module: only who asks for a Path pays for it
if TYPE_CHECKING:
    from pathlib import Path

NO_LIMIT = 'no-limit'   # the one word a minutes option takes besides a number: no time limit


def config_dir() -> Path:
    from pathlib import Path
    env = os.environ.get('CLAUDE_TOOLKIT_CONFIG_DIR')
    return Path(env).expanduser() if env else Path('~/.claude/toolkit/config').expanduser()


def override_dir() -> Path:
    """The private override directory (CLAUDE_TOOLKIT_OVERRIDE, else ~/.config/claude-toolkit): where a script that
    changes a config piece writes the value too, so the next install keeps it."""
    from pathlib import Path
    env = os.environ.get('CLAUDE_TOOLKIT_OVERRIDE')
    return Path(env or '~/.config/claude-toolkit').expanduser()


def _config_folder() -> str:
    """config_dir() as a text. A folder that is not absolute, or a `~` nobody has, is read by the rules of Path."""
    folder = os.path.expanduser(os.environ.get('CLAUDE_TOOLKIT_CONFIG_DIR') or '~/.claude/toolkit/config')
    return folder if folder.startswith('/') else str(config_dir())


# Pieces whose damaged file must not read as «off» (they hold back what he ordered to leave asleep or not to be asked):
# piece -> the switch a whole file of it always carries.
GUARDED = {'resume-approval': 'enabled'}


def _guarded(path, switch, data):
    """What a guarded piece reads (`data`: what its file holds, None with no file, False unreadable). A whole file is kept
    beside it as its last good copy; a damaged, incomplete or lost one reads as that copy, and with no copy as the piece
    switched on with its defaults. A piece that never had a file stays off. Never raises."""
    try:
        with open(path + '.last-good', encoding='utf-8') as fh:
            kept = json.load(fh)
    except (OSError, ValueError):
        kept = None
    if isinstance(data, dict) and isinstance(data.get(switch), bool):
        if data != kept:
            try:
                tmp = f'{path}.last-good.{os.getpid()}.tmp'
                with open(tmp, 'w', encoding='utf-8') as fh:
                    json.dump(data, fh)
                os.replace(tmp, path + '.last-good')
            except OSError:
                pass
        return data
    if isinstance(kept, dict):
        return kept
    return {} if data is None else {**(data if isinstance(data, dict) else {}), switch: True}


def load(piece: str, defaults: dict | None = None) -> dict:
    values = dict(defaults or {})
    path = os.path.join(_config_folder(), f'{piece}.json')
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        data = None
    except (OSError, ValueError):
        data = False
    if piece in GUARDED:
        data = _guarded(path, GUARDED[piece], data)
    if isinstance(data, dict):
        values.update(data)
    return values


def _same_shape(value, default) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
    if isinstance(default, str):
        return isinstance(value, str) and (bool(value.strip()) or not default)
    if isinstance(default, list):
        return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)
    return isinstance(value, type(default))


def load_checked(piece: str, defaults: dict) -> dict:
    """load() for pieces where a wrong value could widen a permission (an empty marker matches every
    text): only known keys count, and a value of the wrong shape keeps the code's default."""
    values = load(piece)
    return {key: values[key] if key in values and _same_shape(values[key], default) else default
            for key, default in defaults.items()}


def minutes_option(value) -> float:
    """The window, in minutes, an option that is off by default means: a finite number >= 0 as it is, the string
    `no-limit` (exact) as math.inf, and anything else (0, a negative or non-finite number, a bool, null, another word,
    a list) as 0.0, which is off. A misspelled value never widens a permission."""
    if value == NO_LIMIT and isinstance(value, str):
        return math.inf
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        return float(value)
    return 0.0


def load_minutes(piece: str, key: str) -> float:
    """minutes_option of one key of a piece, read raw (load_checked would drop the word `no-limit` as a wrong
    shape). A missing, corrupt or mistyped file is off."""
    return minutes_option(load(piece).get(key))


def hours_option(value, default: float) -> float:
    """The window, in hours, of an option that is on by default: a finite number > 0 as it is, the string `no-limit`
    (exact) as math.inf, and anything else (0, a negative or non-finite number, a bool, null, another word, a list) as
    `default`. A wrong value never raises and never changes the shipped behaviour."""
    if value == NO_LIMIT and isinstance(value, str):
        return math.inf
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0:
        return float(value)
    return float(default)


def load_hours(piece: str, key: str, default: float) -> float:
    """hours_option of one key of a piece, read raw (load_checked would drop the word `no-limit` as a wrong shape).
    A missing, corrupt or mistyped file is `default`."""
    return hours_option(load(piece).get(key), default)


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[0] == 'get':
        default = argv[3] if len(argv) > 3 else ''
        value = load(argv[1]).get(argv[2], default)
        print(json.dumps(value) if isinstance(value, (dict, list)) else value)
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
