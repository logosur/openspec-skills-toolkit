#!/usr/bin/env python3
"""The contract probes of some pieces only, against a throwaway install of the whole toolkit.

    python3 scripts/cloud/contract-probes.py NAME [NAME...]

NAME is a piece (the `piece` of a contract in global/contracts/) or the file name of the script or hook a contract
installs. The toolkit is installed with examples/override-full into a throwaway HOME, with the same clean environment
as examples/override-full/try.sh, and only the probes of those pieces run. The affected-tests selection of
.claude/cloud-tests.json runs it for every changed script, hook, contract or config piece, so a change that breaks its
own contract fails its affected run too, not only the full suite (which probes every piece through try.sh).

A NAME without a contract (a deleted piece, a library) is reported as NO_CONTRACT and skipped; a piece the example
override does not install is reported as NOT_INSTALLED, like the full suite, which does not probe it either.

Exit codes: 0 every probe passed, 1 a probe failed or the install failed, 2 usage.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OVERRIDE = REPO / 'examples' / 'override-full'
SELECTED = 'selected'


def sandbox_env(home):
    """Only what the tools need, every path inside the throwaway HOME (the environment of try.sh)."""
    run_dir = os.path.join(home, 'run')
    tmp = os.path.join(home, 'tmp')
    os.makedirs(run_dir, mode=0o700)
    os.makedirs(tmp)
    user_base = subprocess.run([sys.executable, '-m', 'site', '--user-base'], capture_output=True,
                               text=True).stdout.strip()
    return {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': home, 'TMPDIR': tmp,
            'LANG': os.environ.get('LANG', 'C.UTF-8'), 'XDG_RUNTIME_DIR': run_dir,
            'HEAVY_JOB_DIR': os.path.join(run_dir, 'heavy-job'), 'GIT_CONFIG_GLOBAL': os.devnull,
            'GIT_CONFIG_SYSTEM': os.devnull, 'PYTHONUSERBASE': user_base}


def install_and_probe(names):
    home = tempfile.mkdtemp(prefix='contract-probes-')
    try:
        env = sandbox_env(home)
        target = os.path.join(home, '.claude')
        r = subprocess.run([str(REPO / 'install.sh'), 'install', '--override', str(OVERRIDE), '--target', target],
                           env=env, capture_output=True, text=True)
        if r.returncode != 0:
            print(f'contract-probes: the throwaway install failed (exit {r.returncode})')
            print('\n'.join((r.stdout + r.stderr).rstrip().splitlines()[-30:]))
            return 1
        return subprocess.run([sys.executable, str(Path(__file__).resolve()), '--probe', *names], env=env,
                              cwd=str(REPO)).returncode
    finally:
        shutil.rmtree(home, ignore_errors=True)


def probe(names):
    """Runs inside the sandbox environment, with HOME the throwaway one."""
    sys.path.insert(0, str(REPO))
    from scripts.toolkit import contracts
    from scripts.toolkit.plan import read_manifest
    target = Path(os.environ['HOME']) / '.claude'
    manifest = read_manifest(target)
    installed = manifest.get('files', {})
    wanted, known = set(), set()
    for contract in contracts.load_all():
        for name in names:
            if name in (contract.get('piece'), os.path.basename(contract.get('dest', ''))):
                known.add(name)
                if contract['dest'] in installed:
                    wanted.add(contract['dest'])
                else:
                    print(f'NOT_INSTALLED {name}: examples/override-full does not install {contract["dest"]}')
    for name in names:
        if name not in known:
            print(f'NO_CONTRACT {name}: skipped')
    if not wanted:
        print('contract-probes: 0 probe(s)')
        return 0
    marked = {'files': {dest: {'source': SELECTED if dest in wanted else 'other'} for dest in installed}}
    ran, failures = contracts.run_probes(target, {SELECTED}, marked)
    for failure in failures:
        print(failure.render())
    print(f'contract-probes: {ran} probe(s) of {", ".join(sorted(wanted))}, {len(failures)} failure(s)')
    return 1 if failures else 0


def main(argv):
    if argv[:1] == ['--probe']:
        return probe(argv[1:])
    if not argv or any(a.startswith('-') for a in argv):
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    return install_and_probe(list(dict.fromkeys(argv)))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
