"""`./install.sh services`: the `systemd --user` units and timers the installed modules need.

The installer proper writes nothing outside the Claude dir. This command is the one step that does, and only for the
modules that are installed:

- units this toolkit has no generator in the pieces for are rendered from `global/systemd/*.in` (always with `%h`,
  never a home path): `claude-routines` (module routines), `supervisor-watchdog` (module supervision), `app-relaunch`
  (module supervision, only once its config piece turns it on; through `machine-role exec-if-active`; when the piece
  is turned off again, the timer and service this command wrote earlier are disabled and removed) and, only when
  the override declares the script that keeps the remote-control sessions alive, `claude-rc` (its ExecStart runs
  through `machine-role exec-if-active`, so a machine on standby starts nothing), and `claude-notices` (module notices),
  the only one that stays running instead of being started by a timer: `--enable` also restarts it when its unit, its
  scripts or its config changed since the last time, and it is removed once its module is no longer installed;
- the pieces that already know how to install themselves are asked to: `claude-sessions-sync install` (accounts),
  `usage-watch timer install` (usage) and `fallback-mode install` (provider-fallback, only once its config turns
  it on). Nothing here repeats what they write.

Without `--enable` only files are written (the pieces' own systemctl calls are made no-ops); with `--enable` it also
runs `systemctl --user daemon-reload` and `enable --now` on every timer and on every unit that stays running. `--dry-run` prints and writes nothing. What was
written is recorded in `<claude dir>/toolkit/services.json`, and `uninstall` removes exactly that.
"""
from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import overlay
from .paths import REPO_ROOT, resolve_override, resolve_target
from .plan import read_manifest

TEMPLATES = REPO_ROOT / 'global' / 'systemd'
RECORD_REL = 'toolkit/services.json'
PLACEHOLDER = re.compile(r'@[A-Z_]+@')


def unit_dir() -> Path:
    return Path(os.environ.get('HOME') or str(Path.home())) / '.config' / 'systemd' / 'user'


