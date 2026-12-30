"""Job: keep the lock files on disk.

The one home of the machine-wide flock and of `<home>/locks/<key>.json`. Who may change a lock is decided by `lock`."""
import fcntl
import glob
import json
import os

from . import util


def paths():
    """The path of every lock file, in name order."""
    return sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json')))


class Store:
    """Exclusive flock on <home>/.flock for the whole read-modify-write."""

    def __enter__(self):
        os.makedirs(os.path.join(util.home(), 'locks'), exist_ok=True)
        self.fh = open(os.path.join(util.home(), '.flock'), 'w')
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()

    @staticmethod
    def path(key):
        return os.path.join(util.home(), 'locks', key + '.json')

    def read(self, key):
        try:
            with open(self.path(key)) as fh:
                return json.load(fh)
        except (FileNotFoundError, ValueError):
            return None

    def write(self, key, owner):
        path = self.path(key)
        tmp = path + '.tmp'
        with open(tmp, 'w') as fh:
            json.dump(owner, fh, indent=2, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, path)

    def delete(self, key):
        try:
            os.remove(self.path(key))
        except FileNotFoundError:
            pass
