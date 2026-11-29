"""Execution of one detached fallback run (design D9). This code never merges, integrates or deploys."""
from __future__ import annotations

import os
import re
import shutil
import subprocess

from . import notify as N
from . import paths, provider, runs
from . import state as S

PREAMBLE = """You are one detached fallback-model run. Work only in the supplied git worktree and only on its brief.
You must not merge or integrate branches, deploy, answer queued questions, pause projects, change their priorities,
read credentials or secret files, or use a test-account store. You may commit and push only your own current feature
branch; never a protected branch. Stop and report a decision that the available documents do not settle instead of
guessing. Run no integration or deployment after your check.
End your answer with exactly RESULT: done when the brief and its check are complete, or RESULT: blocked <why> when a
documented decision or a hard limit prevents completion.

The brief follows below.
"""


def launcher_path() -> str:
    return os.path.join(paths.claude_dir(), 'scripts', 'claude-fallback')


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode(errors='replace')
    return value or ''


def result_line(output: str) -> str | None:
    matches = re.findall(r'(?m)^RESULT:[ \t]*(done|blocked[^\n]*?)[ \t]*$', output)
    return matches[-1] if matches else None


def credit_refused(output: str, cfg: dict) -> bool:
    pattern = cfg['provider']['credit_refusal_pattern']
    statuses = '|'.join(re.escape(str(code)) for code in pattern['statuses'])
    status_seen = bool(statuses and re.search(rf'(?<!\d)(?:{statuses})(?!\d)', output))
    body = pattern.get('body_regex') or ''
    try:
        return status_seen and (not body or re.search(body, output, re.IGNORECASE) is not None)
    except re.error:
        return status_seen


def timeout_seconds(cfg: dict) -> float:
    override = os.environ.get('FALLBACK_MODE_RUN_TIMEOUT_S')
    if override:
        try:
            value = float(override)
            if value > 0:
                return value
        except ValueError:
            pass
    return cfg['runs']['timeout_min'] * 60


def check_command(run_id: str, command: str) -> list[str]:
    """The shell check itself, or the same check admitted by heavy-job when its classifier calls it heavy."""
    heavy = shutil.which('heavy-job')
    if heavy:
        try:
            classified = subprocess.run([heavy, 'classify', '--', command], capture_output=True, text=True, timeout=30)
            if classified.returncode == 0:
                return [heavy, 'run', '--kind', 'gate', '--label', f'fallback run {run_id} check',
                        '--', 'sh', '-c', command]
        except (OSError, subprocess.SubprocessError):
            pass
    return ['sh', '-c', command]


def mark_credit_refused(run: dict, now: float) -> None:
    """Credit is not provider liveness: latch the refusal so a healthy metadata endpoint cannot release queued runs."""
    stored, _ = S.read_raw()
    previous = stored or {'mode': 'anthropic', 'episode': run.get('episode', 0)}
    episode = previous.get('episode', run.get('episode', 0))
    change = provider.change(previous.get('provider_ok'), False, episode, previous.get('provider_notified_episode'))
    previous.update(provider_ok=False, provider_credit_refused=True)
    if change == 'down':
        previous['provider_notified_episode'] = episode
    S.write(previous, now)
    if change == 'down':
        N.announce('provider-down', now, episode)


def execute(run_id: str, cfg: dict, now: float) -> dict:
    """Run the model and its check, then atomically record both. The only git writes are the model's own commits in its
    feature worktree; the runner itself reads the before/after heads and their new-commit list."""
    data = runs.load(run_id)
    if data.get('status') not in ('pending', 'running'):
        return data
    base = runs.run_dir(run_id)
    data.update(status='running', started_at=data.get('started_at') or now, runner_pid=os.getpid(), reason=None)
    runs.write_json(runs.metadata_path(run_id), data)
    with open(os.path.join(base, 'brief.md')) as fh:
        prompt = PREAMBLE + fh.read()
    model_output = ''
    model_exit = 1
    reason = None
    try:
        completed = subprocess.run([launcher_path(), '-p', '--permission-mode', 'bypassPermissions'],
                                   cwd=data['cwd'], input=prompt, capture_output=True, text=True,
                                   timeout=timeout_seconds(cfg))
        model_exit = completed.returncode
        model_output = _text(completed.stdout) + _text(completed.stderr)
    except subprocess.TimeoutExpired as exc:
        model_exit = 124
        reason = 'timeout'
        model_output = _text(exc.stdout) + _text(exc.stderr) + '\nrunner: model timeout\n'
    except OSError as exc:
        model_exit = 127
        reason = 'launcher_error'
        model_output = f'runner: cannot execute the launcher: {exc}\n'

    line = result_line(model_output)
    try:
        checked = subprocess.run(check_command(run_id, data['check']), cwd=data['cwd'], capture_output=True, text=True)
        check_exit = checked.returncode
        check_output = _text(checked.stdout) + _text(checked.stderr)
    except OSError as exc:
        check_exit = 127
        check_output = f'runner: cannot execute the check: {exc}\n'
    with open(os.path.join(base, 'output.log'), 'w') as fh:
        fh.write(model_output)
        if check_output:
            fh.write('\n--- check ---\n' + check_output)
    os.chmod(os.path.join(base, 'output.log'), 0o600)

    refused = credit_refused(model_output, cfg)
    if refused:
        outcome, reason = 'failed', 'credit_refused'
    elif reason == 'timeout':
        outcome = 'failed'
    elif line and line.startswith('blocked'):
        outcome, reason = 'blocked', line[len('blocked'):].strip() or 'model blocked'
    elif model_exit == 0 and line == 'done' and check_exit == 0:
        outcome, reason = 'done', None
    else:
        outcome = 'failed'
        if reason is None:
            reason = 'check_failed' if check_exit else 'model_failed' if model_exit else 'missing_result'

    try:
        head_after = runs.git(data['cwd'], 'rev-parse', 'HEAD')
        new_commits = runs.git(data['cwd'], 'log', '--format=%H', '--reverse',
                               f'{data["head_before"]}..{head_after}').splitlines()
    except runs.RunError:
        head_after, new_commits = None, []
    result = {'id': run_id, 'outcome': outcome, 'reason': reason, 'model_exit': model_exit,
              'result_line': 'RESULT: ' + line if line else None, 'branch': data['branch'],
              'head_before': data['head_before'], 'head_after': head_after, 'new_commits': new_commits,
              'check_exit': check_exit, 'output': check_output[-2000:], 'model_output': model_output[-2000:],
              'started_at': data['started_at'], 'ended_at': now}
    data.update(status=outcome, outcome=outcome, reason=reason, ended_at=now, runner_pid=None)
    runs.write_json(os.path.join(base, 'result.json'), result)
    runs.write_json(runs.metadata_path(run_id), data)
    if refused:
        mark_credit_refused(data, now)
    return result
