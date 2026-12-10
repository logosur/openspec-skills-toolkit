"""Execution of one detached fallback run (design D9). This code never merges, integrates or deploys."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import time

from . import notify as N
from . import config as C
from . import guard as G
from . import paths, redact as R, runs
from . import sandbox as B
from . import state as S

PREAMBLE = """You are one detached fallback-model run. Work only in the supplied git worktree and only on its brief.
You must not merge or integrate branches, deploy, answer queued questions, pause projects, change their priorities,
read credentials or secret files, or use a test-account store. You may commit and push only your own current feature
branch; never a protected branch, and never create, move, rename or delete any other branch or ref: the runner puts
every other ref back and fails the run. Stop and report a decision that the available documents do not settle instead of
guessing. Run no integration or deployment after your check.
End your answer with exactly RESULT: done when the brief and its check are complete, or RESULT: blocked <why> when a
documented decision or a hard limit prevents completion.

You load none of the instructions, rules or memory of this machine outside the worktree: the brief and the files of
the worktree are your context, and the instruction files of the worktree are the ones you follow. Your commits carry the
identity of the developer of the repository, which the launcher provides; never invent one, and if git refuses to
commit because none is configured, end with RESULT: blocked <why>. Add no co-author trailer and no line, emoji or
mention that credits a tool or an AI.

The brief follows below.
"""

# Added to the brief of a run that was cut by a refusal for credit and is run again.
RETRY_LINE = ('A previous attempt at this brief was cut before it ended. Look at the worktree first (git status, '
              'git log, git diff): keep the work that is correct, finish or undo the rest, and do not repeat work '
              'that is already committed.\n')

# Endings that count against a provider without a health URL: the model or its launcher failed and no result line
# was produced.
PROVIDER_ERROR_REASONS = ('model_failed', 'launcher_error')


def launcher_path() -> str:
    return os.path.join(paths.claude_dir(), 'scripts', 'claude-fallback')


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode(errors='replace')
    return value or ''


def result_line(output: str) -> str | None:
    matches = re.findall(r'(?m)^RESULT:[ \t]*(done|blocked[^\n]*?)[ \t]*$', output)
    return matches[-1] if matches else None


def structured_errors(text: str) -> list[dict]:
    """Structured CLI error objects, never arbitrary JSON snippets embedded in prose."""
    try:
        documents = [json.loads(text)]
    except (ValueError, TypeError):
        documents = []
        for line in text.splitlines():
            try:
                documents.append(json.loads(line))
            except ValueError:
                pass
    errors = []
    for document in documents:
        if not isinstance(document, dict):
            continue
        error = document.get('error')
        if isinstance(error, dict):
            errors.append(error)
        elif isinstance(error, str):
            errors.append({'message': error})
        elif document.get('is_error') is True or document.get('type') == 'error':
            errors.append(document)
    return errors


def credit_refused(error_output: str, cfg: dict) -> bool:
    """Match a configured status only in provider/CLI error text, never in the model's ordinary output."""
    pattern = cfg['provider']['credit_refusal_pattern']
    statuses = {str(code) for code in pattern['statuses']}
    if not statuses:
        return False
    codes = '|'.join(re.escape(code) for code in sorted(statuses))
    status = re.compile(rf'(?<![\w])(?:HTTP(?:/\d+(?:\.\d+)?)?\s+(?:status\s+)?|'
                        rf'status(?:\s+code)?["\']?\s*[:=]?\s*)(?:{codes})(?!\d)', re.IGNORECASE)
    api_error = re.compile(rf'\bAPI\s+Error\s*:\s*(?:{codes})(?!\d)', re.IGNORECASE)
    matched = []
    for line in error_output.splitlines():
        provider_error = re.search(r'\bprovider\b|\bAPI\s+Error\b|^\s*Error\b', line, re.IGNORECASE)
        if provider_error and (status.search(line) or api_error.search(line)):
            matched.append(line)
    for error in structured_errors(error_output):
        text = json.dumps(error, ensure_ascii=False)
        field_seen = any(str(error.get(key)) in statuses for key in ('status', 'status_code', 'statusCode', 'code'))
        if field_seen or status.search(text) or api_error.search(text):
            matched.append(text)
    body = pattern.get('body_regex') or ''
    for text in matched:
        try:
            if not body or re.search(body, text, re.IGNORECASE):
                return True
        except re.error:
            return True
    return False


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


