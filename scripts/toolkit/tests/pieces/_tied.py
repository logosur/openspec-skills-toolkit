"""A process a test starts in a session of its own, tied to the life of the test.

`start_new_session=True` keeps a signal to the test away from what it started, and the other way round. But a test process
that is killed (the limit of a shard, a `timeout`, a closed terminal) runs no clean-up, and what it had started stayed
behind for minutes or hours, holding memory and looking like work of somebody. Here the kernel sends SIGTERM to the process
when the thread that started it ends, whatever ended it: so never start one from a thread that ends before the test."""
import ctypes
import os
import signal
import subprocess

PR_SET_PDEATHSIG = 1
_LIBC = ctypes.CDLL(None, use_errno=True)      # loaded here: between fork and exec nothing may be imported


def tied_popen(argv, **kwargs):
    """`subprocess.Popen` in a session of its own that gets SIGTERM when this process dies."""
    parent = os.getpid()

    def tie():
        _LIBC.prctl(PR_SET_PDEATHSIG, int(signal.SIGTERM), 0, 0, 0)
        if os.getppid() != parent:             # it died between the fork and the line above
            os.kill(os.getpid(), signal.SIGTERM)
    return subprocess.Popen(argv, start_new_session=True, preexec_fn=tie, **kwargs)
