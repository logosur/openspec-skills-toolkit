"""Contracts for replaceable pieces (Liskov): probes run against the installed file.

global/contracts/<piece>.yaml:
  piece: heavy-job-gate
  dest: hooks/heavy-job-gate
  config: supervision          # config piece it reads, when not named like the piece
  kind: hook | cli
  probes:
    - name: unrelated command passes
      args: []                 # extra argv (cli)
      stdin: {...}             # JSON written to stdin (hooks)
      stdin_raw: "text"        # or raw text written to stdin
      env: {KEY: value}        # extra environment
      corrupt_config: true     # point CLAUDE_TOOLKIT_CONFIG_DIR at a corrupt config
      repo: demo-repo          # run inside a throwaway git repository of this name (kept across the probes of one
                               # contract, so a later probe sees what an earlier one wrote), with an empty toolkit config
      config_json: {...}       # with `repo`: the content of the piece's own config file for this probe
      files: {path: content}   # files written before the probe, under the contract's scratch folder (a relative path
                               # that stays inside it); a string is written as is, anything else as JSON. Placeholders
                               # in paths and contents, in `env` values and in `stdin`: {dir} the scratch folder,
                               # {repo} the probe's repository (both real paths), {now} the current time in ISO 8601,
                               # {now_utc} the same instant as UTC with a trailing Z (the form of a transcript's
                               # timestamps), {uid} the user's numeric id
      exit: [0]
      stdout: empty | json | empty-or-json | any
      contains: text           # optional substring of stdout (or a list of them: all must occur)
      stderr_contains: text    # optional substring of stderr

Pieces are executed only inside a sandbox HOME (paths.is_sandbox): they resolve ~/.claude
through HOME, so running them against a real HOME would touch real state. Probes also drop every variable that could
point a piece at state outside it (STATE_VARIABLES): what a probe needs, it sets in `env`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .paths import REPO_ROOT, is_sandbox

CONTRACTS_DIR = REPO_ROOT / 'global' / 'contracts'
CONFIG_DEFAULTS = REPO_ROOT / 'global' / 'config'


# Variables that can point a piece at the machine's own state: a probe never inherits them (it sets what it needs in `env`).
STATE_VARIABLES = ('SUPERVISOR_', 'ASK_GATE', 'ASK_QUEUE', 'CLOUD_TESTS_', 'ACCOUNT_SWITCH', 'PROJECT_PAUSE',
                   'CROSS_PROJECT_GATE_', 'CLAUDE_TOOLKIT_', 'CLAUDE_CODE_', 'CLAUDE_CONFIG_DIR', 'FALLBACK_', 'XDG_')


@dataclass
class Failure:
    piece: str
    probe: str
    detail: str

    def render(self) -> str:
        return f'FAIL {self.piece}: {self.probe}: {self.detail}'


def load_all() -> list[dict]:
    out = []
    for path in sorted(CONTRACTS_DIR.glob('*.yaml')):
        data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
        data['_file'] = path.name
        out.append(data)
    return out


def _argv(path: Path) -> list[str]:
    head = path.read_bytes()[:128]
    if head.startswith(b'#!') and b'python' in head.split(b'\n', 1)[0]:
        return [sys.executable, str(path)]
    if head.startswith(b'#!'):
        return [str(path)]
    return [sys.executable, str(path)] if path.suffix in ('', '.py') else ['bash', str(path)]


def _stdout_ok(kind: str, out: str) -> bool:
    text = out.strip()
    if kind == 'any':
        return True
    if kind == 'empty':
        return text == ''
    if text == '':
        return kind == 'empty-or-json'
    try:
        json.loads(text)
        return kind in ('json', 'empty-or-json')
    except ValueError:
        return False


def _repo(parent: Path, name: str) -> Path:
    """A git repository called NAME under PARENT, created on first use (no commit needed: nothing here commits)."""
    path = parent / name
    if not path.is_dir():
        path.mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(path)], check=True, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull))
    return path


def _expand(value, places: dict):
    """`value` with every `{dir}`, `{repo}`, `{now}`, `{now_utc}` and `{uid}` of its strings replaced, through lists and objects."""
    if isinstance(value, str):
        for name, text in places.items():
            value = value.replace('{' + name + '}', text)
        return value
    if isinstance(value, list):
        return [_expand(item, places) for item in value]
    if isinstance(value, dict):
        return {key: _expand(item, places) for key, item in value.items()}
    return value


def _write_probe_files(probe: dict, folder: Path, places: dict) -> str:
    """Write the `files` of a probe under FOLDER; '' when done, else why a path was refused."""
    root = folder.resolve()
    for rel, content in (probe.get('files') or {}).items():
        rel = _expand(rel, places)
        target = (root / rel).resolve() if not Path(rel).is_absolute() else Path(rel)
        if Path(rel).is_absolute() or root not in target.parents:
            return f'files: {rel!r} must be a relative path inside the contract scratch folder'
        target.parent.mkdir(parents=True, exist_ok=True)
        content = _expand(content, places)
        target.write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')
    return ''


def _default_config_dir(scratch: Path, number: int, piece: str, probe: dict) -> Path:
    """A config dir of its own for one probe: the toolkit's shipped defaults, plus the probe's `config_json` for its
    piece. A probe never reads the machine's installed config, so a value the override tuned (a switch turned on, a
    threshold, a price table) cannot make a contract probe fail: verify then answers "does the piece keep its
    contract" and not "does this machine still have the defaults"."""
    path = scratch / f'config-{number}'
    shutil.copytree(CONFIG_DEFAULTS, path)
    if probe.get('config_json') is not None:
        (path / f'{piece}.json').write_text(json.dumps(probe['config_json']))
    return path


