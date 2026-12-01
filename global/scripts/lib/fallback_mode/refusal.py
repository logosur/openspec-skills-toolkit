"""Evidence that a refused turn still holds (design D35).

account-switch's `transcript_limit` says only that some desktop-app turn was refused with `usage_limit_reached` and
its reset is still ahead. That is not enough to move work off the plan: a task of the app that starts on the previous,
exhausted account is refused on its first turn, and the next turns, on the current account, answer normally. This
module looks at the same transcripts and keeps a refusal only while nothing contradicts it:

  (a) its reset is still ahead;
  (b) no desktop-app assistant turn that answered has a timestamp after it;
  (c) it is not older than the last account switch account-switch recorded (state.json `since`), when it recorded one;
  (d) it has stayed unanswered for at least `refusal_grace_s`.

It reads files only through account-switch's own PROJECTS directory and never changes `transcript_limit`, which
`account_limit` also uses. It runs every tick, so it only opens files whose mtime is at or after the refusal's
timestamp, and reads just the tail of each one to look for an answered turn.
"""
from __future__ import annotations

import glob
import json
import os

from .decide import epoch, number

TAIL_BYTES = 256 * 1024
DESKTOP = 'claude-desktop'
SYNTHETIC = '<synthetic>'


def _files(projects: str, since: float):
    for path in glob.glob(os.path.join(projects, '*', '*.jsonl')):
        try:
            if os.path.getmtime(path) >= since:
                yield path
        except OSError:
            continue


def newest_refusal(projects: str, since: float):
    """{at, until, what} of the newest desktop-app turn refused with usage_limit_reached at or after `since`
    (whatever its reset), or None."""
    best = None
    for path in _files(projects, since):
        try:
            with open(path, errors='replace') as fh:
                for line in fh:
                    if 'usage_limit_reached' not in line:
                        continue
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(entry, dict):
                        continue
                    info = ((entry.get('apiErrorParams') or {}).get('rate_limit_info')) or {}
                    at = epoch(entry.get('timestamp'))
                    resets = info.get('resetsAt')
                    if (entry.get('entrypoint') != DESKTOP or entry.get('apiError') != 'usage_limit_reached'
                            or at is None or at < since or isinstance(resets, bool)
                            or not isinstance(resets, (int, float))):
                        continue
                    if best is None or at > best['at']:
                        best = {'at': at, 'until': float(resets), 'what': str(info.get('rateLimitType') or 'five_hour')}
        except OSError:
            continue
    return best


def _tail_lines(path: str) -> list[str]:
    with open(path, 'rb') as fh:
        size = fh.seek(0, os.SEEK_END)
        start = max(0, size - TAIL_BYTES)
        fh.seek(start)
        text = fh.read().decode('utf-8', errors='replace')
    lines = text.split('\n')
    return lines[1:] if start else lines   # a tail that starts mid-file begins with a partial line


def answered_turn(entry) -> bool:
    """An assistant turn of the desktop app that answered: a real model, no api error."""
    if not isinstance(entry, dict) or entry.get('type') != 'assistant' or entry.get('entrypoint') != DESKTOP:
        return False
    model = (entry.get('message') or {}).get('model') if isinstance(entry.get('message'), dict) else None
    return bool(model) and model != SYNTHETIC and not entry.get('apiError')


def answered_after(projects: str, at: float) -> bool:
    """Has a desktop-app turn answered after `at`? Looks only at files modified since then, and only at their tail."""
    for path in _files(projects, at):
        try:
            lines = _tail_lines(path)
        except OSError:
            continue
        for line in lines:
            if '"assistant"' not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            when = epoch(entry.get('timestamp')) if isinstance(entry, dict) else None
            if when is not None and when > at and answered_turn(entry):
                return True
    return False


def last_switch(acct):
    """When account-switch last recorded an account change (its state.json `since`), or None if it recorded none."""
    try:
        since = (acct.load(acct.STATE, {}) or {}).get('since')
    except Exception:
        return None
    return float(since) if isinstance(since, (int, float)) and not isinstance(since, bool) and since > 0 else None


def inspect(acct, cfg: dict, now: float) -> dict:
    """{refusal: {until, what} | None, answered: bool}. `refusal` is a refusal that still holds under (a)-(d);
    `answered` says the newest refused turn has been followed by an answered desktop turn (the evidence the
    refusal is over). Never raises."""
    out = {'refusal': None, 'answered': False}
    since = now - cfg['refusal_lookback_s']
    try:
        legacy = acct.transcript_limit(since)   # the cheap gate: nothing refused, nothing more to read
    except Exception:
        return out
    if not (isinstance(legacy, dict) and isinstance(legacy.get('until'), (int, float)) and legacy['until'] > now):
        return out
    projects = getattr(acct, 'PROJECTS', None)
    if not isinstance(projects, str) or not projects:
        # No transcript directory to look at: the evidence cannot be read, so the plain refusal stands.
        out['refusal'] = {'until': legacy['until'], 'what': str(legacy.get('what') or 'five_hour')}
        return out
    try:
        newest = newest_refusal(projects, since)
        if newest is None:
            return out
        out['answered'] = answered_after(projects, newest['at'])
    except Exception:
        return out
    switched = last_switch(acct)
    holds = (newest['until'] > now and not out['answered']
             and (switched is None or newest['at'] >= switched)
             and now - newest['at'] >= number(cfg.get('refusal_grace_s')))
    if holds:
        out['refusal'] = {'until': newest['until'], 'what': newest['what']}
    return out
