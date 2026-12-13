"""Notices at each flip (design D4): `routines notify` when that piece exists, else `notify-send`, and always a line in
flips.log. A missing notifier never stops a flip. The entering notice says what moved, what stays on the plan and
that the desktop app can be moved by hand; it asks nothing."""
from __future__ import annotations

import os
import shutil
import subprocess

from . import redact as R
from . import state as st
from .decide import extra_text

redact = R.redact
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


def texts(kind: str, reason=None, extra=None, service: bool = False) -> tuple[str, str]:
    """(title, text) of the notice for `kind`: enter, exit, provider-down, provider-up, unavailable, credit-out,
    credit-back, credential-rejected.
    `extra` is the reading's extra-usage summary: the entering notice says whether paid extra usage is on."""
    if kind == 'enter':
        return ('Automatic work moved to the fallback model',
                f'The plan is nearly spent ({reason_text(reason)}). Automatic work now goes to the fallback model. '
                f'{_extra(extra)} '
                'What stays on the plan: the desktop app\'s own turns, what you type there, advisor consultations and '
                'cloud sessions. If you want the app itself on the fallback provider, claude-desktop-provider can do '
                'it; nothing was changed.')
    if kind == 'exit':
        return ('Back on the plan', f'{reason_text(reason)}. Automatic work goes to the plan again.')
    if kind == 'provider-down':
        # A start attempt is mentioned only when a service is configured: without one none was tried.
        return ('Reserve provider is not answering',
                'The reserve provider is not answering.' + (' Its service could not be started.' if service else '') +
                ' Queued runs wait.')
    if kind == 'unavailable':
        return ('Reserve provider is not answering',
                'Several reserve runs in a row ended with a provider error. The work waits: nothing moves to another '
                'provider or to the plan.')
    if kind == 'credit-out':
        return ('Reserve provider out of credit', 'The reserve provider refused a run for lack of credit. The work '
                                                  'waits: nothing moves to another provider or to the plan.')
    if kind == 'credential-rejected':
        return ('Reserve provider rejected the credential',
                'A reserve provider did not accept its credential. Runs go on to the next provider of the chain; '
                'with none left they end blocked until the credential is fixed. `fallback-mode status` names the '
                'provider and the run and `fallback-mode doctor` checks the credential.')
    if kind == 'credit-back':
        return ('Reserve provider answers again', 'The reserve provider answered a run again. Queued runs can start.')
    return ('Reserve provider answers again', 'Queued runs can start.')


def _extra(extra) -> str:
    """The extra-usage sentence with its first letter capitalised."""
    text = extra_text(extra)
    return text[0].upper() + text[1:] + '.'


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


def announce(kind: str, now: float, episode, reason=None, extra=None, service: bool = False):
    """Log the flip, then send its notice. Returns the channel used, or None. The log line comes first and does not
    depend on the notifier. The text carries no credential (the provider may echo one in an error)."""
    title, text = texts(kind, reason, extra, service)
    title, text = redact(title), redact(text)
    st.log_flip(now, kind, episode, redact(reason_text(reason)) if kind in ('enter', 'exit') else title)
    return send(title, text)
