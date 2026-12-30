"""What denies a tool, holds a turn or refuses a command, with the name of its control (order-ledger D16).

A refusal acts only with a name the installer declared from the contracts (`toolkit/declared-controls.json`, or the
file before it). A plain text, or an unknown name, holds nobody: it is logged and listed. When neither file can be
read, every named refusal acts, so a damaged file never turns off a gate that was working. This is the only module of
the toolkit's changed files that may build the forms the host takes as a refusal. Standard library only.
"""
import json
import os
import time

NAMES_FILE = '~/.claude/toolkit/declared-controls.json'
UNDECLARED_FILE = '~/.claude/state/orders/undeclared.json'


class Refusal(str):
    """The text of a refusal; `control` is the name of the control that gives it."""

    control = ''


def refusal(control, text):
    one = Refusal(text)
    one.control = control
    return one


def _read(path):
    try:
        with open(path, encoding='utf-8') as fh:
            names = json.load(fh)['controls']
        return set(names) if isinstance(names, (list, dict)) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def declared():
    """(the declared names, or None when neither file can be read; what to say about the files)."""
    path = os.path.expanduser(NAMES_FILE)
    current = _read(path)
    if current is not None:
        return current, ''
    previous = _read(path + '.previous')
    if previous is not None:
        return previous, f'the names of the controls cannot be read ({path}): the file before it is used'
    return None, f'the names of the controls cannot be read ({path}): every named refusal acts'


def _note(name, text):
    path = os.path.expanduser(UNDECLARED_FILE)
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        try:
            with open(path, encoding='utf-8') as fh:
                seen = json.load(fh)
        except (OSError, ValueError):
            seen = {}
        one = seen.get(name) or {'times': 0}
        seen[name] = {'times': one['times'] + 1, 'at': int(time.time()), 'text': str(text)[:200]}
        tmp = f'{path}.{os.getpid()}.tmp'
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as fh:
            json.dump(seen, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass


def undeclared():
    try:
        with open(os.path.expanduser(UNDECLARED_FILE), encoding='utf-8') as fh:
            return dict(json.load(fh))
    except (OSError, ValueError, TypeError):
        return {}


def acts(reason):
    """True when this reason may refuse; a reason without a declared name is noted."""
    if not reason:
        return False
    if not isinstance(reason, Refusal):
        _note('(no name)', reason)
        return False
    names = declared()[0]
    if names is None or reason.control in names:
        return True
    _note(reason.control, reason)
    return False


def deny_output(reason):
    """The PreToolUse answer that denies the call, or '' when the reason holds nobody."""
    if not acts(reason):
        return ''
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                              'permissionDecisionReason': str(reason)}})


def block_output(decision, reason):
    """A Stop decision (its json, or '') that also carries `reason`: a turn gets one block, with everything in it.
    A reason that holds nobody leaves the decision as it was."""
    if not acts(reason):
        return decision
    data = json.loads(decision) if decision else {}
    reason = f'{reason}\n\n{data.get("reason") or ""}'.rstrip()
    return json.dumps({**data, 'decision': 'block', 'reason': reason})
