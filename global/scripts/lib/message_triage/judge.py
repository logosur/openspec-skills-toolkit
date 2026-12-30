"""The calls to a model (MT24) and the chain that makes a kind out of two answers (MT3, MT5, MT15; D2, D3).

The judge runs as a detached process of its own, so an answer that comes late is kept instead of thrown away with the
time limit of a hook."""
import contextlib
import fcntl
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time

from . import config, ledger, owner, prompts, store

MARK = 'MESSAGE_TRIAGE_JUDGE'
ENVIRONMENT = ('HOME', 'PATH', 'LANG', 'CLAUDE_CONFIG_DIR')     # nothing else of the session reaches a model
MAX_CALLS = 5          # for one message
SLOTS = 3              # judges at once
SIZE = {'direct': 1, 'feature': 2}


def cli_path():
    return shutil.which('claude') or next(
        (p for p in [os.path.expanduser('~/.local/bin/claude')] if os.access(p, os.X_OK)), None)


def _valid(value, schema):
    if 'enum' in schema:
        return value in schema['enum']
    kind = schema.get('type')
    if kind == 'object':
        return isinstance(value, dict) and all(k in value and _valid(value[k], s)
                                               for k, s in schema['properties'].items())
    if kind == 'array':
        return isinstance(value, list) and all(_valid(one, schema['items']) for one in value)
    return isinstance(value, {'string': str, 'boolean': bool}[kind])


def _cause(text):
    low = str(text).lower()
    if 'not logged in' in low or 'authenticat' in low:
        return 'not logged in'
    if 'usage limit' in low or 'rate limit' in low:
        return 'out of usage'
    return 'error'


