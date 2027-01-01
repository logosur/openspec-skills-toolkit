"""What a process or a command is: a test, a watcher of the supervision, a wait, a window of the owner (D12, D13). Only the
program that executes says it, never a word among its arguments."""
import contextlib
import os
import re
import shlex

from .. import census, settings, stalls, waits

SHELLS = {'bash', 'sh', 'zsh', 'dash', 'ksh', 'fish'}
INTERPRETERS = SHELLS | {'python', 'node', 'nodejs', 'php', 'ruby', 'perl', 'java', 'bun', 'deno'}
# their options that take the next word with them
WITH_VALUE = {'-d', '-W', '-X', '-r', '--require', '--import', '--loader', '-I', '-cp', '-classpath', '-c', '-o', '-O'}
RUNNERS = {'pytest', 'py.test', 'unittest', 'nose2', 'behave', 'robot', 'phpunit', 'paratest', 'pest', 'behat', 'codecept',
           'phpspec', 'jest', 'vitest', 'mocha', 'ava', 'karma', 'cypress', 'rspec', 'cucumber', 'bats', 'prove', 'ctest',
           'maestro', 'flutter_tester',
           'gradle', 'gradlew', 'javac', 'kotlinc', 'rustc', 'cc1', 'cc1plus', 'clang', 'ninja', 'xcodebuild', 'webpack',
           'tsc', 'esbuild'}
BY_FIRST_WORD = {'go', 'cargo', 'flutter', 'dart', 'artisan', 'playwright', 'mvn', 'docker', 'compose', 'buildx', 'next',
                 'vite', 'astro'}
STAYS_UP = {'--watch', '-w', 'serve', 'dev'}
VERSION = re.compile(r'(?<=[a-z])[\d.]+$')
EXTENSION = re.compile(r'\.(?:py|js|mjs|cjs|ts|php|phar|rb|pl|sh|jar|exe)$')
TOOLKIT = ('cloud-tests', 'heavy-job', 'supervisor-lock')
WATCHERS = {'wait': '--owner', 'wait-closer': '--session'}         # and the option that says whose it is
WRAPPERS = {'timeout', 'env', 'nohup', 'exec', 'setsid', 'nice', 'ionice', 'stdbuf', 'time'}
GIT_LEFT = ('fsmonitor--daemon', 'credential-cache--daemon', 'maintenance')
APPLICATION = ('claude-desktop', 'Claude.app')
CLOCKS = {'sleep', 'wait', 'inotifywait', 'watch'}
PUNCTUATION = set('();<>|&\n`')


def name_of(word):
    """A program without its folder, its extension and its version."""
    name = EXTENSION.sub('', os.path.basename(word))
    return name if name in RUNNERS else VERSION.sub('', name)


def program(argv):
    """(name, the words after it) of what a process executes: its first word, or the script or the module that its
    interpreter runs. ('', []) for an interpreter without either."""
    if not argv:
        return '', []
    name = name_of(argv[0])
    if name not in INTERPRETERS:
        return name, argv[1:]
    n = 1
    while n < len(argv):
        word = argv[n]
        if word == '-m' and name == 'python' or word == '-jar' and name == 'java':
            return (name_of(argv[n + 1]), argv[n + 2:]) if n + 1 < len(argv) else ('', [])
        if word in ('--test',) and name in ('node', 'nodejs'):
            return 'node --test', argv[n + 1:]
        if word in ('-c', '-e', '--eval'):
            return '', []                       # the text of an order, not a program
        if not word.startswith('-'):
            return name_of(word), argv[n + 1:]
        n += 2 if word in WITH_VALUE and '=' not in word else 1
    return '', []


def is_test(argv):
    """True when this process is a test runner or a compiler."""
    name, rest = program(argv)
    if not name or STAYS_UP & set(rest):
        return False
    first = next((w for w in rest if not w.startswith('-')), '')
    return (name in RUNNERS or name in settings.CONFIG.get('test_runners', []) or name == 'node --test'
            or name.startswith('bats-exec-') or name.endswith('.test')
            or name in BY_FIRST_WORD and first in ('test', 'build')
            or name == 'manage' and first == 'test')


def tests_in(snap, pids):
    return [pid for pid in pids if is_test((snap.procs.get(pid) or {}).get('argv') or [])]


