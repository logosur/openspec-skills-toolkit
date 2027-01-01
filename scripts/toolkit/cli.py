"""Command line: ./install.sh <command> [options]."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

from . import apply as apply_mod
from . import deps, modules, overlay, plan as plan_mod
from .modules import ManifestError
from .overlay import OverrideError
from .paths import REPO_ROOT, resolve_override, resolve_target
from .settings_merge import SettingsError

from .modules import DEFAULT_MODULES  # noqa: E402


def toolkit_version() -> str:
    try:
        return subprocess.run(['git', '-C', str(REPO_ROOT), 'describe', '--always', '--dirty'],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def _common(ap: argparse.ArgumentParser) -> None:
    ap.add_argument('--target', help='Claude dir (default: $CLAUDE_CONFIG_DIR or ~/.claude)')
    ap.add_argument('--override', help='override dir (default: $CLAUDE_TOOLKIT_OVERRIDE or ~/.config/claude-toolkit; "" for none)')
    ap.add_argument('--modules', help=f'comma-separated modules (default: override.yaml or {",".join(DEFAULT_MODULES)})')


def _context(args):
    target = resolve_target(args.target)
    ov = overlay.load(resolve_override(args.override))
    # --modules > the override's choice > what the last install put there > the defaults: a plain re-run must
    # never drop an opt-in module the user installed on purpose.
    installed = plan_mod.read_manifest(target).get('modules')
    names = args.modules.split(',') if args.modules else (ov.modules or installed or DEFAULT_MODULES)
    mods = modules.load_many(names)
    return target, ov, mods


def print_plan(p: plan_mod.Plan, verbose: bool) -> None:
    print(f'target   {p.target}')
    print(f'modules  {", ".join(p.modules)}')
    for a in p.actions:
        if a.kind == 'unchanged' and not verbose:
            continue
        src = f' [{a.desired.source}]' if a.desired else ''
        flag = '  (edited in place, backup first)' if a.edited else ('  (backup first)' if a.backup else '')
        print(f'{a.kind:<11} {a.dest}{src}{flag}')
    for rec in p.hooks_to_add:
        print(f'hook-add    {rec["event"]} {rec.get("matcher") or "*"} -> {rec["hook"]["command"]}')
    for event, cmd, old, new in p.hook_result.get('retarget', []):
        print(f'hook-set    {event} {old or "*"} -> {new or "*"} for {cmd}  (matcher updated in place)')
    for event, cmd, matcher in p.hook_result.get('drop', []) + p.hook_result.get('dedupe', []):
        print(f'hook-drop   {event} {matcher or "*"} for {cmd}  (stale or duplicate entry the toolkit wrote)')
    for ch in p.settings_changes:
        print(f'{"setting-" + ch.op:<11} {ch.label()}  (settings.json{", replaces the live value" if ch.op == "set" else ""})')
    for w in p.warnings:
        print(f'WARN {w}')
    c = p.counts()
    print('summary  ' + ', '.join(f'{k} {v}' for k, v in sorted(c.items())))
    for note in p.notes:
        print(f'note     {note}')


def report_access_setup(p: plan_mod.Plan) -> None:
    """End an install of the `access` module with what its configuration still misses. It reads the planned config
    values with the repository's own code: no installed piece runs and nothing is written. It never changes the exit
    code: whatever goes wrong becomes one note."""
    if 'access' not in p.modules:
        return
    try:
        lib = str(REPO_ROOT / 'global' / 'scripts' / 'lib')
        sys.path.insert(0, lib)
        try:
            from access import output, setup_check
        finally:
            sys.path.remove(lib)
        lines = [output.clip(f'{piece}: missing {one["setting"]} ({one["why"]})')
                 for piece in setup_check.PIECES
                 for one in setup_check.missing_items(piece, p.configs.get(piece, {}))]
        if lines:
            for line in lines:
                print(f'access   {line}')
            print(f'access   set it up with `{p.target / "scripts" / "access-setup"}` (--skip records that you will not)')
    except Exception as exc:  # noqa: BLE001  (a report must not fail an install; the type alone: no config value)
        print(f'note     the access setup was not checked ({type(exc).__name__})')


def report_standing_orders(p: plan_mod.Plan) -> None:
    """End an install with the orders of his that are not in force (`standing-orders check` of what was just installed). It never
    changes the exit code: the files are in place, and the line says what to put right."""
    script = p.target / 'scripts' / 'standing-orders'
    if not (p.configs.get('standing-orders') or {}).get('orders') or not script.is_file():
        return
    try:
        out = subprocess.run([sys.executable, str(script), 'check'], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                             env=dict(os.environ, CLAUDE_TOOLKIT_CONFIG_DIR=str(p.target / 'toolkit' / 'config')))
        lines = [x for x in out.stdout.splitlines() if x.startswith('ORDERUNMET')]
        broken = out.returncode not in (0, 1)
    except (OSError, subprocess.SubprocessError):
        lines, broken = [], True
    for line in lines:
        print(f'WARN {line}')
    if broken:
        print('WARN the standing orders could not be checked: run `standing-orders check`')
    elif not lines:
        print('orders   every standing order is in force')


def _record_bases(p: plan_mod.Plan, ov) -> None:
    from . import drift
    added = drift.record_bases(ov.root, p.desired)
    if added:
        print(f'lock     recorded the toolkit base of {len(added)} override file(s) in {ov.root / drift.LOCK}')


def cmd_install(args) -> int:
    target, ov, mods = _context(args)
    errors, warnings = deps.check(mods)
    for w in warnings:
        print(f'WARN {w}')
    if errors:
        for e in errors:
            print(f'ERROR {e}')
        return 2
    p = plan_mod.build(target, mods, ov)
    print_plan(p, args.verbose)
    edited = p.edited()
    if edited and not args.overwrite_edited:
        print(f'{"note    " if args.dry_run else "install refused:"} {len(edited)} file(s) written by the last install '
              'were edited in place since; replacing them would lose those edits:')
        for dest in edited:
            print(f'  {dest}')
        print('Keep an edit with `pull <path>` (it moves into the override) or put it in the toolkit, or rerun with '
              '--overwrite-edited (each one is copied to the backups folder first).')
        if not args.dry_run:
            return 4
    from . import behavior_check
    findings, inventory = behavior_check.install_gate(target)
    for f in findings:
        if f.level != 'WARN' or args.verbose:
            print(f.render())
    if behavior_check.red(findings):
        print(f'{"note    " if args.dry_run else "install refused:"} a behaviour that worked before is no longer protected '
              '(lines RED above; scripts/toolkit/behaviors/README.md says how to fix it, or how the developer waives it)')
        if not args.dry_run:
            return 5
    if args.dry_run:
        print('dry run: nothing written')
        return 0
    if not p.changes() and p.previous:
        print('already installed: nothing to do')
        # Nothing to install: no process, and a write only when the snapshot is missing or stale (the version is the
        # one of the install that put these files there, read from its manifest).
        if not behavior_check.snapshot_current(target, inventory):
            behavior_check.record_snapshot(target, inventory, p.previous.get('toolkit_version') or 'unknown')
        _record_bases(p, ov)
        report_access_setup(p)
        report_standing_orders(p)
        return 0
    from . import contracts
    replaced = {d for d, x in p.desired.items() if x.source.startswith('override')}
    if replaced & {c['dest'] for c in contracts.load_all()}:
        ran, failures = contracts.check_plan_in_sandbox(p, {'override', 'override-extra'})
        for f in failures:
            print(f.render())
        if failures and not args.allow_contract_failures:
            print('install refused: a piece provided by the override breaks its contract (--allow-contract-failures to force)')
            return 3
    target.mkdir(parents=True, exist_ok=True)
    apply_mod.install(p, toolkit_version())
    behavior_check.record_snapshot(target, inventory, toolkit_version())
    print(f'installed into {target}')
    _record_bases(p, ov)
    report_access_setup(p)
    report_standing_orders(p)
    return 0


def cmd_uninstall(args) -> int:
    target = resolve_target(args.target)
    from .behavior_check import SNAPSHOT_REL
    snapshot = target / SNAPSHOT_REL
    if snapshot.is_file() and apply_mod.read_manifest(target):
        print(f'remove    {SNAPSHOT_REL}')
        if not args.dry_run:
            snapshot.unlink()
    for line in apply_mod.uninstall(target, dry_run=args.dry_run):
        print(line)
    if args.dry_run:
        print('dry run: nothing written')
    return 0


def cmd_status(args) -> int:
    target, ov, mods = _context(args)
    p = plan_mod.build(target, mods, ov)
    m = p.previous
    print(f'target     {target}')
    print(f'override   {ov.root or "(none)"}')
    print(f'installed  {m.get("toolkit_version", "no") if m else "no"} {m.get("installed_at", "") if m else ""}')
    print('pending    ' + (', '.join(f'{k} {v}' for k, v in sorted(p.counts().items())) if p.changes() else 'nothing'))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='install.sh', description='Install and maintain the global Claude Code toolkit.')
    sub = ap.add_subparsers(dest='command', required=True)
    p_install = sub.add_parser('install', help='install or update the toolkit')
    _common(p_install)
    p_install.add_argument('--dry-run', action='store_true')
    p_install.add_argument('-v', '--verbose', action='store_true')
    p_install.add_argument('--allow-contract-failures', action='store_true')
    p_install.add_argument('--overwrite-edited', action='store_true',
                           help='replace files edited in place since the last install (backed up first)')
    p_install.set_defaults(func=cmd_install)
    p_un = sub.add_parser('uninstall', help='remove what the last install wrote and restore backups')
    p_un.add_argument('--target')
    p_un.add_argument('--dry-run', action='store_true')
    p_un.set_defaults(func=cmd_uninstall)
    p_status = sub.add_parser('status', help='what is installed and what an install would change')
    _common(p_status)
    p_status.set_defaults(func=cmd_status)
    try:
        from . import contracts, doctor, drift, equivalence, services  # noqa: F401  (optional commands)
        contracts.register(sub, _common)
        services.register(sub, _common)
        doctor.register(sub, _common)
        drift.register(sub, _common)
        equivalence.register(sub, _common)
    except ImportError:
        pass
    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (ManifestError, OverrideError, SettingsError) as exc:
        print(f'ERROR {exc}', file=sys.stderr)
        return 2
