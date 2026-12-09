"""The section a project adds to its supervision reports (override key `reports_sections` of the piece `supervision`).

The project declares `{"heading": ..., "argv": [...]}`; the collector runs it and prints its stdout as section 7. The key
is honoured as soon as it is written, so what runs is limited by rails: relative elements stay inside the repository,
at least one element is a file tracked at the checkout's HEAD (an untracked file planted in a clone never runs), an
absolute program must be a known interpreter found on PATH, there is no shell, the environment is reduced, and the
time and the size of the output are capped. `run` never raises: a failure is a reason, and the report carries on."""
import os
import shutil
import signal
import subprocess
import time
import select

from . import settings

INTERPRETERS = ('python3', 'python', 'bash', 'sh', 'node', 'php')
ENV_KEYS = ('PATH', 'HOME', 'LANG', 'TZ')
REASONS = ('invalid', 'exit', 'timeout', 'too-long', 'encoding', 'empty', 'error')


def declared(owner):
    """The project's declaration, or None when it declares nothing or something malformed."""
    checkout = owner.get('checkout')
    if not checkout or not os.path.isdir(checkout):
        return None
    value = settings.project_get('supervision', 'reports_sections', checkout)
    return value if isinstance(value, dict) else None


def inside(root, path):
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False


def tracked_at_head(root, path):
    """True when `path` (inside `root`) is a regular file that git lists as a blob at the HEAD of `root`."""
    rel = os.path.relpath(path, root)
    if rel.startswith('..') or not os.path.isfile(path):
        return False
    try:
        out = subprocess.run(['git', '-C', root, 'ls-tree', 'HEAD', '--', rel], capture_output=True, text=True,
                             timeout=20, stdin=subprocess.DEVNULL, env=reduced_env())
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0 and any(line.split('\t')[0].split()[1:2] == ['blob'] for line in out.stdout.splitlines())


def reduced_env(extra=None):
    env = {key: os.environ[key] for key in ENV_KEYS if key in os.environ}
    env.setdefault('LANG', 'C.UTF-8')
    env.update(extra or {})
    return env


def check(root, argv):
    """True when `argv` passes the rails for the repository at `root` (a real path)."""
    program = argv[0]
    if os.path.isabs(program):
        found = shutil.which(os.path.basename(program))
        if os.path.basename(program) not in INTERPRETERS or not found \
                or os.path.realpath(found) != os.path.realpath(program):
            return False
    elif '/' not in program and program not in INTERPRETERS:
        return False
    tracked = False
    for index, element in enumerate(argv):
        if index == 0 and (os.path.isabs(element) or '/' not in element):
            continue
        path = os.path.realpath(os.path.join(root, element))
        if not inside(root, path):
            return False
        if not tracked and tracked_at_head(root, path):
            tracked = True
    return tracked


def capture(argv, root, env, timeout, cap):
    """(stdout bytes, reason or None). The process group is killed on a timeout or an output past `cap` bytes."""
    try:
        proc = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, shell=False, start_new_session=True)
    except OSError:
        return b'', 'error'
    chunks, size, reason = [], 0, None
    deadline = time.monotonic() + timeout
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                reason = 'timeout'
                break
            ready, _, _ = select.select([proc.stdout], [], [], min(left, 0.2))
            if ready:
                data = os.read(proc.stdout.fileno(), 65536)
                if not data:
                    break
                chunks.append(data)
                size += len(data)
                if size > cap:
                    reason = 'too-long'
                    break
            elif proc.poll() is not None:
                break
    finally:
        if reason or proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
        try:
            proc.wait(timeout=5)
        except subprocess.SubprocessError:
            pass
        proc.stdout.close()
    if reason is None and proc.returncode != 0:
        reason = 'exit'
    return b''.join(chunks), reason


def run(owner, due, now):
    """(section, reason): `section` is `{'heading', 'text'}` (an empty text when the command failed) or None when the
    project declares nothing or the declaration breaks a rail; `reason` is one of REASONS or None. Never raises."""
    try:
        spec = declared(owner)
        if spec is None:
            return None, None
        root = os.path.realpath(owner['checkout'])
        argv = spec['argv']
        if not check(root, argv):
            return None, 'invalid'
        limits = settings.REPORTS
        from . import reports
        stamp = reports.wall(due['epoch'], reports.zone()).astimezone().isoformat(timespec='seconds')
        env = reduced_env({'SUPERVISOR_REPORT_NOW': stamp, 'SUPERVISOR_REPORT_SLOT': due['id']})
        out, reason = capture(argv, root, env, limits['section_timeout_s'], limits['section_max_chars'] * 4)
        heading = spec['heading'].strip()
        if reason is None:
            try:
                text = out.decode('utf-8').strip('\n')
            except UnicodeDecodeError:
                return {'heading': heading, 'text': ''}, 'encoding'
            if len(text) > limits['section_max_chars']:
                return {'heading': heading, 'text': ''}, 'too-long'
            if not text.strip():
                return {'heading': heading, 'text': ''}, 'empty'
            return {'heading': heading, 'text': text}, None
        return {'heading': heading, 'text': ''}, reason
    except Exception:
        try:
            from . import reports
            import traceback
            reports.log_error('report_sections\n' + traceback.format_exc())
        except Exception:
            pass
        return None, 'error'