def listening(snap, pids):
    """True when one of these processes accepts connections on a port."""
    sockets = set()
    for pid in pids:
        folder = os.path.join(snap.root, str(pid), 'fd')
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            with contextlib.suppress(OSError):
                target = os.readlink(os.path.join(folder, name))
                if target.startswith('socket:['):
                    sockets.add(target[len('socket:['):-1])
    for table in ('tcp', 'tcp6') if sockets else ():
        with contextlib.suppress(OSError):
            with open(os.path.join(snap.root, 'net', table)) as fh:
                if any(row[3:4] == ['0A'] and row[9] in sockets for row in map(str.split, fh)):
                    return True
    return False


# ---------------------------------------------------------------- one command

def simple(command):
    """The words of a command that is only one program, after a `cd` and variables of its own, or None."""
    try:
        lexer = shlex.shlex(command.strip().replace('\n', ' ; '), posix=True, punctuation_chars=';&|()<>')
        lexer.whitespace_split, lexer.commenters = True, ''
        words = list(lexer)
    except ValueError:
        return None
    if '`' in command or '$(' in command or '<(' in command or '>(' in command:
        return None
    # what it prints may go to a file
    out, n = [], 0
    while n < len(words):
        word = words[n]
        if word and set(word) <= {'<', '>', '&'} and '>' in word:
            if out and out[-1].isdigit():
                out.pop()
            n += 2
            continue
        out.append(word)
        n += 1
    words = out
    while words:
        if words[0] == 'cd' and len(words) > 2 and words[2] in ('&&', ';'):
            words = words[3:]
        elif re.match(r'\w+=', words[0]):
            words = words[2:] if words[1:2] == [';'] else words[1:]
        else:
            break
    while words and words[-1] == ';':
        words.pop()
    return None if not words or any(w and set(w) <= set(';&|()<>') for w in words) else words


def toolkit_order(words):
    """(tool, order, the rest) when these words run one of the tools of the toolkit, else ('', '', [])."""
    words = list(words or [])
    if words and name_of(words[0]) in ('python', 'bash'):
        words = words[1:]
    name = os.path.basename(words[0]) if words else ''
    return (name, words[1] if len(words) > 1 else '', words[2:]) if name in TOOLKIT else ('', '', [])


def this_machine_s(script, cwd):
    """True for the file of the `supervisor-lock` that runs this, or of the one installed for this user."""
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), *['..'] * 3, 'supervisor-lock')
    path = os.path.realpath(os.path.join(cwd or '/', script))
    return os.path.isfile(path) and path in {os.path.realpath(p) for p in (here, os.path.expanduser('~/.claude/scripts/supervisor-lock'))}


def only_watcher(session, pid, snap):
    """True when all that runs under an order of the session is a watcher of the supervision of its own, and the shells and the
    wrappers that started it. The processes say it, never the text of the order."""
    tree = snap.subtree(pid)
    for child in tree:
        argv = list(snap.procs[child]['argv'])
        tool, order, rest = toolkit_order(argv)
        if tool != 'supervisor-lock' or order not in WATCHERS:
            continue
        whose = {b for a, b in zip(rest, rest[1:]) if a == WATCHERS[order]} | {
            r.split('=', 1)[1] for r in rest if r.startswith(WATCHERS[order] + '=')}
        above = tree & snap.ancestors(child)
        if this_machine_s(argv[argv.index(order) - 1], snap.cwd(child)) and not tree - above - snap.subtree(child) \
                and all(name_of((snap.procs[p]['argv'] or [''])[0]) in SHELLS | WRAPPERS for p in above) \
                and whose and whose <= set(census.session_aliases(session)):
            return True
    return False


def unwrapped(words):
    """The words of an order without the programs in front that only start it."""
    while words and os.path.basename(words[0]) in WRAPPERS:
        words = words[1:]
        while words and (words[0].startswith('-') or re.fullmatch(r'\d+[smhd]?|\w+=.*', words[0])):
            words = words[1:]
    return words


def waited_job(command):
    """('job' | 'run', id) of a command that only waits for a job of the queue or a cloud run (R2e), or None."""
    words = unwrapped(simple(command))
    tool, order, rest = toolkit_order(words)
    target = next((w for w in rest if re.match(r'\d{8}-\d{4,6}', w)), '')
    if target and tool == 'heavy-job' and order == 'wait':
        return 'job', target
    if target and tool == 'cloud-tests' and order in ('wait', 'build-wait'):
        return 'run', target
    return None


