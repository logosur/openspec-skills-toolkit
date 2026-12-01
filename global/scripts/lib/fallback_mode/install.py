"""`fallback-mode install` and `uninstall` (design D11): the systemd --user service and timer, and the links in
`bin_dir` named by `bin_links`. Nothing here is automatic: the installer of the toolkit writes none of it. `--print`
shows everything and writes nothing, and `uninstall` removes only what `install` recorded in install.json. Nothing
ever touches `bin_dir/claude`.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

from . import paths

SERVICE = 'fallback-mode.service'
TIMER = 'fallback-mode.timer'
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
DESKTOP_LAUNCHER = 'claude-desktop-provider'
LAUNCHER = 'claude-fallback'
FORBIDDEN = {'claude'}


def unit_dir() -> str:
    return os.path.expanduser('~/.config/systemd/user')


def record_file() -> str:
    return os.path.join(paths.state_dir(), 'install.json')


def units(cfg: dict, script: str) -> dict[str, str]:
    interval = max(1, int(cfg['tick_interval_s']))
    service = ('[Unit]\nDescription=fallback-mode tick (usage, mode, provider health)\n\n'
               '[Service]\nType=oneshot\n'
               f'ExecStart={sys.executable} {os.path.realpath(script)} tick\n')
    timer = ('[Unit]\nDescription=Run fallback-mode tick periodically\n\n'
             f'[Timer]\nOnBootSec=2min\nOnUnitActiveSec={interval}s\nUnit={SERVICE}\n\n'
             '[Install]\nWantedBy=timers.target\n')
    return {SERVICE: service, TIMER: timer}


def link_target(name: str) -> str:
    """The installed launcher a link of this name points to: the desktop provider script keeps its own name, every
    other name (an alias of today's launcher) points to the fallback launcher."""
    return os.path.join(paths.claude_dir(), 'scripts', DESKTOP_LAUNCHER if name == DESKTOP_LAUNCHER else LAUNCHER)


def links(cfg: dict) -> list[dict]:
    bin_dir = os.path.expanduser(cfg['bin_dir'])
    return [{'name': n, 'path': os.path.join(bin_dir, n), 'target': link_target(n)} for n in cfg['bin_links']]


def refusal(cfg: dict):
    """(exit code, message) when the request must be refused before anything is written, else None."""
    for name in cfg['bin_links']:
        if name in FORBIDDEN or not NAME_RE.match(name):
            return 2, f'fallback-mode: bin_links names {name!r}: never a link named claude, and only plain names'
    for entry in links(cfg):
        if not os.path.isfile(entry['target']):
            return 3, f'fallback-mode: the launcher {entry["target"]} is not installed, so {entry["name"]} cannot link to it'
    return None


def systemctl(*argv) -> int:
    try:
        return subprocess.run(['systemctl', '--user', *argv], capture_output=True, text=True, timeout=60).returncode
    except (OSError, subprocess.SubprocessError):
        return 1


def backup_name(path: str, now: float) -> str:
    base = f'{path}.bak-{datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%d")}'
    name, n = base, 1
    while os.path.lexists(name):
        n += 1
        name = f'{base}-{n}'
    return name


def read_record() -> dict:
    try:
        with open(record_file()) as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_record(data: dict) -> None:
    os.makedirs(paths.state_dir(), exist_ok=True)
    tmp = record_file() + f'.{os.getpid()}.tmp'
    with open(tmp, 'w') as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    os.replace(tmp, record_file())


def install(cfg: dict, script: str, now: float, print_only: bool) -> int:
    bad = refusal(cfg)
    if bad:
        print(bad[1], file=sys.stderr)
        return bad[0]
    files = units(cfg, script)
    wanted = links(cfg)
    if print_only:
        for name, text in files.items():
            print(f'# {os.path.join(unit_dir(), name)}\n{text}')
        for entry in wanted:
            note = ''
            if os.path.lexists(entry['path']) and os.path.realpath(entry['path']) != os.path.realpath(entry['target']):
                note = f' (the existing file is renamed to {os.path.basename(backup_name(entry["path"], now))} first)'
            print(f'link {entry["path"]} -> {entry["target"]}{note}')
        if not wanted:
            print('no links (bin_links is empty)')
        return 0
    record = read_record()
    done = {e['path']: e for e in record.get('links', [])}
    os.makedirs(unit_dir(), exist_ok=True)
    for name, text in files.items():
        with open(os.path.join(unit_dir(), name), 'w') as fh:
            fh.write(text)
    for entry in wanted:
        path, target = entry['path'], entry['target']
        if os.path.islink(path) and os.path.realpath(path) == os.path.realpath(target):
            print(f'link {path} already points to {target}')
            continue
        backup = None
        if os.path.lexists(path):
            backup = backup_name(path, now)
            os.rename(path, backup)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(target, path)
        done[path] = {'path': path, 'target': target, 'backup': backup}
        print(f'link {path} -> {target}' + (f' (old file kept as {backup})' if backup else ''))
    write_record({'units': [os.path.join(unit_dir(), n) for n in files], 'links': list(done.values()),
                  'installed_at': now})
    codes = [systemctl('daemon-reload'), systemctl('enable', '--now', TIMER)]
    print(f'fallback-mode: timer installed in {unit_dir()}' + ('' if not any(codes) else ' (systemctl failed)'))
    return 0 if not any(codes) else 1


def uninstall() -> int:
    record = read_record()
    if not record:
        print('fallback-mode: nothing recorded as installed')
        return 0
    systemctl('disable', '--now', TIMER)
    for path in record.get('units', []):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    for entry in record.get('links', []):
        path = entry['path']
        if os.path.islink(path) and os.readlink(path) == entry['target']:
            os.remove(path)
            if entry.get('backup') and os.path.lexists(entry['backup']) and not os.path.lexists(path):
                os.rename(entry['backup'], path)
        print(f'link {path} removed' + (f', old file restored' if entry.get('backup') else ''))
    systemctl('daemon-reload')
    try:
        os.remove(record_file())
    except FileNotFoundError:
        pass
    print('fallback-mode: timer and links removed')
    return 0


def run(command: str, cfg: dict, script: str, now: float, print_only: bool = False) -> int:
    return install(cfg, script, now, print_only) if command == 'install' else uninstall()
