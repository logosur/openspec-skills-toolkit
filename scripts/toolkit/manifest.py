"""`./install.sh manifest`: a machine's parity manifest, and the comparison `doctor --against` makes with it.

The manifest says what this machine has: toolkit commit, a hash of the override (never its content), modules, the hash of
every installed file, the key names of settings.json (never values), which of the toolkit's systemd units are enabled,
the ~/.local/bin entries the override declares, binary versions and the host name. It contains no secret and no file
content, so it can be carried to another machine in the clear. Producing it only reads: nothing is written but the
`--out` file.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
from pathlib import Path

from . import overlay, plan as plan_mod
from .paths import REPO_ROOT

SCHEMA = 1
# Units the toolkit's `services` command (or the pieces it calls) may write.
TOOLKIT_UNITS = ('claude-routines.timer', 'supervisor-watchdog.timer', 'claude-rc.timer', 'claude-sessions-sync.service',
                 'usage-watch.timer', 'fallback-mode.timer')
BINARIES = {'python3': ['--version'], 'git': ['--version'], 'node': ['--version'], 'npm': ['--version'],
            'gh': ['--version'], 'claude': ['--version'], 'jq': ['--version'], 'flock': ['--version'],
            'sqlite3': ['--version'], 'bwrap': ['--version'], 'socat': ['-V'], 'systemctl': ['--version'],
            'docker': ['--version'], 'ddev': ['--version']}
OVERRIDE_PARTS = ('override.yaml', 'files', 'append', 'config', 'hooks', 'settings.json')
# What a new machine must still do by hand: logins and app steps no installer may do (and none holds a secret).
MANUAL_STEPS = (
    'claude auth login (the Claude Code CLI account)',
    'gh auth login (GitHub CLI), if you use it',
    'routines login (`~/.claude/scripts/routines login`: the long-lived token the routines use), if the routines module is installed',
    'sign in to the Claude desktop app with each account, and add the connectors (Gmail, Calendar, Drive...) of each account',
    'create the two desktop-app tasks (`account-switch-resume` and `reanimar-supervisoras`) in the app, if accounts/supervision are installed',
    'rclone OAuth (`rclone config reconnect <remote>:`), if the override declares an rclone backup',
    'sudo loginctl enable-linger $USER, so the timers run without a login',
)


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def override_hash(root: Path | None) -> str | None:
    """One hash of the override's installable content (override.yaml, files, append, config, hooks, settings.json);
    the lock, secrets, backups and archives are not part of it. None when there is no override."""
    if root is None:
        return None
    h = hashlib.sha256()
    for part in OVERRIDE_PARTS:
        base = root / part
        paths = [base] if base.is_file() else (sorted(p for p in base.rglob('*') if p.is_file()) if base.is_dir() else [])
        for path in paths:
            h.update(f'{path.relative_to(root).as_posix()}\0{sha_file(path)}\n'.encode())
    return h.hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.run(['git', '-C', str(REPO_ROOT), *args], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


def binary_version(name: str, args: list[str]) -> str | None:
    """The first line of `NAME --version`, or None when the binary is absent. Version output is not a secret."""
    path = shutil.which(name)
    if not path:
        return None
    try:
        r = subprocess.run([path, *args], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return 'present'
    line = ((r.stdout or r.stderr).strip().splitlines() or ['present'])[0]
    match = re.search(r'\d+(?:\.\d+)+', line)
    return match.group(0) if match else line[:40]


def unit_state(name: str) -> dict | None:
    """{'enabled': bool} from `systemctl --user is-enabled` (read only), or None when systemd cannot be asked."""
    if not shutil.which('systemctl'):
        return None
    try:
        r = subprocess.run(['systemctl', '--user', 'is-enabled', name], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    word = r.stdout.strip()
    if not word and r.returncode != 0:
        return {'enabled': False}
    return {'enabled': word in ('enabled', 'enabled-runtime', 'linked', 'static', 'alias')}


def bin_entries(ov) -> dict:
    home = Path(os.environ.get('HOME') or str(Path.home()))
    out = {}
    for entry in ov.machine.get('bin') or []:
        path = home / '.local' / 'bin' / entry['name']
        info: dict = {'present': path.exists(), 'symlink': path.is_symlink()}
        if path.is_symlink():
            info['target'] = os.readlink(path).replace(str(home), '~')
        if path.is_file():
            info['sha256'] = sha_file(path)
            info['executable'] = os.access(path, os.X_OK)
        out[entry['name']] = info
    return out


def build(target: Path, ov) -> dict:
    installed = plan_mod.read_manifest(target)
    files = {}
    for dest in sorted(installed.get('files') or {}):
        path = target / dest
        files[dest] = sha_file(path) if path.is_file() else None
    settings_path = target / 'settings.json'
    keys: list[str] = []
    try:
        data = json.loads(settings_path.read_text(encoding='utf-8')) if settings_path.is_file() else {}
        keys = sorted(data) if isinstance(data, dict) else []
    except ValueError:
        keys = []
    tools = list((ov.machine.get('tools') or {}))
    versions = {name: binary_version(name, args) for name, args in BINARIES.items()}
    for tool in tools:
        versions.setdefault(tool, binary_version(tool, ['--version']))
    states = {name: unit_state(name) for name in TOOLKIT_UNITS}
    return {
        'schema': SCHEMA,
        'host': socket.gethostname(),
        'platform': f'{platform.system()} {platform.release()}',
        'toolkit': {'commit': _git('rev-parse', 'HEAD') or None, 'dirty': bool(_git('status', '--porcelain')),
                    'installed_version': installed.get('toolkit_version')},
        'override': {'hash': override_hash(ov.root), 'present': ov.root is not None},
        'modules': list(installed.get('modules') or []),
        'files': files,
        'settings_keys': keys,
        'units': {name: s for name, s in states.items() if s is not None},
        'bin': bin_entries(ov),
        'binaries': versions,
    }


def compare(old: dict, new: dict) -> list[tuple[str, str, str]]:
    """(level, what, fix) for every difference between OLD (the other machine's manifest) and NEW (this machine)."""
    out: list[tuple[str, str, str]] = []

    def add(level: str, what: str, fix: str = '') -> None:
        out.append((level, what, fix))

    if old.get('schema') != SCHEMA:
        add('FAIL', f'manifest schema {old.get("schema")!r} is not {SCHEMA}', 'produce it with the same toolkit version')
        return out
    add('OK', f'compared with the manifest of host {old.get("host")} (this one: {new["host"]})')
    a, b = old['toolkit'].get('commit'), new['toolkit'].get('commit')
    if a != b:
        add('WARN', f'toolkit commit differs: {str(a)[:10]} there, {str(b)[:10]} here',
            f'git -C <toolkit> checkout {str(a)[:10]}' if a else '')
    elif new['toolkit'].get('dirty'):
        add('WARN', 'the toolkit checkout here has uncommitted changes', 'commit or discard them')
    else:
        add('OK', 'same toolkit commit')
    if old['override'].get('hash') != new['override'].get('hash'):
        add('WARN', 'the override differs (content hash)', 'copy the other machine\'s override directory, then ./install.sh install')
    else:
        add('OK', 'same override content')
    missing = sorted(set(old['modules']) - set(new['modules']))
    extra = sorted(set(new['modules']) - set(old['modules']))
    if missing:
        add('FAIL', f'modules installed there and not here: {", ".join(missing)}', './install.sh install --modules ' + ','.join(old['modules']))
    if extra:
        add('WARN', f'modules installed here and not there: {", ".join(extra)}', 'drop them from the override modules if unintended')
    if not missing and not extra:
        add('OK', 'same modules')
    gone = sorted(d for d, h in old['files'].items() if d not in new['files'] or new['files'][d] is None)
    differ = sorted(d for d, h in old['files'].items() if new['files'].get(d) and new['files'][d] != h)
    if gone:
        add('FAIL', f'{len(gone)} installed file(s) there are missing here, e.g. {gone[0]}', './install.sh install')
    if differ:
        add('WARN', f'{len(differ)} installed file(s) differ in content, e.g. {differ[0]}', './install.sh drift to see why')
    if not gone and not differ:
        add('OK', f'all {len(old["files"])} installed files are identical')
    keys = sorted(set(old['settings_keys']) - set(new['settings_keys']))
    if keys:
        add('WARN', f'settings keys there and not here: {", ".join(keys)}', 'put them in the override settings.json (defaults or managed) and install')
    else:
        add('OK', 'every settings key of the other machine exists here')
    for name, state in sorted(old.get('units', {}).items()):
        here = new.get('units', {}).get(name)
        if state.get('enabled') and not (here or {}).get('enabled'):
            add('WARN', f'unit {name} is enabled there and not here', './install.sh services --enable')
    for name, info in sorted(old.get('bin', {}).items()):
        here = new.get('bin', {}).get(name, {})
        if info.get('present') and not here.get('present'):
            add('FAIL', f'~/.local/bin/{name} exists there and not here', 'bring it from the other machine (it is not installed by the toolkit)')
        elif info.get('present') and info.get('sha256') and here.get('sha256') != info['sha256']:
            add('WARN', f'~/.local/bin/{name} differs from the other machine', 'copy it again')
    for name, version in sorted(old.get('binaries', {}).items()):
        here = new.get('binaries', {}).get(name)
        if version and not here:
            add('WARN', f'{name} {version} is installed there and missing here', f'install {name}')
        elif version and here and version != here:
            add('WARN', f'{name} is {version} there and {here} here', 'align the versions if behaviour differs')
    return out
