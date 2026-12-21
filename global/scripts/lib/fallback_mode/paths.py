"""Where the module keeps its state, and its clock. Both can be redirected for tests (design D4)."""
from __future__ import annotations

import os
import time
from datetime import datetime


def state_dir() -> str:
    return os.path.expanduser(os.environ.get('FALLBACK_MODE_HOME') or '~/.claude/state/fallback-mode')


def session_usage_path() -> str:
    return os.path.join(state_dir(), 'session-usage.json')


def claude_dir() -> str:
    return os.path.expanduser('~/.claude')


def opencode_launcher_path() -> str:
    """The launcher the runner starts for a provider of the opencode engine."""
    return os.path.join(claude_dir(), 'scripts', 'fallback-opencode')


def opencode_shell_path() -> str:
    """The wrapper the opencode launcher hands every command of the model to."""
    return os.path.join(claude_dir(), 'scripts', 'fallback-opencode-shell')


def now() -> float:
    """Epoch seconds; FALLBACK_MODE_NOW (epoch or ISO timestamp) simulates the clock."""
    forced = os.environ.get('FALLBACK_MODE_NOW', '').strip()
    if forced:
        try:
            return float(forced)
        except ValueError:
            try:
                return datetime.fromisoformat(forced.replace('Z', '+00:00')).timestamp()
            except ValueError:
                pass
    return time.time()
