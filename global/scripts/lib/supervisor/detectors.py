"""Job: keep the failure of one detector from reaching the others.

A detector is a plain function that returns its line, its lines or nothing. One `Round` is one poll: what a detector raises
becomes `WATCHFAIL <detector> <error class>`, never silence. The line carries no text of the error, which may quote a
conversation. `KeyboardInterrupt` is not caught: it is the way to stop the watcher."""
import sys
import traceback

from . import signals, told, util


REPEAT_S = 120 * 60   # a failure that lasts is told again this often
_RUNNING = []         # (detector, round) of each detector now running, innermost last


class Undeclared(Exception):
    """A detector printed a signal that the table gives to another one."""


def running():
    """True inside a detector. A function that hooks or commands also call swallows its failure only outside one."""
    return bool(_RUNNING)


def failed(error):
    """A secondary question of the running detector failed: it goes on with its own answer, and the failure is told."""
    if _RUNNING:
        name, found = _RUNNING[-1]
        found.log_failure(name, error)


def raise_or_log(what):
    """In the `except` of a function that hooks or commands also call: the failure goes on to the runner inside a
    detector, and is written down outside one."""
    if _RUNNING:
        raise
    util.hook_log('wait-errors.log', f'{what} failed: ' + repr(sys.exc_info()[1])[:300])


class Round:
    def __init__(self, key):
        self.key, self.lines, self.failures = key, [], {}
        self.saves, self.origin = {}, {}

    def log_failure(self, name, error):
        trace = ''.join(traceback.format_exception(type(error), error, error.__traceback__)).rstrip()
        util.hook_log('wait-errors.log', f'{name}: {trace}')
        self.failures[(name, type(error).__name__)] = None

    def run(self, name, detect, default=None):
        """What `detect()` returns, or `default` when it raises."""
        _RUNNING.append((name, self))
        saves = []
        try:
            with told.deferring(saves):
                found = detect()
            self.saves.setdefault(name, []).extend(saves)
            return found
        except (Exception, SystemExit) as error:
            self.log_failure(name, error)
            return default
        finally:
            _RUNNING.pop()

    def declared(self, name, lines):
        if any(line.split(' ', 1)[0] not in signals.DETECTORS[name] for line in lines):
            self.log_failure(name, Undeclared(name))

    def add(self, name, detect):
        found = self.run(name, detect)
        lines = [found] if isinstance(found, str) else list(found or [])
        self.declared(name, lines)
        self.origin.update(dict.fromkeys(lines, name))
        self.lines.extend(lines)

    def one(self, levels, key, name, detect):
        """A level condition: its line goes to `levels[key]`."""
        line = self.run(name, detect)
        if line:
            self.declared(name, [line])
            self.origin[line] = name
            levels[key] = line

    def finish(self):
        """Every line of the round, the failures last."""
        items = [(f'{name} {kind}', f'WATCHFAIL {name} {kind}') for name, kind in self.failures]
        if items:
            before = len(self.lines)
            self.add('runner', lambda: told.announce_once(self.key, 'watchfail', items, REPEAT_S))
            if ('runner', ) in {(name,) for name, _ in self.failures}:   # without a memory it is told rather than lost
                self.lines[before:] = [line for _, line in items]
        return self.lines

    def printed(self, lines):
        """These lines are out: what their detectors had to remember is saved."""
        for name in {self.origin.get(line) for line in lines}:
            told.commit(self.saves.pop(name, []))
