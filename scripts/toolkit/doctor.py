"""`./install.sh doctor` and `./install.sh manifest`.

doctor answers "will this machine work like the one I configured?": one line per check, `OK|WARN|FAIL <what>: <how to
fix>`, exit 1 when any is a FAIL. It only reads (it runs `--version` probes and read-only `systemctl`/`loginctl` queries,
never sudo and never an install). Which checks apply follows the installed modules, plus what the override declares under
`machine:` (wrappers in ~/.local/bin and the extra tools a backup piece needs).

`doctor --against FILE` also compares this machine with the manifest another machine produced with `manifest --out` and
ends with the steps nothing can do for you (logins).
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import manifest as manifest_mod, overlay, plan as plan_mod, services
from .modules import ManifestError
from .paths import REPO_ROOT, resolve_override, resolve_target


@dataclass
class Check:
    level: str          # OK | WARN | FAIL
    what: str
    fix: str = ''

    def render(self) -> str:
        return f'{self.level:<4} {self.what}' + (f': {self.fix}' if self.fix else '')


# (binary, modules that need it, level when missing, what it is for / how to get it)
BINARY_RULES = (
    ('git', ('*',), 'FAIL', 'install git (apt install git)'),
    ('flock', ('supervision', 'heavy-jobs'), 'WARN', 'util-linux: the shared deploy lock rule runs `flock`; apt install util-linux'),
    ('jq', ('routines',), 'WARN', 'used by routine prompts; apt install jq'),
    ('gh', ('core', 'supervision'), 'WARN', 'GitHub CLI, for PRs and CI; install it, then `gh auth login`'),
    ('sqlite3', ('access',), 'WARN', 'sqlite3 command line, to inspect the mail index; apt install sqlite3'),
    ('node', ('heavy-jobs',), 'WARN', 'the heavy-job classifier and projects with a JS suite use it; install Node.js'),
    ('npm', ('heavy-jobs',), 'WARN', 'installed with Node.js'),
    ('pgrep', ('core',), 'WARN', 'process-kill-gate evaluates kill patterns with it; apt install procps'),
    ('notify-send', ('routines', 'supervision', 'accounts'), 'WARN', 'desktop notices; apt install libnotify-bin'),
    ('systemd-run', ('routines', 'heavy-jobs'), 'WARN', 'each due routine runs as a transient unit; needs systemd'),
    ('bwrap', ('provider-fallback',), 'FAIL', 'the launcher\'s mandatory sandbox; apt install bubblewrap'),
    ('socat', ('provider-fallback',), 'FAIL', 'the launcher\'s mandatory sandbox; apt install socat'),
)
SYSTEMD_MODULES = ('routines', 'supervision', 'usage', 'accounts', 'provider-fallback')


def _has(binary: str) -> bool:
    return shutil.which(binary) is not None


def _run(argv: list[str], timeout: int = 15, env: dict | None = None) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.SubprocessError):
        return None


def userns_ok() -> tuple[bool, str]:
    """Whether bubblewrap can create an unprivileged user namespace here (provider-fallback's sandbox needs it)."""
    r = _run(['bwrap', '--unshare-user', '--ro-bind', '/', '/', 'true'])
    if r is None:
        return False, 'bwrap could not be run'
    return r.returncode == 0, (r.stderr.strip().splitlines() or [''])[-1][:120]


def machine_role_check(target: Path) -> Check:
    """The role of this host (`machine-role` piece, global/scripts/lib/machine_role.py). Standby is on purpose, so it is
    not a problem, but the line says what the machine is not doing."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location('machine_role_for_doctor', REPO_ROOT / 'global' / 'scripts' / 'lib' / 'machine_role.py')
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        values = json.loads((target / 'toolkit' / 'config' / 'machine-role.json').read_text(encoding='utf-8'))
        role, why = helper.resolve_from(values, helper.hostname())
    except Exception:
        return Check('OK', 'machine role: active (no machine-role piece installed, the default)')
    if role == helper.STANDBY:
        return Check('OK', 'machine role: standby (this machine holds the routines, the supervisor wake-ups and locks, the '
                     'provider switch and the remote-control unit; `machine-role set active` changes it)')
    return Check('OK', f'machine role: active ({why})')


def toolkit_checks(target: Path, ov, installed: dict) -> list[Check]:
    mods = set(installed.get('modules') or [])
    out: list[Check] = []

    def need(binary: str, level: str, fix: str) -> None:
        out.append(Check('OK', f'{binary} found') if _has(binary) else Check(level, f'{binary} not found', fix))

    major, minor = sys.version_info[:2]
    out.append(Check('OK', f'python {platform.python_version()}') if (major, minor) >= (3, 10)
               else Check('FAIL', f'python {platform.python_version()} is older than 3.10', 'install Python 3.10 or newer'))
    try:
        import yaml  # noqa: F401
        out.append(Check('OK', 'PyYAML importable'))
    except ImportError:
        out.append(Check('FAIL', 'PyYAML missing', 'apt install python3-yaml (or python3 -m pip install pyyaml)'))
    for binary, wanted, level, fix in BINARY_RULES:
        if '*' in wanted or mods & set(wanted):
            need(binary, level, fix)
    claude_level = 'FAIL' if mods & {'routines', 'provider-fallback'} else 'WARN'
    need('claude', claude_level, 'install the Claude Code CLI, then `claude auth login`')
    if 'access' in mods:
        try:
            import sqlite3  # noqa: F401
            out.append(Check('OK', 'python sqlite3 module importable'))
        except ImportError:
            out.append(Check('FAIL', 'python sqlite3 module missing', 'use a Python built with sqlite3'))
    if 'provider-fallback' in mods and _has('bwrap'):
        ok, why = userns_ok()
        out.append(Check('OK', 'unprivileged user namespaces work (bwrap)') if ok else Check(
            'FAIL', f'bwrap cannot create a user namespace ({why})',
            'on Ubuntu 24.04+ set kernel.apparmor_restrict_unprivileged_userns=0 (sysctl); elsewhere kernel.unprivileged_userns_clone=1'))
    # systemd user session and linger
    needs_systemd = bool(mods & set(SYSTEMD_MODULES))
    session = _has('systemctl') and (_run(['systemctl', '--user', 'show-environment']) or subprocess.CompletedProcess([], 1)).returncode == 0
    if session:
        out.append(Check('OK', 'systemd user session reachable'))
    else:
        out.append(Check('FAIL' if needs_systemd else 'WARN', 'no systemd user session',
                         'log in with a graphical or ssh session (XDG_RUNTIME_DIR, DBUS_SESSION_BUS_ADDRESS); timers need it'))
    state = services.linger_state()
    if needs_systemd or state != 'unknown':
        out.append(Check('OK', 'linger enabled (timers run without a login)') if state == 'yes' else Check(
            'WARN', f'linger is {state}', 'sudo loginctl enable-linger $USER (the installer never runs sudo)'))
    # installed state
    if not installed:
        out.append(Check('FAIL', f'the toolkit is not installed in {target}', './install.sh install'))
        return out
    out.append(Check('OK', f'toolkit installed ({installed.get("toolkit_version", "?")}), modules: {", ".join(sorted(mods))}'))
    # settings: the authorship rule, and the layer
    sp = target / 'settings.json'
    try:
        live = json.loads(sp.read_text(encoding='utf-8')) if sp.is_file() else {}
    except ValueError:
        live = None
        out.append(Check('FAIL', 'settings.json is not valid JSON', 'fix or restore it from ~/.claude/backups/'))
    if isinstance(live, dict) and 'core' in mods:
        attribution = live.get('attribution')
        bad = live.get('includeCoAuthoredBy') is True or attribution is True or (
            isinstance(attribution, dict) and (attribution.get('commit') or attribution.get('pr')))
        if bad:
            out.append(Check('FAIL', 'settings.json turns commit or PR attribution on', 'set attribution.commit/pr to "" and includeCoAuthoredBy to false'))
        elif 'attribution' not in live or 'includeCoAuthoredBy' not in live:
            out.append(Check('WARN', 'settings.json lacks the authorship keys (attribution, includeCoAuthoredBy)', './install.sh install'))
        else:
            out.append(Check('OK', 'settings.json keeps attribution empty and no co-author line'))
    if 'core' in mods:
        out.append(machine_role_check(target))
    # pending changes: files, hooks, settings keys
    try:
        from . import modules as modules_mod
        p = plan_mod.build(target, modules_mod.load_many(list(installed.get('modules') or [])), ov)
        pending = p.counts()
        todo = {k: v for k, v in pending.items() if k in ('create', 'update', 'chmod', 'remove', 'hooks-add', 'settings-keys') and v}
        out.append(Check('WARN', 'an install would change: ' + ', '.join(f'{k} {v}' for k, v in sorted(todo.items())), './install.sh install')
                   if todo else Check('OK', 'files, hooks and settings keys match toolkit + override'))
    except (ManifestError, overlay.OverrideError) as exc:
        out.append(Check('FAIL', f'cannot plan an install: {exc}', 'fix the override'))
    out.extend(skill_lint_checks(target, mods))
    # services
    for e in services.collect(target, ov, installed):
        if e.skip:
            out.append(Check('WARN', f'service {e.name} not generated: {e.skip}'))
            continue
        names = list(e.units) if e.kind == 'own' else {'claude-sessions-sync': ['claude-sessions-sync.service'],
                                                       'usage-watch': ['usage-watch.timer'],
                                                       'fallback-mode': ['fallback-mode.timer']}.get(e.name, [])
        for name in names:
            path = services.unit_dir() / name
            driven_by_timer = name.endswith('.service') and e.kind == 'own' and name not in e.resident    # a oneshot: written is enough
            if not path.is_file():
                out.append(Check('WARN', f'unit {name} is not written', './install.sh services --enable'))
            elif driven_by_timer:
                out.append(Check('OK', f'unit {name} written'))
            else:
                st = manifest_mod.unit_state(name)
                out.append(Check('OK', f'unit {name} enabled') if st and st['enabled'] else Check(
                    'WARN', f'unit {name} is written but not enabled', './install.sh services --enable'))
    # override declarations
    home = Path(os.environ.get('HOME') or str(Path.home()))
    for entry in ov.machine.get('bin') or []:
        path = home / '.local' / 'bin' / entry['name']
        if not path.exists():
            out.append(Check('FAIL', f'~/.local/bin/{entry["name"]} is missing (declared by the override{": " + entry["why"] if entry.get("why") else ""})',
                             'bring it from the other machine; the toolkit does not install it'))
        elif not os.access(path, os.X_OK):
            out.append(Check('FAIL', f'~/.local/bin/{entry["name"]} is not executable', f'chmod +x {path}'))
        else:
            out.append(Check('OK', f'~/.local/bin/{entry["name"]} present'))
        for req in entry['requires']:
            real = Path(os.path.expanduser(req.replace('$HOME', str(home))))
            if not real.exists():
                out.append(Check('WARN', f'{req} is missing, so the {entry["name"]} wrapper silently skips what it guards',
                                 'bring it from the other machine'))
            else:
                out.append(Check('OK', f'{req} present'))
    for tool, why in sorted((ov.machine.get('tools') or {}).items()):
        out.append(Check('OK', f'{tool} found') if _has(tool) else Check(
            'FAIL', f'{tool} not found (declared by the override{": " + why if why else ""})', f'install {tool}'))
    for w in ov.warnings:
        out.append(Check('WARN', w))
    return out


def skill_lint_checks(target: Path, mods: set[str]) -> list[Check]:
    """The supervision skill as installed (an override may shadow it): its core must stay under the part the app keeps
    after a compaction, and no file may keep text a fix replaced. Only the long self-test ran this before."""
    lint = target / 'scripts' / 'supervisor-lock'
    skill = target / 'skills' / 'supervisa-sesiones' / 'SKILL.md'
    if 'supervision' not in mods or not lint.is_file() or not skill.is_file():
        return []
    roots = [skill.parent, target / 'rules', target / 'commands' / 'supervisa-sesiones.md']
    env = dict(os.environ, SUPERVISOR_SKILL_FILE=str(skill), SUPERVISOR_LINT_ROOTS=os.pathsep.join(map(str, roots)))
    r = _run([sys.executable, str(lint), 'skill-lint'], timeout=30, env=env)
    if r is None:
        return [Check('WARN', 'could not run supervisor-lock skill-lint', f'{lint} skill-lint')]
    if r.returncode == 0:
        return [Check('OK', 'supervision skill passes skill-lint')]
    problems = [line for line in r.stdout.splitlines() if line.strip() and not line.startswith('SKILL_LINT')]
    return [Check('FAIL', f'supervision skill fails skill-lint: {problem}',
                  'shorten the core or move the detail to reference/ (in your override if it shadows the skill), then install')
            for problem in problems or [(r.stdout + r.stderr).strip()[:200] or f'exit {r.returncode}']]


def cmd_doctor(args) -> int:
    target = resolve_target(args.target)
    ov = overlay.load(resolve_override(args.override))
    installed = plan_mod.read_manifest(target)
    checks = toolkit_checks(target, ov, installed)
    if args.against:
        try:
            old = json.loads(Path(args.against).read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            print(f'ERROR cannot read the manifest {args.against}: {exc}', file=sys.stderr)
            return 2
        checks += [Check(*c) for c in manifest_mod.compare(old, manifest_mod.build(target, ov))]
    for c in checks:
        print(c.render())
    fails = sum(c.level == 'FAIL' for c in checks)
    warns = sum(c.level == 'WARN' for c in checks)
    print(f'doctor: {len(checks)} check(s), {fails} FAIL, {warns} WARN')
    if args.against or args.manual:
        print('manual steps nothing here can do for you:')
        for step in manifest_mod.MANUAL_STEPS:
            print(f'  - {step}')
    return 1 if fails else 0


def cmd_manifest(args) -> int:
    target = resolve_target(args.target)
    ov = overlay.load(resolve_override(args.override))
    text = json.dumps(manifest_mod.build(target, ov), indent=2, sort_keys=True) + '\n'
    if args.out:
        out = Path(args.out).expanduser()
        if out.resolve().is_relative_to(target.resolve()):
            print(f'ERROR --out must be outside {target}: a manifest is not part of the install', file=sys.stderr)
            return 2
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding='utf-8')
        print(f'wrote {out}')
    else:
        sys.stdout.write(text)
    return 0


def register(sub, common) -> None:
    d = sub.add_parser('doctor', help='check this machine: dependencies, services, wrappers; --against FILE compares with another machine')
    d.add_argument('--target')
    d.add_argument('--override')
    d.add_argument('--against', metavar='FILE', help='a manifest made by `manifest --out` on the other machine')
    d.add_argument('--manual', action='store_true', help='also list the manual steps (always listed with --against)')
    d.set_defaults(func=cmd_doctor)
    m = sub.add_parser('manifest', help='write this machine\'s parity manifest (no secrets, no file content)')
    m.add_argument('--target')
    m.add_argument('--override')
    m.add_argument('--out', metavar='FILE', help='write here instead of stdout (outside the Claude dir)')
    m.set_defaults(func=cmd_manifest)