def clock_wait(command):
    """True for a command that waits by the clock: two of them are alike whatever they look at."""
    words = re.findall(r'[\w./-]+', command)
    return bool(CLOCKS & {os.path.basename(w) for w in words}) or 'timeout' in words \
        or bool(re.search(r'\btail\s+(?:\S+\s+)*?-[a-zA-Z]*[fF]|\btail\s.*--follow', command))


def only_way_out(command):
    """True for a loop that ends only when what it waits for comes."""
    text = (stalls.LEAD.sub('', command) or command).strip()
    return bool(re.match(r'(?:until|while)\b', text)) and not re.search(
        r'\|\||SECONDS|\btimeout\b|\bbreak\b|\bdate\b|\(\(|-(?:gt|ge|lt|le)\b|\bexit\b', text)


def program_of(command):
    """The program a command runs, to tell whether the next one is the same: its name, and for an interpreter its script."""
    text = re.split(r'&&|\|\||[;|\n]', (stalls.LEAD.sub('', command) or command).strip())[0]
    try:
        words = shlex.split(text)
    except ValueError:
        words = text.split()
    words = [w for w in words if not re.match(r'\w+=', w)]
    if not words:
        return ''
    return f'{name_of(words[0])} {program(words)[0] or next((w for w in words[1:] if w.startswith("-")), "")}'


# ---------------------------------------------------------------- what is not work of anybody

def exe_of(snap, pid):
    try:
        return re.sub(r' \(deleted\)$', '', os.readlink(os.path.join(snap.root, str(pid), 'exe')))
    except OSError:
        return ''


def window(exe, argv):
    """True for a program of `window_programs`, or for a helper of one, which is in its folder."""
    names = set(settings.CONFIG.get('window_programs', []))
    folder = os.path.dirname(exe)
    return bool(exe) and '--headless' not in ' '.join(argv) and (
        os.path.basename(exe) in names or os.path.basename(folder) in names
        or any(os.path.isfile(os.path.join(folder, name)) for name in names if folder not in ('/usr/bin', '/bin', '/usr/local/bin')))


def nobody_s(snap, pid, unfinished):
    """True for a tree that nobody launched as work (D13). `unfinished(tool, id)` tells whether the job or the run that a
    poller looks after goes on."""
    for other in {pid} | snap.ancestors(pid):
        exe, argv = exe_of(snap, other), snap.procs[other]['argv']
        if window(exe, argv) or any(part in APPLICATION for part in exe.split('/')):
            return True
    exe, argv = exe_of(snap, pid), snap.procs[pid]['argv']
    if os.path.basename(exe) == 'git' and any(word in argv[1:4] for word in GIT_LEFT):
        return True
    tool, order, rest = toolkit_order(argv)
    if not tool or '/.claude/scripts/' not in ' '.join(argv[:2]):
        return False
    targets = [w for w in rest if re.match(r'\d{8}-\d{4,6}', w)]
    return tool == 'supervisor-lock' or not targets or any(unfinished(tool, t) for t in targets)


def marks(snap, pid):
    """The session whose command started a process, by its environment, or ''. Nothing else of it is kept."""
    try:
        with open(os.path.join(snap.root, str(pid), 'environ'), 'rb') as fh:
            names = dict(e.split(b'=', 1) for e in fh.read().split(b'\0') if b'=' in e)
    except (OSError, ValueError):
        return ''
    if b'CLAUDE_CODE_CHILD_SESSION' not in names or b'CLAUDE_PROJECT_DIR' in names:
        return ''
    return names.get(b'CLAUDE_CODE_SESSION_ID', b'').decode('utf-8', 'replace')


_MARKS = {}


def started_by(snap):
    """{session: [top pid of each tree]} of the processes that say which session started them. Read once per snapshot."""
    if getattr(snap, 'started', None) is not None:
        return snap.started
    found = {}
    for pid, proc in snap.procs.items():
        key = (snap.root, pid, proc['start'])
        if key not in _MARKS:
            _MARKS[key] = marks(snap, pid)
        found[pid] = _MARKS[key]
    for key in [k for k in _MARKS if k[1] not in snap.procs]:
        del _MARKS[key]
    snap.started = {}
    for pid, session in found.items():
        if session and found.get(snap.procs[pid]['ppid']) != session:
            snap.started.setdefault(session, []).append(pid)
    return snap.started