def check_command(run_id: str, command: str, sandboxed: list[str] | None = None) -> list[str]:
    """The check in its sandbox (`sandboxed`, from guard.check_command), admitted by heavy-job when its classifier
    calls the command heavy. Without `sandboxed` (tests of the classifier only) the plain shell command."""
    inner = sandboxed or ['sh', '-c', command]
    heavy = shutil.which('heavy-job')
    if heavy:
        try:
            classified = subprocess.run([heavy, 'classify', '--', command], capture_output=True, text=True, timeout=30)
            if classified.returncode == 0:
                return [heavy, 'run', '--kind', 'gate', '--label', f'fallback run {run_id} check', '--', *inner]
        except (OSError, subprocess.SubprocessError):
            pass
    return inner


def run_check(run_id: str, data: dict, cfg: dict) -> tuple[int, str]:
    """(exit status, output) of the run's check, run in the sandbox of the run (design D12). A check that cannot be
    sandboxed is not run and fails."""
    try:
        temporary = B.run_temporary('fallback-check-')
    except (ValueError, OSError) as exc:
        return 126, f'runner: the check was not run: it cannot be sandboxed ({exc})\n'
    try:
        try:
            token = R.token_file(cfg)
            settings = B.settings(cfg, data['cwd'], temporary, extra_deny=[os.path.realpath(token)] if token else [])
            argv = G.check_command(settings, data['cwd'], temporary, data['check'])
        except (ValueError, G.GuardError, OSError) as exc:
            return 126, f'runner: the check was not run: it cannot be sandboxed ({exc})\n'
        try:
            checked = subprocess.run(check_command(run_id, data['check'], argv), cwd=data['cwd'], capture_output=True,
                                     text=True)
        except OSError as exc:
            return 127, f'runner: cannot execute the check: {exc}\n'
        return checked.returncode, _text(checked.stdout) + _text(checked.stderr)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def _kill_group(process: subprocess.Popen, grace: float = 10.0) -> None:
    """Stop the launcher's whole process group (the CLI and what it started), TERM first, then KILL."""
    for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 0)):
        try:
            os.killpg(process.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                os.killpg(process.pid, 0)
            except (ProcessLookupError, PermissionError):
                return
            time.sleep(0.1)


def run_model(launcher: list[str], cwd: str, prompt: str, timeout: float, env: dict | None = None
              ) -> tuple[int, str, str, bool]:
    """(exit status, stdout, stderr, timed out) of the launcher, started in a process group of its own so that a
    timeout stops the CLI and everything it started, not only the launcher."""
    process = subprocess.Popen(launcher, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, start_new_session=True, env=env)
    try:
        out, err = process.communicate(prompt, timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_group(process)
        out, err = process.communicate()
    # Whatever the CLI left behind in the group goes with it.
    _kill_group(process, grace=2.0)
    return (124 if timed_out else process.returncode), _text(out), _text(err), timed_out


def settle(data: dict) -> dict:
    """The guard's findings for a run that has ended, however it ended: refs and git state files put back, and commits
    with another identity, with attribution or whose content does not match their name. Reads the record taken
    before the model started and, when the runner wrote it, the one taken the moment the model ended (design D14.7);
    without the first nothing can be put back or checked, and every git call uses the directories it recorded."""
    findings = {'refs_restored': [], 'authorship': [], 'head_after': None}
    base = runs.run_dir(data['id'])
    snapshot = runs.read_json(os.path.join(base, 'refs.json'))
    if isinstance(snapshot, dict) and 'refs' in snapshot and snapshot.get('version') != G.SNAPSHOT_VERSION:
        # A record of the older format (a run in flight when the module was updated): its refs are still put back,
        # with the common directory found again, and its commits are not trusted.
        try:
            legacy = dict(snapshot, common=G.common_dir(data['cwd']), branch=data['branch'], version=None)
            left = G.after(legacy)
            for key in ('refs', 'symbolic'):   # that format did not record remote-tracking refs
                left[key] = {name: value for name, value in left[key].items() if not name.startswith(G.REMOTE_PREFIX)}
            findings['refs_restored'] = G.restore(legacy, left)
        except (G.GuardError, OSError, KeyError) as exc:
            findings['refs_restored'] = [{'kind': 'ref', 'ref': '(all)', 'before': None, 'after': None,
                                          'restored': False, 'error': str(exc)[:200]}]
        snapshot = None
    if not snapshot or snapshot.get('version') != G.SNAPSHOT_VERSION:
        findings['authorship'] = ['no record of the repository was taken before the model started; '
                                  'its commits were not checked']
        return findings
    left = runs.read_json(os.path.join(base, 'refs-after.json'))
    try:
        findings['refs_restored'] = G.restore(snapshot, left if isinstance(left, dict) and left.get('refs') is not None
                                              else None, displaced=os.path.join(base, 'displaced'))
    except (G.GuardError, OSError) as exc:
        findings['refs_restored'] = [{'kind': 'ref', 'ref': '(all)', 'before': None, 'after': None, 'restored': False,
                                      'error': str(exc)[:200]}]
    common = snapshot['common']
    head_after = G.rev_parse(common, f'refs/heads/{data["branch"]}')
    findings['head_after'] = head_after
    if head_after:
        try:
            findings['authorship'] = G.authorship_problems(common, data['head_before'], head_after,
                                                           snapshot.get('identity') or ('', ''),
                                                           snapshot.get('boundary') or ())
        except G.GuardError as exc:
            findings['authorship'] = [f'cannot read the new commits: {str(exc)[:200]}']
    return findings


def latch_seconds(cfg: dict) -> float:
    return cfg['runs']['credit_retry_min'] * 60


def record_end(refused: bool, reason, now: float, cfg: dict | None = None) -> str | None:
    """Let the state learn from how a run ended, without reviving stale state or its active flag. Returns the notice
    kind the ending calls for, or None: 'credit-out' when a refusal sets the latch, 'unavailable' when a provider
    without a health URL is latched by its failed runs, 'credit-back' when a run answers again after a credit latch
    and 'provider-up' (a log line only) after any other latch."""
    cfg = cfg or C.load()
    notice = None
    with S.locked():
        stored = S.fresh_raw(now, cfg['state_max_age_s'])
        if stored is None:
            return None
        previous = S.latch(stored)
        streak = stored.get('run_fail_streak')
        streak = streak if isinstance(streak, int) and not isinstance(streak, bool) and streak > 0 else 0
        wait = {'since': now, 'until': now + latch_seconds(cfg)}
        if refused:
            # The latch is set at once and lasts the whole interval from this refusal.
            stored['provider_latch'] = dict(wait, reason='credit_refused',
                                            since=previous['since'] if previous else now)
            stored['run_fail_streak'] = 0
            notice = None if previous else 'credit-out'
        elif reason in PROVIDER_ERROR_REASONS:
            streak += 1
            stored['run_fail_streak'] = streak
            # A provider with a health URL is judged by the tick's probe; one without it is known by its runs only.
            if not cfg['provider']['health_url'].strip() and streak >= cfg['runs']['fail_streak']:
                stored['provider_latch'] = dict(wait, reason='failed_runs')
                notice = None if previous else 'unavailable'
        else:
            stored['run_fail_streak'] = 0
            if previous is not None:
                notice = 'credit-back' if previous.get('reason') == 'credit_refused' else 'provider-up'
                stored['provider_latch'] = None
        S.write(stored, now)
        S.sync_flag(stored, now)
    return notice


def execute(run_id: str, cfg: dict, now: float) -> dict:
    """Run the model and its check, then atomically record both. The only git writes are the model's own commits in its
    feature worktree, and the runner's own when it puts back a ref the run changed (design D12)."""
    data = runs.load(run_id)
    if data.get('status') not in ('pending', 'running'):
        return data
    base = runs.run_dir(run_id)
    data.update(status='running', started_at=data.get('started_at') or now, runner_pid=os.getpid(), reason=None)
    runs.write_json(runs.metadata_path(run_id), data)
    attempts = data.get('attempts') if isinstance(data.get('attempts'), int) else 0
    with open(os.path.join(base, 'brief.md')) as fh:
        prompt = PREAMBLE + (RETRY_LINE if attempts else '') + fh.read()
    model_output = ''
    provider_error = ''
    model_exit = 1
    reason = None
    redact = R.redact   # the provider may echo the credential in an error: no run file keeps it
    launcher = [launcher_path(), '-p', '--permission-mode', 'bypassPermissions']
    if data.get('tier') == 'small':
        launcher += ['--fallback-tier', 'small']
    snapshot_error = None
    try:
        runs.write_json(os.path.join(base, 'refs.json'), G.snapshot(data['cwd'], data['branch']))
    except (G.GuardError, OSError) as exc:
        snapshot_error = str(exc)[:200]
    stdout_text = ''
    if snapshot_error:
        # Without the record of the refs nothing could be put back: the model does not start.
        model_exit, reason = 127, 'refs'
        model_output = redact(f'runner: cannot record the refs of the repository: {snapshot_error}\n', cfg)
    else:
        try:
            # The gate of the run reads the run's record by this id: the boundary of a push's commits (D14.5).
            model_exit, stdout_text, stderr_text, timed_out = run_model(
                launcher, data['cwd'], prompt, timeout_seconds(cfg), env=dict(os.environ, FALLBACK_MODE_RUN_ID=run_id))
            provider_error = redact(stderr_text, cfg)
            stdout_text = redact(stdout_text, cfg)
            model_output = stdout_text + provider_error
            if timed_out:
                reason = 'timeout'
                model_output += '\nrunner: model timeout\n'
        except OSError as exc:
            model_exit = 127
            reason = 'launcher_error'
            model_output = redact(f'runner: cannot execute the launcher: {exc}\n', cfg)

    if not snapshot_error:
        # What the run left, recorded at once: the restore swaps back only from these values (D14.7).
        try:
            runs.write_json(os.path.join(base, 'refs-after.json'),
                            G.after(runs.read_json(os.path.join(base, 'refs.json'))))
        except (G.GuardError, OSError, TypeError, KeyError) as exc:
            model_output += redact(f'\nrunner: cannot record what the run left: {str(exc)[:200]}\n', cfg)
    line = result_line(model_output)
    findings = settle(data) if not snapshot_error else {'refs_restored': [], 'authorship': [], 'head_after': None}
    if snapshot_error:
        check_exit, check_output = 126, 'runner: the check was not run\n'
    else:
        check_exit, check_output = run_check(run_id, data, cfg)
        check_output = redact(check_output, cfg)
    with open(os.path.join(base, 'output.log'), 'w') as fh:
        fh.write(model_output)
        if check_output:
            fh.write('\n--- check ---\n' + check_output)
        for change in findings['refs_restored']:
            what = 'git state' if change.get('kind') == 'file' else 'ref'
            fh.write(f'\nrunner: {what} {change["ref"]} changed by the run '
                     f'({"put back" if change["restored"] else "NOT put back"}'
                     f'{"; " + change["note"] if change.get("note") else ""})\n')
        for problem in findings['authorship']:
            fh.write(f'\nrunner: authorship: {problem}\n')
    os.chmod(os.path.join(base, 'output.log'), 0o600)

    # A refusal for credit may reach stdout in print mode; it counts there only when no result line was produced.
    refused = credit_refused(provider_error, cfg) or (line is None and credit_refused(stdout_text, cfg))
    failing = G.failing(findings['refs_restored'])
    if any(entry.get('kind') != 'file' for entry in failing):
        outcome, reason = 'failed', 'refs'
    elif failing:   # a git file of another checkout planted or changed (design D14.2)
        outcome, reason = 'failed', 'git_state'
    elif findings['authorship']:
        outcome, reason = 'failed', 'authorship'
    elif snapshot_error:
        outcome = 'failed'
    elif refused:
        # The work waits: the run goes back to the queue until its attempts are used up (design D6).
        attempts += 1
        exhausted = attempts >= cfg['runs']['max_attempts']
        outcome, reason = ('failed' if exhausted else 'pending'), 'credit_refused'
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

    head_after = findings['head_after']
    new_commits = []
    if head_after:
        try:   # with the directories recorded before the model started, never through the worktree's `.git`
            new_commits = G.rev_list(runs.read_json(os.path.join(base, 'refs.json'))['common'], [head_after],
                                     [data['head_before']])
        except (G.GuardError, TypeError, KeyError):
            new_commits = []
    result = {'id': run_id, 'outcome': outcome, 'reason': reason, 'model_exit': model_exit,
              'result_line': 'RESULT: ' + line if line else None, 'branch': data['branch'],
              'head_before': data['head_before'], 'head_after': head_after, 'new_commits': new_commits,
              'check_exit': check_exit, 'output': check_output[-2000:], 'model_output': model_output[-2000:],
              'started_at': data['started_at'], 'ended_at': now,
              'refs_restored': findings['refs_restored'], 'authorship': findings['authorship']}
    data.update(status=outcome, outcome=outcome, reason=reason, attempts=attempts,
                ended_at=now if outcome != 'pending' else None, runner_pid=None)
    runs.write_json(runs.metadata_path(run_id), data)
    result_path = os.path.join(base, 'result.json')
    if outcome == 'pending':
        # A queued run has no result: `run wait` must not read the refusal of an earlier attempt as its ending.
        try:
            os.unlink(result_path)
        except FileNotFoundError:
            pass
    else:
        runs.write_json(result_path, result)
    notice = record_end(refused, reason, now, cfg)
    episode = data.get('episode') or 0
    if notice in ('credit-out', 'unavailable', 'credit-back'):
        N.announce(notice, now, episode)
    elif notice == 'provider-up':
        S.log_flip(now, 'provider-up', episode, 'the provider answers again')
    return result
