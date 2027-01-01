"""What an account switch does while the use of the new account cannot be read (change account-switch-wakes). Pure: the caller
reads the clock, the stored reading and the sessions.

The endpoint may refuse for hours, and that must never leave the supervisors asleep. In this order:
- a session of the switch was cut by the limit and none has answered since: nothing goes until the hour the error gives, or for
  `retry` seconds when it gives none; then one goes, to try;
- one answered after it: the account has use, and the waves go on;
- the last reading of the same account, however old, had room in every window that has not reset since: the waves go on;
- otherwise nothing goes for `wait` seconds from the switch, and then one goes, to try.

A reading that says that more use is paid apart stops it all until its window resets: nobody spends money blindly.
"""
import datetime

GO = ('answers', 'last', 'probe')      # the sessions that hold a place may be sent
LENGTH = {'five_hour': 5 * 3600, 'seven_day': 7 * 86400}


def number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def open_windows(reading, now):
    """{name: (use, when it resets or None)} of the windows of a stored reading ({at, data}) that are not known to have reset:
    by their hour, or by their length when they give none."""
    data = reading.get('data') if isinstance(reading, dict) else None
    taken = number(reading.get('at')) if isinstance(reading, dict) else None
    out = {}
    for name, window in data.items() if isinstance(data, dict) else ():
        length = next((s for prefix, s in LENGTH.items() if name.startswith(prefix)), None)
        used = number(window.get('utilization')) if isinstance(window, dict) else None
        if length is None or used is None:
            continue
        try:
            resets = datetime.datetime.fromisoformat(window['resets_at'].replace('Z', '+00:00')).timestamp()
        except (KeyError, ValueError, AttributeError):
            resets = None
        if (resets or (taken or 0) + length) > now:
            out[name] = used, resets
    return out


def has_windows(reading):
    data = reading.get('data') if isinstance(reading, dict) else None
    return any(name.startswith(tuple(LENGTH)) and isinstance(w, dict) and number(w.get('utilization')) is not None
               for name, w in data.items()) if isinstance(data, dict) else False


def look(now, start, reading, cut, answered, wait, retry, stop, extra_from):
    """{mode, until}. `start`: when the switch could begin; `cut`: (when, the hour it gives or None) of the last limit error of
    its sessions after the switch, or None; `answered`: when one of them last answered, or None. `mode`: one of GO, or 'wait',
    'cut' or 'extra', which let nothing go; `until`: when to look again, if it is known."""
    windows = open_windows(reading, now)
    extra = reading['data'].get('extra_usage') if windows else None
    paid = [resets for used, resets in windows.values() if used >= extra_from]
    if isinstance(extra, dict) and (extra.get('is_enabled') or extra.get('enabled')) and paid:
        return {'mode': 'extra', 'until': max(paid, key=lambda at: at or float('inf'))}
    if cut and (answered is None or answered <= cut[0]):
        until = cut[1] or cut[0] + retry
        if now < until:
            return {'mode': 'cut', 'until': until, 'told': bool(cut[1])}
    elif answered is not None:
        return {'mode': 'answers', 'until': None}
    if has_windows(reading) and (number(reading.get('at')) or 0) > (cut[0] if cut else 0) \
            and all(used < stop for used, _resets in windows.values()):
        return {'mode': 'last', 'until': None}
    if not cut and now < start + wait:
        return {'mode': 'wait', 'until': start + wait}
    return {'mode': 'probe', 'until': None}
