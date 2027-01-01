"""A `systemd-run` that only records its arguments, for the tests of account-switch: its timers are real `systemd --user`
units otherwise, which outlive the test and run the code under test later."""
import os
import shutil
import tempfile
from unittest import mock


def no_units(case):
    """Put the stand-in first on the PATH of this process and of what it starts, for the life of `case`; its calls are the
    lines of `case.units_log`. Returns that PATH."""
    folder = tempfile.mkdtemp(prefix='no-units-')
    case.addCleanup(shutil.rmtree, folder, True)
    case.units_log = os.path.join(folder, 'calls')
    path = os.path.join(folder, 'systemd-run')
    with open(path, 'w') as fh:
        fh.write(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{case.units_log}"\n')
    os.chmod(path, 0o755)
    patch = mock.patch.dict(os.environ, {'PATH': folder + os.pathsep + os.environ.get('PATH', os.defpath)})
    patch.start()
    case.addCleanup(patch.stop)
    return os.environ['PATH']