def claude_dir_spec(target: Path) -> str:
    """How a unit names the Claude dir: `%h/.claude` for the usual one (the unit then works for any user), else the path."""
    home = Path(os.environ.get('HOME') or str(Path.home())).resolve()
    return '%h/.claude' if target == home / '.claude' else str(target)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def linger_state() -> str:
    """yes | no | unknown: whether the user's systemd instance keeps running after logout (and starts at boot)."""
    if not shutil.which('loginctl'):
        return 'unknown'
    try:
        r = subprocess.run(['loginctl', 'show-user', getpass.getuser(), '--property=Linger', '--value'],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return 'unknown'
    out = r.stdout.strip().lower()
    return out if r.returncode == 0 and out in ('yes', 'no') else 'unknown'


@dataclass
class Entry:
    name: str
    kind: str                                   # own | delegated
    units: dict[str, str] = field(default_factory=dict)     # file name -> text (own)
    timers: list[str] = field(default_factory=list)         # timer unit names to enable (own)
    resident: list[str] = field(default_factory=list)       # services without a timer, that stay running (own)
    runs: tuple = ()                                        # installed files a resident has to be restarted for (folders end in /)
    argv: list[str] = field(default_factory=list)           # delegated install command
    undo: list[str] = field(default_factory=list)           # delegated uninstall command
    skip: str = ''                                          # why nothing is done
    retire: list[str] = field(default_factory=list)         # units this toolkit wrote earlier and removes while skipped


def _runs_digest(entry: Entry, files: dict) -> str:
    """What a resident service has loaded: its unit, its scripts and its config. It keeps the old ones until a restart."""
    used = sorted((dest, info['sha256']) for dest, info in files.items()
                  if any(dest == r or (r.endswith('/') and dest.startswith(r)) for r in entry.runs))
    return sha(json.dumps([sorted(entry.units.items()), used]))


def _can_be_enabled(path: Path, record: dict) -> bool:
    """A timer or a resident service; the oneshot services are only ever started by their timer."""
    return path.suffix == '.timer' or bool(record.get('resident'))


def render(template: str, values: dict[str, str]) -> str:
    text = (TEMPLATES / template).read_text(encoding='utf-8')
    for key, value in values.items():
        text = text.replace(f'@{key}@', value)
    left = sorted(set(PLACEHOLDER.findall(text)))
    if left:
        raise RuntimeError(f'{template}: unfilled placeholder(s) {", ".join(left)}')
    return text.rstrip('\n') + '\n' if text.strip() else text


def _piece_config(target: Path, piece: str) -> dict:
    try:
        data = json.loads((target / 'toolkit' / 'config' / f'{piece}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _bin_script(target: Path, ov, name: str) -> tuple[str, str]:
    """(path, reason): the declared ~/.local/bin script NAME when the override declares it and it is there."""
    declared = {b['name'] for b in (ov.machine.get('bin') or [])}
    if name not in declared:
        return '', f'the override does not declare a `{name}` script under machine.bin'
    path = Path(os.environ.get('HOME') or str(Path.home())) / '.local' / 'bin' / name
    if not (path.is_file() and os.access(path, os.X_OK)):
        return '', f'~/.local/bin/{name} is declared by the override but is missing or not executable here: bring it first'
    return str(path), ''


def collect(target: Path, ov, installed: dict) -> list[Entry]:
    mods = set(installed.get('modules') or [])
    files = installed.get('files') or {}
    cdir = claude_dir_spec(target)
    py = sys.executable or 'python3'
    out: list[Entry] = []
    if 'routines' in mods:
        out.append(Entry('claude-routines', 'own', {
            'claude-routines.service': render('claude-routines.service.in', {'CLAUDE_DIR': cdir}),
            'claude-routines.timer': render('claude-routines.timer.in', {})}, ['claude-routines.timer']))
    if 'supervision' in mods:
        sweep = (f'# archive the cloud test runners nobody needs any more; "-" so a failure never marks the watchdog failed\n'
                 f'ExecStart=-/usr/bin/env python3 {cdir}/scripts/cloud-tests sweep') if 'scripts/cloud-tests' in files else ''
        sample = (f'# one memory sample per pass (heavy-job samples summarises them); "-" so it never marks the watchdog failed\n'
                  f'ExecStart=-/usr/bin/env python3 {cdir}/scripts/heavy-job sample') if 'scripts/heavy-job' in files else ''
        out.append(Entry('supervisor-watchdog', 'own', {
            'supervisor-watchdog.service': render('supervisor-watchdog.service.in', {'CLAUDE_DIR': cdir, 'CLOUD_TESTS_SWEEP': sweep,
                                                                                    'MEMORY_SAMPLE': sample}),
            'supervisor-watchdog.timer': render('supervisor-watchdog.timer.in', {})}, ['supervisor-watchdog.timer']))
        if _piece_config(target, 'app-relaunch').get('enabled') is True:
            relaunch = f'/usr/bin/env python3 {cdir}/scripts/app-relaunch check'
            if 'scripts/machine-role' in files:     # a standby machine relaunches nothing
                relaunch = f'/usr/bin/env python3 {cdir}/scripts/machine-role exec-if-active -- {relaunch}'
            out.append(Entry('app-relaunch', 'own', {
                'app-relaunch.service': render('app-relaunch.service.in', {'RELAUNCH_EXEC': relaunch}),
                'app-relaunch.timer': render('app-relaunch.timer.in', {})}, ['app-relaunch.timer']))
        else:
            out.append(Entry('app-relaunch', 'own', retire=['app-relaunch.timer', 'app-relaunch.service'],
                             skip='its config piece has enabled false (off in the toolkit); turn it on in the override first'))
    notices = 'claude-notices.service'
    if 'notices' in mods:
        out.append(Entry('claude-notices', 'own', {notices: render('claude-notices.service.in', {'CLAUDE_DIR': cdir})}, resident=[notices],
                         runs=('scripts/notice', 'scripts/lib/notices/', 'scripts/lib/toolkit_config.py', 'toolkit/config/notices.json')))
    elif any(u['path'] == str(unit_dir() / notices) for u in _read_record(target).get('units', [])):
        out.append(Entry('claude-notices', 'own', retire=[notices], skip='its module is no longer installed'))
    if 'claude-rc' in (ov.machine.get('services') or []):
        script, why = _bin_script(target, ov, 'rc')
        if why:
            out.append(Entry('claude-rc', 'own', skip=why))
        else:
            rc = '%h/.local/bin/rc autostart'
            if 'scripts/machine-role' in files:     # a standby machine keeps no remote-control session alive
                rc = f'/usr/bin/env python3 {cdir}/scripts/machine-role exec-if-active -- {rc}'
            out.append(Entry('claude-rc', 'own', {
                'claude-rc.service': render('claude-rc.service.in', {'RC_EXEC': rc}),
                'claude-rc.timer': render('claude-rc.timer.in', {})}, ['claude-rc.timer']))
    if 'accounts' in mods:
        script = str(target / 'scripts' / 'claude-sessions-sync')
        out.append(Entry('claude-sessions-sync', 'delegated', argv=[py, script, 'install'], undo=[py, script, 'uninstall']))
    if 'usage' in mods:
        script = str(target / 'scripts' / 'usage-watch')
        out.append(Entry('usage-watch', 'delegated', argv=[py, script, 'timer', 'install'], undo=[py, script, 'timer', 'uninstall']))
    if 'provider-fallback' in mods:
        script = str(target / 'scripts' / 'fallback-mode')
        entry = Entry('fallback-mode', 'delegated', argv=[py, script, 'install'], undo=[py, script, 'uninstall'])
        if not _piece_config(target, 'fallback-mode').get('enabled'):
            entry.skip = 'its config piece has enabled false (it ships inert); turn it on in the override first'
        out.append(entry)
    return out


def _read_record(target: Path) -> dict:
    try:
        return json.loads((target / RECORD_REL).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _write_record(target: Path, record: dict) -> None:
    path = target / RECORD_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _systemctl(*args: str, env: dict | None = None) -> int:
    try:
        return subprocess.run(['systemctl', '--user', *args], capture_output=True, text=True, timeout=60, env=env).returncode
    except (OSError, subprocess.SubprocessError):
        return 127


def _noop_systemctl_env(tmp: Path) -> dict:
    """An environment where `systemctl` does nothing: the pieces call it themselves, and without --enable nothing may
    be enabled or started."""
    bin_dir = tmp / 'bin'
    bin_dir.mkdir()
    stub = bin_dir / 'systemctl'
    stub.write_text('#!/bin/sh\nexit 0\n')
    stub.chmod(0o755)
    return dict(os.environ, PATH=f'{bin_dir}{os.pathsep}{os.environ.get("PATH", "")}')


def _short(path: Path) -> str:
    home = os.environ.get('HOME') or ''
    text = str(path)
    return '~' + text[len(home):] if home and text.startswith(home.rstrip('/') + '/') else text


def _enabled_by_hand(ud: Path, name: str) -> bool:
    """A timer somebody enabled outside this command leaves its symlink in a `*.wants` directory of the unit folder;
    reading it costs no systemctl call. Removing the unit file without a `disable` would leave that link dangling."""
    return any(link.is_symlink() for link in ud.glob(f'*.wants/{name}'))


def _restore_backup(path: Path, record: dict) -> bool:
    """The unit this command moved aside (`.bak-…`) when it first wrote `path` comes back, as `uninstall` does."""
    backup = record.get('backup')
    if backup and Path(backup).is_file() and not path.exists():
        Path(backup).rename(path)
        print(f'restored {_short(path)} (the unit that was there before)')
        return True
    return False


def _retire(e: Entry, ud: Path, units: dict) -> tuple[bool, bool, list[str]]:
    """The piece behind `e` is off: disable and remove the timer and service this command wrote earlier (a file edited
    since, or one it never wrote, stays), and put back the unit it moved aside. A service is never removed while its
    timer stays: the timer would fire a unit that is gone. Returns (something changed in the unit folder, something
    enabled was disabled): the manager needs a daemon-reload after the first, and a real one after the second. The third
    item names the timers that were enabled by hand before this command moved them aside and have just come back: they
    are enabled again once the manager has reloaded."""
    removed = was_enabled = False
    timer_stays = False
    reenable: list[str] = []
    for name in e.retire:
        path = ud / name
        record = units.get(str(path))
        if not path.is_file():
            units.pop(str(path), None)
            continue
        edited = record is None or sha(path.read_text(encoding='utf-8')) != record.get('sha256')
        if edited:
            print(f'kept     {_short(path)} (not written by services, or edited since; remove it by hand)')
        elif path.suffix == '.service' and timer_stays:
            print(f'kept     {_short(path)} (its timer stays, and the timer needs it)')
        if edited or (path.suffix == '.service' and timer_stays):
            timer_stays = timer_stays or path.suffix == '.timer'
            continue
        if _can_be_enabled(path, record) and (record.get('enabled') or _enabled_by_hand(ud, name)):
            _systemctl('disable', '--now', name)
            was_enabled = True
        path.unlink()
        units.pop(str(path), None)
        removed = True
        print(f'removed  {_short(path)} ({e.name} is off)')
        if _restore_backup(path, record) and record.get('backup_enabled'):
            reenable.append(name)
    return removed, was_enabled, reenable


def run(target: Path, ov, enable: bool, dry_run: bool) -> int:
    installed = read_manifest(target)
    if not installed:
        print(f'ERROR no toolkit install in {target}: run ./install.sh install first', file=sys.stderr)
        return 2
    entries = collect(target, ov, installed)
    ud = unit_dir()
    if dry_run:
        print(f'mode     dry run: nothing is written' + (' (with --enable it would also enable them)' if enable else ''))
    for e in entries:
        if e.skip:
            print(f'skip     {e.name}: {e.skip}')
            for name in e.retire:
                if (ud / name).is_file():
                    print(f'retire   {_short(ud / name)}' + (' (dry run: nothing is removed)' if dry_run else ''))
        elif e.kind == 'own':
            for name in e.units:
                print(f'unit     {_short(ud / name)}')
        else:
            print(f'run      {e.name}: {_short(Path(e.argv[1]))} {" ".join(e.argv[2:])}')
    state = linger_state()
    if state != 'yes':
        print(f'WARN linger is {state} for this user: the timers stop when the last session logs out and do not start at boot; '
              f'run `sudo loginctl enable-linger {getpass.getuser()}` once (the installer never runs sudo)')
    if dry_run:
        return 0
    if enable and not shutil.which('systemctl'):
        print('ERROR systemctl not found: --enable needs systemd', file=sys.stderr)
        return 1
    record = _read_record(target)
    units = {u['path']: u for u in record.get('units', [])}
    delegated = {d['name']: d for d in record.get('delegated', [])}
    failures = 0
    stamp = time.strftime('%Y%m%d-%H%M%S')
    ud.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='toolkit-services-') as tmp:
        quiet = None if enable else _noop_systemctl_env(Path(tmp))
        retired = enabled_retired = False
        reenable: list[str] = []
        for e in entries:
            if e.skip:
                gone, was, again = _retire(e, ud, units)
                retired, enabled_retired = retired or gone, enabled_retired or was
                reenable += again
                continue
            if e.kind == 'own':
                for name, text in e.units.items():
                    path = ud / name
                    old = path.read_text(encoding='utf-8') if path.is_file() else None
                    if old == text:
                        units.setdefault(str(path), {'path': str(path), 'sha256': sha(text), 'backup': None})
                        if name in e.resident:
                            units[str(path)]['resident'] = True
                        print(f'same     {_short(path)}')
                        continue
                    backup = None
                    was_by_hand = False
                    previous = units.get(str(path), {})
                    if old is not None and sha(old) != previous.get('sha256'):
                        backup = f'{path}.bak-{stamp}'
                        n = 1
                        while Path(backup).exists():        # two runs in the same second never overwrite a saved copy
                            n += 1
                            backup = f'{path}.bak-{stamp}-{n}'
                        # a path the record already has is our unit, edited since: whatever link is in `*.wants` is ours or
                        # was made by the owner for OUR timer, never one for a unit of the owner's own that this copy
                        # replaced. Only a path the record did not have held the owner's unit, and only its link is given
                        # back when that copy returns
                        was_by_hand = ((path.suffix == '.timer' or name in e.resident) and str(path) not in units
                                       and _enabled_by_hand(ud, name))
                        path.rename(backup)
                    path.write_text(text, encoding='utf-8')
                    saved = previous.get('backup') if previous.get('backup') and Path(previous['backup']).is_file() else None
                    if backup and saved:
                        # the owner's own unit was saved the first time: that is the copy that comes back. The unit moved
                        # aside now is our own, edited since, and stays where it is as a plain file
                        keep, keep_enabled = saved, bool(previous.get('backup_enabled'))
                    elif backup:
                        keep, keep_enabled = backup, was_by_hand
                    else:
                        keep, keep_enabled = previous.get('backup'), bool(previous.get('backup_enabled'))
                    units[str(path)] = {'path': str(path), 'sha256': sha(text), 'backup': keep,
                                        'enabled': bool(previous.get('enabled')), 'backup_enabled': keep_enabled}
                    if name in e.resident:
                        units[str(path)].update(resident=True, runs=previous.get('runs'))
                    if backup and saved:
                        print(f'wrote    {_short(path)} (the copy edited since is {_short(Path(backup))}; the unit that was there '
                              f'before stays saved in {_short(Path(saved))})')
                    else:
                        print(f'wrote    {_short(path)}' + (f' (the old one is {_short(Path(backup))})' if backup else ''))
            else:
                r = subprocess.run(e.argv, capture_output=True, text=True, env=quiet)
                tail = (r.stdout.strip().splitlines() or [''])[-1]
                if r.returncode != 0:
                    failures += 1
                    print(f'FAILED   {e.name}: exit {r.returncode} {tail} {r.stderr.strip()[-200:]}')
                    continue
                print(f'ran      {e.name}: {tail}')
                delegated[e.name] = {'name': e.name, 'undo': e.undo, 'enabled': bool(enable or delegated.get(e.name, {}).get('enabled'))}
        if retired:
            _systemctl('daemon-reload', env=None if enabled_retired else quiet)
        for name in reenable:           # the user's own timer, enabled before this command moved it aside: as it was
            _systemctl('enable', '--now', name)
            print(f'enabled  {name} (it was enabled before services moved it aside)')
        if enable:
            if _systemctl('daemon-reload') != 0:
                print('ERROR `systemctl --user daemon-reload` failed: is a systemd user session running '
                      '(XDG_RUNTIME_DIR, DBUS_SESSION_BUS_ADDRESS)?', file=sys.stderr)
                failures += 1
            else:
                for e in entries:
                    for timer in ([] if e.skip else e.timers):
                        if _systemctl('enable', '--now', timer) != 0:
                            print(f'FAILED   systemctl --user enable --now {timer}')
                            failures += 1
                        else:
                            print(f'enabled  {timer}')
                            units.setdefault(str(ud / timer), {'path': str(ud / timer), 'sha256': sha((ud / timer).read_text(encoding='utf-8')), 'backup': None})['enabled'] = True
                    for name in ([] if e.skip else e.resident):
                        unit = units[str(ud / name)]
                        digest = _runs_digest(e, installed.get('files') or {})
                        # `enable --now` leaves a running service as it is, so a changed one is restarted (and started if it was down)
                        stale = unit.get('runs') != digest
                        if _systemctl(*(['enable'] if stale else ['enable', '--now']), name) != 0 or (stale and _systemctl('restart', name) != 0):
                            print(f'FAILED   systemctl --user enable and start {name}')
                            failures += 1
                        else:
                            print(f'enabled  {name}' + (' (started again with what is installed now)' if stale else ''))
                            unit.update(resident=True, enabled=True, runs=digest)
    _write_record(target, {'units': sorted(units.values(), key=lambda u: u['path']),
                           'delegated': sorted(delegated.values(), key=lambda d: d['name']), 'written_at': stamp})
    print(f'services {sum(1 for e in entries if not e.skip)} done, {sum(1 for e in entries if e.skip)} skipped'
          + (f', {failures} failed' if failures else '') + ('' if enable else '; nothing was enabled (--enable does it)'))
    return 1 if failures else 0


def undo(target: Path, dry_run: bool = False) -> list[str]:
    """Part of `uninstall`: stop and remove what `services` wrote and nothing else (a unit edited since is kept)."""
    record = _read_record(target)
    if not record:
        return []
    report: list[str] = []
    ud_changed = real = False
    reenable: list[str] = []
    with tempfile.TemporaryDirectory(prefix='toolkit-services-') as tmp:
        quiet = _noop_systemctl_env(Path(tmp))
        for d in record.get('delegated', []):
            report.append(f'service   {d["name"]}: {" ".join(d["undo"][1:])}')
            if not dry_run and Path(d['undo'][1]).is_file():
                subprocess.run(d['undo'], capture_output=True, text=True, env=None if d.get('enabled') else quiet)
                ud_changed = True
        for u in record.get('units', []):
            path = Path(u['path'])
            if (u.get('enabled') or _enabled_by_hand(path.parent, path.name)) and _can_be_enabled(path, u) and not dry_run:
                _systemctl('disable', '--now', path.name)
                ud_changed = real = True
            if not path.is_file():
                report.append(f'gone      {_short(path)}')
            elif sha(path.read_text(encoding='utf-8')) != u['sha256']:
                report.append(f'kept      {_short(path)} (edited after services)')
            else:
                report.append(f'remove    {_short(path)}')
                if not dry_run:
                    path.unlink()
                    ud_changed = True
                    if u.get('backup') and Path(u['backup']).is_file():
                        Path(u['backup']).rename(path)
                        report.append(f'restore   {_short(path)} (the unit that was there before)')
                        if u.get('backup_enabled'):
                            reenable.append(path.name)
        if ud_changed and not dry_run:
            _systemctl('daemon-reload', env=None if real or any(u.get('enabled') for u in record.get('units', [])) else quiet)
        for name in reenable:
            _systemctl('enable', '--now', name)
            report.append(f'enable    {name} (it was enabled before services moved it aside)')
    if not dry_run:
        (target / RECORD_REL).unlink(missing_ok=True)
    return report


def cmd_services(args) -> int:
    target = resolve_target(args.target)
    ov = overlay.load(resolve_override(args.override))
    for w in ov.warnings:
        print(f'WARN {w}')
    return run(target, ov, args.enable, args.dry_run)


def register(sub, common) -> None:
    p = sub.add_parser('services', help='write the systemd --user units and timers the installed modules need')
    p.add_argument('--target')
    p.add_argument('--override')
    p.add_argument('--enable', action='store_true', help='also daemon-reload and enable --now every timer')
    p.add_argument('--dry-run', action='store_true')
    p.set_defaults(func=cmd_services)
