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
import time

from . import util

TIMEOUT_S = 30
ERROR_REASON = 'resume-approval-error'
BACKOFF_S = 120          # a target that just timed out is not asked again with the same timeout for this long
BACKOFF_FILE = 'resume-approval-backoff.json'
SLOW_KEEP_S = 24 * 3600  # a target that timed out within the last day is asked after the others, one by one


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


def _backoff_s():
    try:
        return float(os.environ.get('SUPERVISOR_RESUME_APPROVAL_BACKOFF') or BACKOFF_S)
    except ValueError:
        return BACKOFF_S


def _backoff_path():
    return os.path.join(util.home(), BACKOFF_FILE)


def _backed_off(targets, timeout):
    """The targets whose question timed out within the last `BACKOFF_S` seconds with a timeout at least as long as this
    one: asking again would fail the same way and only pile up processes. A caller that can wait longer is not held."""
    held = util.read_json(_backoff_path(), {})
    now = time.time()
    out = set()
    for target in targets:
        entry = held.get(target) if isinstance(held, dict) else None
        if isinstance(entry, dict) and util.num(entry.get('until')) and entry['until'] > now \
                and (util.num(entry.get('timeout')) or 0) >= timeout:
            out.add(target)
    return out


def _slow_last(targets):
    """`targets` with the ones that timed out on their own within the last day at the end, the latest to fail last:
    whoever is slow spends the deadline of nobody but itself, so the others get their answer on the next pass."""
    held = util.read_json(_backoff_path(), {})
    floor = time.time() - SLOW_KEEP_S

    def failed_at(target):
        entry = held.get(target) if isinstance(held, dict) else None
        at = util.num(entry.get('alone_at')) if isinstance(entry, dict) else None
        return at if at and at > floor else 0
    return sorted(targets, key=failed_at)


def _note_timeouts(targets, timeout):
    """Remember that these targets timed out (never raises: the backoff is an optimisation, not a gate)."""
    seconds = _backoff_s()
    if seconds <= 0 or not targets:
        return
    try:
        held = util.read_json(_backoff_path(), {})
        held = held if isinstance(held, dict) else {}
        now = time.time()
        held = {t: e for t, e in held.items() if isinstance(e, dict) and (
            (util.num(e.get('until')) or 0) > now or (util.num(e.get('alone_at')) or 0) > now - SLOW_KEEP_S)}
        for target in targets:
            alone = now if len(targets) == 1 else util.num((held.get(target) or {}).get('alone_at'))
            held[target] = {'until': now + seconds, 'timeout': timeout, **({'alone_at': alone} if alone else {})}
        util.write_json_atomic(_backoff_path(), held)
    except OSError:
        pass


def _call(argv, source, targets, peek, text, timeout, as_stopped=False, switch=None):
    """One run of the command for `targets`: ('ok', data) | ('timeout', None) | ('error', why). Nothing is logged. A
    command that is stopped at the timeout after it wrote its whole answer (it was filing the waiting targets) has
    answered: an approval it spent is not lost."""
    args = argv + ['admit', '--source', source, '--json']
    if peek:
        args.append('--peek')
    if as_stopped:
        args.append('--as-stopped')
    if switch:
        args += ['--switch', str(switch)]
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
    except subprocess.TimeoutExpired as exc:
        kind, data = _parse(exc.stdout, None)
        return ('timeout', None) if kind == 'error' else (kind, data)
    except (OSError, subprocess.SubprocessError) as exc:
        return 'error', f'{type(exc).__name__} running it'
    finally:
        if text_file:
            try:
                os.unlink(text_file)
            except OSError:
                pass
    return _parse(out.stdout, out.returncode)


def _parse(text, code):
    """('ok', data) of the command's `--json` output, None as data when the piece is off, or ('error', why)."""
    try:
        data = json.loads(text or '')
    except ValueError:
        return 'error', f'exit {code}, an answer that is not JSON'
    if not isinstance(data, dict) or not isinstance(data.get('enabled'), bool):
        return 'error', 'an unknown answer'
    if data['enabled'] is False:
        return 'ok', None
    if not isinstance(data.get('results'), list):
        return 'error', 'an answer without results'
    return 'ok', data