def call(model, task, data, timeout):
    """(answer or None, cost in USD, cause when None). No tools, no connectors, no settings, no hooks, no saved session,
    a fixed schema, an empty private folder, the words by standard input and a written list of variables."""
    path = cli_path()
    if not path:
        return None, 0, 'cli missing'
    if timeout <= 0.2:
        return None, 0, 'out of time'
    system, schema = prompts.SWITCH_TASK if task == 'switch' else prompts.TASKS[task]
    env = {name: os.environ[name] for name in ENVIRONMENT if name in os.environ}
    token = secrets.token_hex(16)           # the hook leaves a call of the judge alone only with a fresh one, once
    mark = os.path.join(store.folder('judge-tokens'), token)
    os.close(os.open(mark, os.O_WRONLY | os.O_CREAT, 0o600))
    env.update({MARK: token, 'CLAUDE_CODE_DISABLE_ADVISOR_TOOL': '1'})
    argv = [path, '-p', '--safe-mode', '--tools', '', '--strict-mcp-config', '--no-session-persistence',
            '--model', model, '--system-prompt', system, '--json-schema', json.dumps(schema), '--output-format', 'json']
    try:
        try:
            child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, env=env, cwd=store.folder('empty'), start_new_session=True)
        except OSError:
            return None, 0, 'cli missing'
        try:
            out, _ = child.communicate(task + '\n' + json.dumps(data, ensure_ascii=False), timeout=timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.communicate()
            return None, 0, 'no answer in time'
    finally:
        with contextlib.suppress(OSError):
            os.remove(mark)
    try:
        reply = json.loads(out)
        cost = float(reply.get('total_cost_usd') or 0)
    except (ValueError, TypeError, AttributeError):
        return None, 0, 'bad answer'
    if reply.get('is_error') or child.returncode:
        return None, cost, _cause(reply.get('result'))
    answer = reply.get('structured_output')
    if not _valid(answer, schema):
        return None, cost, 'answer out of the schema'
    return answer, cost, ''


def refusal(cfg, project):
    """Why no call may be made now, or ''."""
    spent = store.day()
    if spent.get('damaged'):
        return 'day count unreadable'
    if spent.get('cost', 0) >= cfg['max_usd_per_day']:
        return 'daily bound'
    try:
        from supervisor import providers
        if providers.fallback_of(project=project):
            return 'reserve provider'
    except Exception as exc:
        store.failed('reserve', exc)
    return ''


def ask(cfg, model, task, data, timeout, project):
    """One counted call: (answer or None, cause)."""
    cause = refusal(cfg, project)
    if cause:
        return None, cause
    started = time.time()
    answer, cost, cause = call(model, task, data, timeout)
    store.count(calls=1, cost=cost)
    store.event('call', task=task, model=model, ms=int((time.time() - started) * 1000), cost=cost, cause=cause)
    return answer, cause


def stretches(message, found):
    """The stretches that are in the message, word for word but for case and spaces; with none, the whole message."""
    whole = ' '.join(message.split()).casefold()
    kept = [one.strip() for one in found if one.strip() and ' '.join(one.split()).casefold() in whole]
    return kept or [message]


def verdict(message, first, second):
    """What two answers make of a message. `second` is None while it has not come or when none was asked, False when it
    failed. A mistake falls on the side of the order."""
    if first is None:
        return {'kind': 'doubtful', 'order': True, 'confirmed': False, 'going_on': False, 'stretches': [message]}
    needs_second = first['kind'] in ('conversation', 'doubtful') or first['going_on']
    both = [first] + ([second] if second else [])
    talk = first['kind'] == 'conversation' and bool(second) and second['kind'] == 'conversation'
    pending = first['kind'] == 'conversation' and second is None
    going_on = first['going_on'] and bool(second) and second['going_on']
    if talk or pending:
        return {'kind': 'conversation', 'order': False, 'confirmed': talk, 'going_on': False, 'stretches': []}
    sized = [one['kind'] for one in both if one['kind'] in SIZE]
    kind = max(sized, key=SIZE.get) if sized else 'doubtful'
    found = [s for one in both for s in one['stretches']]
    return {'kind': kind, 'order': not going_on, 'confirmed': not needs_second or bool(second),
            'going_on': going_on, 'stretches': [] if going_on else stretches(message, list(dict.fromkeys(found)))}


@contextlib.contextmanager
def slot():
    """One of the judges that may run at once, or False."""
    store.folder('jobs')
    for n in range(SLOTS):
        handle = os.fdopen(os.open(os.path.join(store.root(), f'slot-{n}.lock'), os.O_WRONLY | os.O_CREAT, 0o600), 'w')
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            continue
        with handle:
            yield True
        return
    yield False


def job_path(name, suffix='json'):
    return os.path.join(store.root(), 'jobs', f'{store.safe(name)}.{suffix}')


def start(name, job):
    """Leave the job and start its judge, detached."""
    store.folder('jobs')
    with contextlib.suppress(FileNotFoundError):
        os.remove(job_path(name, 'result'))
    store.write_json(job_path(name), job)
    command = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           'message-triage')
    subprocess.Popen([sys.executable, '-B', command, '_judge', name], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def result(name):
    return store.read_json(job_path(name, 'result'))


def wait(name, until):
    """What the judge has said by `until`: its final result, or what it has so far (None for nothing)."""
    while True:
        found = result(name)
        if found and found.get('done'):
            return found
        if time.time() >= until:
            return found
        time.sleep(0.05)


def run(name):
    """The judge process. The job holds his words, so it does not outlive the judge, however it ends."""
    job = store.read_json(job_path(name))
    if not job:
        return
    try:
        _judge(name, job)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(job_path(name))


def _judge(name, job):
    """The small model, and the strong one for what skips work or is doubtful."""
    cfg = owner.applied(config.load())[0]
    project, message, data, until = job.get('project'), job['message'], job['data'], job['until']
    out = {'calls': 0, 'done': False, 'cause': ''}

    def publish(done):
        if not owner.applied(config.load())[0]['enabled']:        # switched off meanwhile: nothing is left behind
            for suffix in ('json', 'result'):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(job_path(name, suffix))
            return False
        store.write_json(job_path(name, 'result'), dict(out, done=done))
        return True

    requests = ledger.open_requests(cfg['ledger_command'], project)
    if requests:
        data = dict(data, open_requests=[str(one['text'])[:500] for one in requests])
        out['ledger_id'] = ledger.identifier(requests, message)
    with slot() as free:
        if not free:
            out.update(cause='too many judges at once', verdict=verdict(message, None, None))
            publish(True)
            return

        def one(model, task, payload):
            return ask(cfg, model, task, payload, until - time.time(), project)

        def partial(found):
            out.update(found)
            return publish(False)

        found = chain(cfg, message, data, one, partial)
        if found is not None:
            out.update(found)
            publish(True)


def chain(cfg, message, data, ask_one, partial=None):
    """The whole judgment of one message: the small model, and the strong one for what skips work or is doubtful.
    `partial` gets what the first one said before the second is asked, and stops the chain by returning False."""
    models, out = cfg['models'], {'calls': 0, 'cause': ''}
    first, cause = ask_one(models[0], 'classify', data)
    out['calls'] += cause not in ('daily bound', 'reserve provider', 'day count unreadable')
    if first is None:
        return dict(out, cause=cause, verdict=verdict(message, None, None))
    out.update(first=first['kind'], verdict=verdict(message, first, None))
    if first['kind'] not in ('conversation', 'doubtful') and not first['going_on']:
        return out
    if partial and not partial(out):
        return None
    second, cause = ask_one(models[1], 'classify', data)
    out['calls'] += cause not in ('daily bound', 'reserve provider', 'day count unreadable')
    return dict(out, verdict=verdict(message, first, second or False), second=second['kind'] if second else '',
                cause=cause)
