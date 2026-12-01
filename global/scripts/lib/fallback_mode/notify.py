"""Notices at each flip (design D4): `routines notify` when that piece exists, else `notify-send`, and always a line in
flips.log. A missing notifier never stops a flip. The entering notice says what moved, what stays on the plan and
that the desktop app can be moved by hand; it asks nothing."""
from __future__ import annotations

import os
import shutil
import subprocess

from . import state as st

TIMEOUT_S = 15


def reason_text(reason) -> str:
    reason = reason if isinstance(reason, dict) else {}
    kind = reason.get('kind')
    if kind == 'window':
        return f'{reason.get("window")} at {reason.get("utilization")} %, resets {reason.get("resets_at")}'
    if kind == 'refusal':
        return f'a turn was refused ({reason.get("window")}), resets {reason.get("resets_at")}'
    if kind == 'recovered':
        return 'usage recovered'
    if kind == 'refusal_cleared':
        return 'the refusal no longer holds'
    if kind == 'forced':
        return 'forced'
    return str(kind or 'unknown')


def texts(kind: str, reason=None) -> tuple[str, str]:
    """(title, text) of the notice for `kind`: enter, exit, provider-down, provider-up."""
    if kind == 'enter':
        return ('Automatic work moved to the fallback model',
                f'The plan is nearly spent ({reason_text(reason)}). Automatic work now goes to the fallback model. '
                'What stays on the plan: the desktop app\'s own turns, what you type there, advisor consultations and '
                'cloud sessions. If you want the app itself on the fallback provider, claude-desktop-provider can do '
                'it; nothing was changed.')
    if kind == 'exit':
        return ('Back on the plan', f'{reason_text(reason)}. Automatic work goes to the plan again.')
    if kind == 'provider-down':
        return ('Fallback provider is not answering',
                'The fallback provider does not answer its health URL and could not be started. Queued runs wait.')
    return ('Fallback provider answers again', 'Queued runs can start.')


def routines_path():
    return (os.environ.get('FALLBACK_MODE_ROUTINES') or shutil.which('routines')
            or (os.path.expanduser('~/.claude/scripts/routines')
                if os.path.isfile(os.path.expanduser('~/.claude/scripts/routines')) else None))


def send(title: str, text: str):
    """The channel used ('routines', 'notify-send') or None. Never raises."""
    routines = routines_path()
    attempts = []
    if routines:
        attempts.append(('routines', [routines, 'notify', title, text]))
    if shutil.which('notify-send'):
        attempts.append(('notify-send', ['notify-send', '-a', 'fallback-mode', title, text]))
    for channel, argv in attempts:
        try:
            if subprocess.run(argv, capture_output=True, timeout=TIMEOUT_S).returncode == 0:
                return channel
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def announce(kind: str, now: float, episode, reason=None):
    """Log the flip, then send its notice. Returns the channel used, or None. The log line comes first and does not
    depend on the notifier."""
    title, text = texts(kind, reason)
    st.log_flip(now, kind, episode, reason_text(reason) if kind in ('enter', 'exit') else title)
    return send(title, text)