def _text_for(text, target):
    return {target: text[target]} if isinstance(text, dict) and target in text else (None if isinstance(text, dict) else text)


def ask(source, targets, peek=False, text=None, timeout=None, retry_each=True, as_stopped=False, switch=None):
    """The ledger's full answer for `targets`: the parsed `--json` dict, None when the approval is not in use, or
    {'error': {target: ('WAIT', ERROR_REASON)}} when it is in use and could not answer.

    A question that times out on several targets is asked again target by target, in the same order, inside one more
    `timeout` (`retry_each`; the end-of-turn hook, which has no time to spare, turns it off): the targets that answer
    keep their answer, and each one that does not waits (it is missing from `results`). A target that timed out is not
    asked again with the same timeout for `BACKOFF_S` seconds, and for a day it is the last one asked that way: a slow
    target cannot keep the others without an answer pass after pass. `switch` names the account switch the caller acts for."""
    targets = list(dict.fromkeys(t for t in targets if t))
    argv = command()
    if argv is None or not targets:
        return None
    if timeout is None:
        try:
            timeout = float(os.environ.get('SUPERVISOR_RESUME_APPROVAL_TIMEOUT') or TIMEOUT_S)
        except ValueError:
            timeout = TIMEOUT_S
    asked = [t for t in targets if t not in _backed_off(targets, timeout)]
    if not asked:
        return {'error': {t: ('WAIT', ERROR_REASON) for t in targets}}
    kind, data = _call(argv, source, asked, peek, text, timeout, as_stopped, switch)
    if kind == 'timeout':
        if len(asked) == 1 or not retry_each:
            _note_timeouts(asked, timeout)
            return {'error': _error(source, asked, 'timeout')}
        return _ask_each(argv, source, asked, peek, text, timeout, as_stopped, switch)
    if kind == 'error':
        return {'error': _error(source, asked, data)}
    return data


def _ask_each(argv, source, targets, peek, text, timeout, as_stopped=False, switch=None):
    """After a timeout on several targets: one question per target, in order, until one deadline; whoever does not
    answer waits."""
    deadline = time.monotonic() + timeout
    rows, failed = [], []
    for target in _slow_last(targets):
        left = deadline - time.monotonic()
        if left <= 0.05:
            failed.append(target)
            continue
        kind, data = _call(argv, source, [target], peek, _text_for(text, target), left, as_stopped, switch)
        if kind == 'ok' and data is None:
            return None     # the piece turned out to be off
        if kind == 'ok':
            rows += [r for r in data['results'] if isinstance(r, dict) and r.get('target') == target]
        else:
            failed.append(target)
            if kind == 'timeout':
                _note_timeouts([target], timeout)
    if not rows:
        return {'error': _error(source, targets, 'timeout')}
    if failed:
        _error(source, failed, 'timeout')
    return {'enabled': True, 'results': rows}


def admit(source, targets, peek=False, text=None, timeout=None, retry_each=True, switch=None):
    """Ask for `targets`, in order. None: not in use, all granted. Else {target: None (granted) | (verdict, reason)}."""
    targets = list(dict.fromkeys(t for t in targets if t))
    data = ask(source, targets, peek=peek, text=text, timeout=timeout, retry_each=retry_each, switch=switch)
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
        return 'he refused this wake' if reason in ('denied', '') else f'not woken: {reason}'
    if reason == ERROR_REASON:
        return 'the approval could not be read, so it waits'
    import resume_cost
    import resume_machine
    if 'sale sola' in reason or resume_machine.decides(resume_cost.load()):   # for use or its turn, never for him
        return f'it waits, nobody is asked ({reason})' if reason else 'it waits, nobody is asked'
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
        out = subprocess.run(argv + ['approved', '--json'] + (['--look'] if util.looking() else []), capture_output=True, text=True, timeout=timeout,
                             stdin=subprocess.DEVNULL)
        data = json.loads(out.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        _error('approved', [], 'approved list unreadable')
        return []
    if not isinstance(data, dict) or data.get('enabled') is not True or not isinstance(data.get('approved'), list):
        return None if isinstance(data, dict) and data.get('enabled') is False else []
    return [r for r in data['approved'] if isinstance(r, dict) and isinstance(r.get('target'), str)]