def run_probes(target: Path, only_sources: set[str] | None = None, manifest: dict | None = None) -> tuple[int, list[Failure]]:
    if not is_sandbox(target):
        raise RuntimeError(f'refusing to execute pieces: HOME is not a sandbox or {target} is not $HOME/.claude')
    files = (manifest or {}).get('files', {})
    failures, ran = [], 0
    corrupt = Path(tempfile.mkdtemp(prefix='toolkit-corrupt-config-'))
    scratch = Path(tempfile.mkdtemp(prefix='toolkit-contract-'))
    try:
        for contract in load_all():
            dest = contract['dest']
            if only_sources is not None and files.get(dest, {}).get('source') not in only_sources:
                continue
            path = target / dest
            if not path.is_file():
                continue
            for name in os.listdir(corrupt):
                os.unlink(corrupt / name)
            (corrupt / f'{contract.get("config", contract["piece"])}.json').write_text('{not json')
            repos = scratch / contract['piece']
            for probe in contract.get('probes') or []:
                ran += 1
                base = {k: v for k, v in os.environ.items() if not k.startswith(STATE_VARIABLES)}
                cwd = Path(os.environ['HOME'])
                if probe.get('repo'):
                    cwd = _repo(repos, probe['repo'])
                places = {'dir': os.path.realpath(repos), 'repo': os.path.realpath(cwd),
                          'now': datetime.now().astimezone().isoformat(timespec='seconds'),
                          'now_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z'), 'uid': str(os.getuid())}
                env = dict(base, **{k: _expand(str(v), places) for k, v in (probe.get('env') or {}).items()})
                if probe.get('repo'):
                    config = repos / 'config'
                    shutil.rmtree(config, ignore_errors=True)
                    config.mkdir(parents=True)
                    if probe.get('config_json') is not None:
                        (config / f'{contract.get("config", contract["piece"])}.json').write_text(json.dumps(probe['config_json']))
                    env.update(CLAUDE_TOOLKIT_CONFIG_DIR=str(config), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
                elif not probe.get('corrupt_config') and 'CLAUDE_TOOLKIT_CONFIG_DIR' not in (probe.get('env') or {}):
                    env['CLAUDE_TOOLKIT_CONFIG_DIR'] = str(_default_config_dir(
                        scratch, ran, contract.get('config', contract['piece']), probe))
                if probe.get('corrupt_config'):
                    env['CLAUDE_TOOLKIT_CONFIG_DIR'] = str(corrupt)
                if probe.get('files'):
                    refused = _write_probe_files(probe, repos, places)
                    if refused:
                        failures.append(Failure(contract['piece'], probe['name'], refused))
                        continue
                stdin = _expand(probe['stdin_raw'], places) if 'stdin_raw' in probe else (
                    json.dumps(_expand(probe['stdin'], places)) if 'stdin' in probe else '')
                try:
                    r = subprocess.run(_argv(path) + [str(a) for a in probe.get('args') or []], input=stdin,
                                       capture_output=True, text=True, env=env, timeout=probe.get('timeout', 30),
                                       cwd=str(cwd))
                except subprocess.TimeoutExpired:
                    failures.append(Failure(contract['piece'], probe['name'], 'timed out'))
                    continue
                if r.returncode not in probe.get('exit', [0]):
                    failures.append(Failure(contract['piece'], probe['name'],
                                            f'exit {r.returncode} not in {probe.get("exit", [0])}; {r.stderr.strip()[:200]}'))
                elif not _stdout_ok(probe.get('stdout', 'any'), r.stdout):
                    failures.append(Failure(contract['piece'], probe['name'], f'stdout is not {probe.get("stdout")}: {r.stdout.strip()[:200]!r}'))
                else:
                    wanted = probe.get('contains') or []
                    missing = [t for t in ([wanted] if isinstance(wanted, str) else wanted) if t not in r.stdout]
                    if missing:
                        failures.append(Failure(contract['piece'], probe['name'], f'stdout lacks {missing[0]!r}'))
                    elif probe.get('stderr_contains') and probe['stderr_contains'] not in r.stderr:
                        failures.append(Failure(contract['piece'], probe['name'],
                                                f'stderr lacks {probe["stderr_contains"]!r}: {r.stderr.strip()[:200]!r}'))
    finally:
        shutil.rmtree(corrupt, ignore_errors=True)
        shutil.rmtree(scratch, ignore_errors=True)
    return ran, failures


def check_plan_in_sandbox(plan, only_sources: set[str]) -> tuple[int, list[Failure]]:
    """Install PLAN's desired files into a throwaway HOME and probe the pieces from ONLY_SOURCES."""
    from .apply import write_atomic
    tmp = Path(tempfile.mkdtemp(prefix='toolkit-contracts-'))
    old_home = os.environ.get('HOME')
    try:
        target = tmp / '.claude'
        for dest, d in plan.desired.items():
            write_atomic(target / dest, d.content, d.mode)
        manifest = {'files': {dest: {'source': d.source} for dest, d in plan.desired.items()}}
        os.environ['HOME'] = str(tmp)
        return run_probes(target, only_sources, manifest)
    finally:
        if old_home is not None:
            os.environ['HOME'] = old_home
        shutil.rmtree(tmp, ignore_errors=True)


def cmd_verify(args) -> int:
    from .paths import resolve_target
    from .plan import read_manifest
    target = resolve_target(args.target)
    try:
        ran, failures = run_probes(target, None, read_manifest(target))
    except RuntimeError as exc:
        print(f'ERROR {exc}')
        return 2
    for f in failures:
        print(f.render())
    print(f'verify: {ran} probe(s), {len(failures)} failure(s)')
    return 1 if failures else 0


def register(sub, common) -> None:
    p = sub.add_parser('verify', help='run the contract probes of installed pieces (sandbox HOME only)')
    p.add_argument('--target')
    p.set_defaults(func=cmd_verify)
