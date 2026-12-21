#!/usr/bin/env python3
"""Read-only probe: does this machine have what a test of `systemd-oomd` needs? It only looks and prints; it creates no
memory pressure, starts nothing and changes nothing. Meant for a cloud runner (suite `oomd-probe`), to settle whether a
pressure test of oomd can run there. Not a gate.

It reports three facts, one `oomd-probe <key>: <value>` line each, then a one-line `oomd-probe summary:` that is also
the last line (a cloud runner keeps only the end of the log):
  - `user-manager`: whether a systemd user manager answers (`systemctl --user is-system-running`);
  - `psi-memory`: whether `/proc/pressure/memory` can be read, and its first line;
  - `oomd`: whether `systemd-oomd` answers `oomctl dump` (at most 40 lines of it are shown).

A fact is `yes`, `no` (the thing is not there) or `unmeasured` (it could not be looked at: a timeout, a permission
error, an unexpected failure). Exit status: 0 whatever the facts are, 3 when any fact is unmeasured.

Usage: python3 scripts/cloud/oomd-probe.py
"""
import errno
import os
import subprocess
import sys

DUMP_LINES = 40
TIMEOUT_S = 15


def say(key, value):
    print('oomd-probe %s: %s' % (key, value), flush=True)


def run(cmd):
    """(returncode, stdout+stderr) of a command; (None, reason) when it is absent or could not run."""
    try:
        done = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, timeout=TIMEOUT_S)
    except FileNotFoundError:
        return None, 'absent'
    except subprocess.TimeoutExpired:
        return None, 'timeout'
    except OSError as exc:
        return None, 'oserror %s' % errno.errorcode.get(exc.errno, exc.errno)
    return done.returncode, done.stdout


def user_manager():
    code, out = run(['systemctl', '--user', 'is-system-running'])
    if code is None:
        return ('no', 'no systemctl') if out == 'absent' else ('unmeasured', out)
    state = out.strip().splitlines()[-1] if out.strip() else ''
    if state in ('running', 'degraded', 'starting', 'stopping', 'maintenance', 'initializing'):
        return 'yes', state
    return 'no', state or 'no answer (exit %s)' % code


def psi_memory():
    try:
        with open('/proc/pressure/memory') as handle:
            return 'yes', handle.readline().strip()
    except FileNotFoundError:
        return 'no', 'no /proc/pressure/memory'
    except OSError as exc:
        return 'unmeasured', 'oserror %s' % errno.errorcode.get(exc.errno, exc.errno)


def oomd():
    code, out = run(['oomctl', 'dump'])
    if code is None:
        return ('no', 'no oomctl') if out == 'absent' else ('unmeasured', out)
    if code == 0:
        return 'yes', '\n'.join(out.splitlines()[:DUMP_LINES])
    return 'no', 'oomctl dump exit %s: %s' % (code, ' '.join(out.split())[:160])


def main():
    facts = {}
    for key, fn in (('user-manager', user_manager), ('psi-memory', psi_memory), ('oomd', oomd)):
        try:
            facts[key] = fn()
        except Exception as exc:   # a probe never crashes: an unexpected failure is "could not measure"
            facts[key] = ('unmeasured', 'unexpected %s' % type(exc).__name__)
        verdict, detail = facts[key]
        say(key, verdict)
        for line in detail.splitlines() or ['']:
            say(key + '-detail', line)
    unmeasured = [key for key, (verdict, _) in facts.items() if verdict == 'unmeasured']
    summary = ' '.join('%s=%s' % (key, facts[key][0]) for key in facts)
    print('oomd-probe summary: %s%s' % (summary, ' (could not measure: %s)' % ', '.join(unmeasured) if unmeasured else ''))
    return 3 if unmeasured else 0


if __name__ == '__main__':
    sys.exit(main())
