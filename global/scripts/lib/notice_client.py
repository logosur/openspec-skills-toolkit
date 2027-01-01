#!/usr/bin/env python3
"""How a piece tells the developer something on the desktop.

    from notice_client import post, resolve
    post('routine:failed:backup', 'The backup failed', 'Exit 2.', until_resolved=True)
    resolve('routine:failed:backup')

A key names a situation: posting it again updates the same notice, and `resolve` takes it away. `needs` makes it a
decision (`notice --help` says what it takes). With the module `notices` the matter goes to its store, and its service
decides if and when it comes out; without that module, or while it fails, it is an ordinary notice, which nobody takes away:
the next one of its key takes its place.

`$NOTICE_BIN` names another program in place of `scripts/notice` (tests).

Nothing here raises, and a notice takes LIMIT_S at most, whatever fails. `post` is True only when the matter was stored or delivered, so that
"already said" can be written down honestly.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import pwd
import shlex
import subprocess
import sys
import time

LIMIT_S = 5
STAND_IN = 'notify-send-gate'
NOTICE = os.environ.get('NOTICE_BIN') or os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'notice')


NOWHERE = {'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/nonexistent/not-the-desktop-of-the-developer', 'DISPLAY': '', 'WAYLAND_DISPLAY': ''}


def rehearsal() -> bool:
    """Whether this is a trial and not the machine at work: another home than the one of this user, a store of its own or a
    test. Nothing it says is for the developer."""
    home, own = os.path.expanduser('~'), pwd.getpwuid(os.getuid()).pw_dir
    store = os.path.expanduser(os.environ.get('NOTICES_HOME') or '~/.claude/state/notices')
    return (os.path.realpath(home) != os.path.realpath(own)
            or os.path.realpath(store) != os.path.realpath(os.path.join(own, '.claude', 'state', 'notices'))
            or 'unittest' in sys.modules or 'PYTEST_CURRENT_TEST' in os.environ)


def desktop_env(env=None) -> dict:
    """`env` with the desktop it may reach. A timer may not have the address of the bus, so it is given. A trial reaches none,
    also when it inherited the real one: without an address the libraries find it alone, so it gets one that does not exist.
    A trial that wants a bus of its own names it in `$NOTICES_BUS`."""
    env = dict(os.environ if env is None else env)
    if rehearsal():
        bus = env.get('NOTICES_BUS')
        return {**env, **NOWHERE, **({'DBUS_SESSION_BUS_ADDRESS': bus} if bus else {})}
    return {'DBUS_SESSION_BUS_ADDRESS': f'unix:path=/run/user/{os.getuid()}/bus', **env}


def _output(argv, limit=None):
    """What it printed, or None if it did not work."""
    env = desktop_env()
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=limit or LIMIT_S, env=env,
                              text=True, errors='replace')
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _run(argv, limit=None) -> bool:
    return _output(argv, limit) is not None


def _command(argv) -> str:
    return shlex.join(str(a) for a in argv)


def post(key, title, text, *, needs='', severity='normal', state='', ttl=None, until=None, until_resolved=False, detail='',
         options=(), action=None, check=None, project='', app='', instead='') -> bool:
    """`instead`: name of an environment variable with a notifier of the caller's own. When it is set, that command gets the
    title and the text in place of all this; set and empty, nobody is told."""
    own = os.environ.get(instead) if instead else None
    if own is not None:
        try:
            argv = [os.path.expanduser(part) for part in shlex.split(own)]
        except ValueError:
            return False
        return bool(argv) and _run([*argv, title, text])
    started = time.monotonic()
    plain = (key, title, text, app, needs and severity == 'high', action)
    if not os.access(NOTICE, os.X_OK):
        return _plain(*plain)
    argv = [NOTICE, 'post', '--severity', severity]
    for name, value in (('needs', needs), ('state', state), ('ttl', ttl), ('until', until), ('detail', detail), ('project', project),
                        ('app', app)):
        if value not in (None, ''):
            argv.append(f'--{name}={value}')
    argv += ['--until-resolved'] if until_resolved else []
    argv += [f'--option={json.dumps(o, ensure_ascii=False)}' for o in options]
    argv += [f'--action={json.dumps(action, ensure_ascii=False)}'] if action else []
    argv += [f'--check={json.dumps(check, ensure_ascii=False)}'] if check else []
    if _run([*argv, '--', key, title, text], LIMIT_S * 0.8):
        return True
    return _plain(*plain, limit=max(started + LIMIT_S - time.monotonic(), LIMIT_S * 0.1))   # a broken center never swallows a notice


def grouped(instead='') -> bool:
    """Whether what is posted is grouped on the screen. Without it, whoever has several things to say says them in one."""
    return os.environ.get(instead or '-') is None and os.access(NOTICE, os.X_OK)


def explanation(folder) -> bool:
    """Whether a session of this folder is one that a press on a notice opened. Nobody has to resume it: its matter is still
    in the notice center, which shows it again."""
    import toolkit_config
    own = toolkit_config.load('notices', {}).get('session_dir')
    own = own if isinstance(own, str) and own else os.path.join(os.environ.get('NOTICES_HOME') or '~/.claude/state/notices', 'explanations')
    return bool(folder) and folder == os.path.expanduser(own)


def available() -> bool:
    """Whether a notice can reach the screen of this machine at all."""
    return os.access(NOTICE, os.X_OK) or bool(_notify_send())


def resolve(*keys) -> bool:
    """These situations are over (a key may be a pattern). Without the module there is nothing to take away."""
    return bool(keys) and (not os.access(NOTICE, os.X_OK) or _run([NOTICE, 'resolve', '--', *keys]))


def _notify_send():
    """The first `notify-send` in PATH that is not the stand-in of the notice center, which would only ask it again."""
    places = (os.path.join(folder, 'notify-send') for folder in os.environ.get('PATH', os.defpath).split(os.pathsep) if folder)
    return next((p for p in places if os.access(p, os.X_OK) and os.path.basename(os.path.realpath(p)) != STAND_IN), None)


def _desktop(limit) -> str:
    """Which one is running, or nothing. Its numbers begin again with each one, and then they are those of other notices."""
    return _output(['gdbus', 'call', '--session', '--dest', 'org.freedesktop.DBus', '--object-path', '/org/freedesktop/DBus',
                    '--method', 'org.freedesktop.DBus.GetNameOwner', 'org.freedesktop.Notifications'], limit) or ''


def _place(desktop, key) -> str:
    """The file with the number that the notice of this key has on this desktop, in the folder that ends with the machine."""
    folder = os.path.expanduser(os.environ.get('NOTICES_HOME') or '~/.claude/state/notices') if rehearsal() else \
        os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
    return os.path.join(folder, 'claude-plain-notices', hashlib.sha256(f'{desktop}\n{key}'.encode(errors='replace')).hexdigest()[:24])


def _hold(place, until):
    """Two at once of one key would be two notices. Whoever does not let go in time does not stop this one."""
    while time.monotonic() < until:
        try:
            return fcntl.flock(place, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            time.sleep(0.02)


def _in_its_place(sender, key, notice, end) -> bool:
    """Put it where the one of this key is. False when it did not go, because this desktop or this program cannot do it."""
    def left():
        return max(end - time.monotonic(), 0.1)
    desktop, sent = _desktop(min(1, left() / 2)), False
    try:
        if desktop:
            path = _place(desktop, key)
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(path, 'a+', encoding='ascii', errors='replace') as place:
                _hold(place, time.monotonic() + left() / 2)
                place.seek(0)
                last = place.read(20).strip()
                last = last if last.isdecimal() and 0 < int(last) < 2 ** 32 else ''
                out = _output([sender, '-p', *(['-r', last] if last else []), *notice], left())
                sent = out is not None
                if sent and out.strip().isdecimal():
                    place.truncate(0)
                    place.write(out.strip())
    except (OSError, ValueError):
        pass
    return sent


def _plain(key, title, text, app, urgent, action, limit=None) -> bool:
    """An ordinary notice, in the place of the one of this key: one that repeats never piles up."""
    sender, end = _notify_send(), time.monotonic() + (limit or LIMIT_S)
    if not sender:
        return False
    if action:
        text = f"{text}\n{action['label']}: {_command(action['argv'])}"
    notice = ['-a', app or 'Claude', '-u', 'critical' if urgent else 'normal', '--', title, text]
    if _in_its_place(sender, key, notice, end):
        return True
    left = end - time.monotonic()       # a repeated notice is better than none
    return left > 0 and _run([sender, *notice], left)
