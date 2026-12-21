"""Client of the resume-approval ledger (`resume-approval admit`), for the supervision code (change
resume-cost-approval, D7).

Every code that wakes a stopped session asks the ledger before it delivers. The ledger answers GRANT, GRANT below
threshold (a cheap wake, logged with its figure), WAIT approval (an expensive one waits for his yes in the project's
questions session) or DENIED. This module is only the client, shaped like `wake_budget.py`:

- `admit(source, targets, peek=False, text=None)` (`text`: one string, or a {target: text} dict) returns None when the approval is not in use (the command is off or
  missing, or the piece is disabled): everything is granted and nothing was asked. Otherwise `{target: None | (verdict,
  reason)}` in the order asked: None is a grant, a tuple says why the wake does not go out (`WAIT` or `DENIED`).
- `admit_one(source, target, ...)` is the same for one target: `(True, '')` or `(False, reason_text)`.
- `peek=True` is for the wakers that deliver through a message: the sender gate asks again at the send and spends the
  approval, so the waker only looks. A waker that delivers by itself (a socket, a Remote Control ping, a signal in a
  live process) asks without it, and that ask spends the approval.

$SUPERVISOR_RESUME_APPROVAL names the command (`off`: not in use, the default of the test suites), else
`~/.claude/scripts/resume-approval`. The answer is read from `--json`, never from the exit code alone. Unlike the budget
it fails closed: with the piece enabled, a command that crashes, times out or answers something that is not JSON is a
WAIT with reason `resume-approval-error` (a broken approval must not let a burst of expensive wakes through), written to
`resume-approval.log` in the supervisor's home. A missing or non-executable command, or `off`, is «not in use».
"""
import json
import os
import shlex
import subprocess

from . import util

TIMEOUT_S = 30
ERROR_REASON = 'resume-approval-error'


def command():
    """The resume-approval command as an argv list, or None when it is not in use (off, or the file is missing)."""
    cmd = os.environ.get('SUPERVISOR_RESUME_APPROVAL', '~/.claude/scripts/resume-approval')
    if not cmd.strip() or cmd.strip() == 'off':
        return None
    try:
        argv = [os.path.expanduser(part) for part in shlex.split(cmd)]
    except ValueError:
        return None
    return argv if argv and os.access(argv[0], os.X_OK) else None


def _error(source, targets, why):
    try:
        util.hook_log('resume-approval.log', f'{ERROR_REASON} ({why}): {len(targets)} target(s) of {source} wait')
    except OSError:
        pass
    return {t: ('WAIT', ERROR_REASON) for t in targets}


def ask(source, targets, peek=False, text=None, timeout=None):
    """The ledger's full answer for `targets`: the parsed `--json` dict, None when the approval is not in use, or
    {'error': {target: ('WAIT', ERROR_REASON)}} when it is in use and could not answer."""
    targets = list(dict.fromkeys(t for t in targets if t))
    argv = command()
    if argv is None or not targets:
        return None
    if timeout is None:
        try:
            timeout = float(os.environ.get('SUPERVISOR_RESUME_APPROVAL_TIMEOUT') or TIMEOUT_S)
        except ValueError:
            timeout = TIMEOUT_S
    args = argv + ['admit', '--source', source, '--json']
    if peek:
        args.append('--peek')
    text_file = None
    try:
        if text:
            import tempfile
            fd, text_file = tempfile.mkstemp(prefix='resume-approval-text-')
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                fh.write(json.dumps(text, ensure_ascii=False) if isinstance(text, dict) else text)
            args += ['--texts-file' if isinstance(text, dict) else '--text-file', text_file]
        out = subprocess.run(args + ['--target', *targets], capture_output=True, text=True, timeout=timeout,
                             stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {'error': _error(source, targets, 'timeout')}
    except (OSError, subprocess.SubprocessError) as exc:
        return {'error': _error(source, targets, f'{type(exc).__name__} running it')}
    finally:
        if text_file:
            try:
                os.unlink(text_file)
            except OSError:
                pass
    try:
        data = json.loads(out.stdout)
    except ValueError:
        return {'error': _error(source, targets, f'exit {out.returncode}, an answer that is not JSON')}
    if not isinstance(data, dict) or not isinstance(data.get('enabled'), bool):
        return {'error': _error(source, targets, 'an unknown answer')}
    if data['enabled'] is False:
        return None
    if not isinstance(data.get('results'), list):
        return {'error': _error(source, targets, 'an answer without results')}
    return data


def admit(source, targets, peek=False, text=None, timeout=None):
    """Ask for `targets`, in order. None: not in use, all granted. Else {target: None (granted) | (verdict, reason)}."""
    targets = list(dict.fromkeys(t for t in targets if t))
    data = ask(source, targets, peek=peek, text=text, timeout=timeout)
    if data is None:
        return None
    if 'error' in data:
        return data['error']
    answer = {}
    for row in data['results']:
        if isinstance(row, dict) and isinstance(row.get('target'), str):
            verdict = str(row.get('verdict') or '')
            kind = 'DENIED' if verdict.startswith('DENIED') else 'WAIT'   # the ledger says «WAIT approval»
            answer[row['target']] = None if verdict.startswith('GRANT') else (kind, str(row.get('reason') or ''))
    return {t: answer.get(t, ('WAIT', ERROR_REASON)) for t in targets}


def admit_one(source, target, peek=False, text=None):
    """(True, '') when `target` may be woken now, else (False, reason_text)."""
    answer = admit(source, [target], peek=peek, text=text)
    if answer is None or answer.get(target) is None:
        return True, ''
    return False, reason_text(answer[target])


def reason_text(entry):
    """What to write in a DEFER or HOLD line for a (verdict, reason) tuple."""
    if not isinstance(entry, tuple):
        return str(entry)
    verdict, reason = entry
    if verdict == 'DENIED':
        return 'he refused this wake'
    if reason == ERROR_REASON:
        return 'the approval could not be read, so it waits'
    return f'it waits for his approval ({reason})' if reason else 'it waits for his approval'


def approved(timeout=None):
    """The approvals he gave that nobody has used (`resume-approval approved --json`): [{target, text, batch, project,
    decision, at, expires}], or None when the approval is not in use (the caller then plans nothing). An answer that
    cannot be read is an empty list: nothing is delivered without a reading (fail closed)."""
    argv = command()
    if argv is None:
        return None
    try:
        timeout = float(timeout or os.environ.get('SUPERVISOR_RESUME_APPROVAL_TIMEOUT') or TIMEOUT_S)
    except ValueError:
        timeout = TIMEOUT_S
    try:
        out = subprocess.run(argv + ['approved', '--json'], capture_output=True, text=True, timeout=timeout,
                             stdin=subprocess.DEVNULL)
        data = json.loads(out.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        _error('approved', [], 'approved list unreadable')
        return []
    if not isinstance(data, dict) or data.get('enabled') is not True or not isinstance(data.get('approved'), list):
        return None if isinstance(data, dict) and data.get('enabled') is False else []
    return [r for r in data['approved'] if isinstance(r, dict) and isinstance(r.get('target'), str)]
