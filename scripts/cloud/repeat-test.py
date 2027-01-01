#!/usr/bin/env python3
"""Runs one test file many times while others run beside it, to tell a race that shows once in a while from one that is gone. A green
suite does not: it runs each file once. Not a gate.

The file runs TIMES times, one after another; each neighbour runs again and again until that ends, and what is running then is stopped
and not counted. Each round has a process and a temporary directory of its own, as in `suite_shards.py`. It fills every core on purpose,
so it refuses to run outside a Claude Code cloud session.

Usage: python3 scripts/cloud/repeat-test.py TIMES MODULE [NEIGHBOUR ...]     (modules as `unittest` takes them)
Exit 0 when every counted round passed, 1 when one failed (its last lines are printed), 2 when it cannot run.
"""
import os
import subprocess
import sys
import tempfile
import threading

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TAIL = 40


class Rounds:
    """The rounds of one module: `done` and the output of the ones that failed."""

    def __init__(self, module):
        self.module, self.done, self.failed, self.proc = module, 0, [], None

    def once(self, over=None):
        with tempfile.TemporaryDirectory(prefix='repeat-') as tmp, tempfile.TemporaryFile('w+') as out:
            self.proc = subprocess.Popen([sys.executable, '-m', 'unittest', self.module], cwd=REPO, env=dict(os.environ, TMPDIR=tmp),
                                         stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
            code = self.proc.wait()
            if over is not None and over.is_set():
                return
            self.done += 1
            if code != 0:
                out.seek(0)
                self.failed.append(f'round {self.done}, exit {code}\n' + ''.join(out.readlines()[-TAIL:]))

    def until(self, over):
        while not over.is_set():
            self.once(over)

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()


def main(argv):
    if len(argv) < 2 or not argv[0].isdigit() or int(argv[0]) < 1:
        print(__doc__, file=sys.stderr)
        return 2
    if os.environ.get('CLAUDE_CODE_REMOTE') != 'true':
        print('repeat-test: it fills every core on purpose, so it runs in a cloud session only: cloud-tests request --suite '
              'repeat-slot-release', file=sys.stderr)
        return 2
    subject, beside, over = Rounds(argv[1]), [Rounds(module) for module in argv[2:]], threading.Event()
    threads = [threading.Thread(target=rounds.until, args=(over,)) for rounds in beside]
    for thread in threads:
        thread.start()
    try:
        for _ in range(int(argv[0])):
            subject.once()
    finally:
        over.set()
        for rounds, thread in zip(beside, threads):
            while thread.is_alive():
                rounds.stop()
                thread.join(0.5)
    for rounds in (subject, *beside):
        for text in rounds.failed:
            print(f'--- {rounds.module}: {text}')
    for rounds in (subject, *beside):
        print(f'repeat-test: {rounds.module}: {rounds.done} rounds, {len(rounds.failed)} failed')
    return 1 if any(rounds.failed for rounds in (subject, *beside)) else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
