"""Waits alive inside the sessions of a supervision: read from /proc, classified from facts, signalled and gated.

A wait is a Bash-tool command that only waits (a poll loop with `sleep`, `heavy-job wait`, `cloud-tests wait`, a
follow, a bare sleep). `snapshot` reads /proc once; `session_waits` finds the waits under the CLI process of each live
session of the supervision; `classify` gives each one a class from facts about its target (design D3). A class that needs
action is a dead wait: `poll` signals it (DEADWAIT, with escalation) and writes the cache the Stop hooks read;
`stop_block` and `own_stop_block` are those hooks' checks; `gate_decide` is the launch gate `wait-gate` (D9).

The module imports only `settings` and `util` at load time (the launch gate loads it on its own); everything else is
imported where it is used.
"""
import json
import os
import re
import shlex
import subprocess
import time

from . import settings, util

DEAD_CLASSES = ('JOB_DONE', 'TARGET_DEAD', 'STALE_OUTPUT', 'DEVELOPER', 'UNBOUNDED')
CLASSES = DEAD_CLASSES + ('OVERLONG', 'QUEUED_TARGET', 'LIVE', 'UNKNOWN_TARGET')
DEAD_GRACE_S = 120            # a wait younger than this may be about to end by itself: never judged dead
CACHE_FRESH_S = 1200
DEFAULT_CLOUD_WAIT_S = 3600   # `cloud-tests wait` without --timeout
DEFAULT_BUILD_WAIT_S = 3600   # `cloud-tests build-wait` without --timeout-min
MAX_STEP = 3
DETACHED_ID = r'\d{8}-\d{6}-[0-9a-f]{6}'
RUN_ID = r'\d{8}-\d{6}-[0-9a-f]{4}'
SENT_DELIVERIES = ('delivered', 'queued', 'error')
ATTENDING = ('delivered', 'queued')


def proc_root():
    return os.environ.get('SUPERVISOR_PROC_ROOT') or '/proc'


# ---------------------------------------------------------------- /proc

class Snapshot:
    """One pass over the processes of the current uid: pid -> {ppid, argv, start (epoch s)}."""

    def __init__(self, root=None):
        self.root = root or proc_root()
        self.procs = {}
        self.children = {}
        self._open = None
        boot = self._boot_time()
        tick = os.sysconf('SC_CLK_TCK') or 100
        uid = os.getuid()
        try:
            names = os.listdir(self.root)
        except OSError:
            names = []
        for name in names:
            if not name.isdigit():
                continue
            base = os.path.join(self.root, name)
            try:
                if os.stat(base).st_uid != uid:
                    continue
                with open(os.path.join(base, 'cmdline'), 'rb') as fh:
                    argv = [a for a in fh.read().decode('utf-8', 'replace').split('\0') if a != '']
                with open(os.path.join(base, 'stat')) as fh:
                    stat = fh.read()
                fields = stat[stat.rfind(')') + 2:].split()
                ppid, start = int(fields[1]), int(fields[19]) / tick + boot
            except (OSError, ValueError, IndexError):
                continue
            pid = int(name)
            self.procs[pid] = {'ppid': ppid, 'argv': argv, 'start': start}
            self.children.setdefault(ppid, []).append(pid)

    def _boot_time(self):
        try:
            with open(os.path.join(self.root, 'stat')) as fh:
                for line in fh:
                    if line.startswith('btime '):
                        return float(line.split()[1])
        except (OSError, ValueError, IndexError):
            pass
        try:
            with open(os.path.join(self.root, 'uptime')) as fh:
                return time.time() - float(fh.read().split()[0])
        except (OSError, ValueError, IndexError):
            return time.time()

    def alive(self, pid):
        return pid in self.procs

    def cwd(self, pid):
        try:
            return os.readlink(os.path.join(self.root, str(pid), 'cwd'))
        except OSError:
            return None

    def subtree(self, pid):
        out, stack = set(), [pid]
        while stack:
            cur = stack.pop()
            if cur in out:
                continue
            out.add(cur)
            stack.extend(self.children.get(cur, []))
        return out

    def ancestors(self, pid):
        out, cur = set(), self.procs.get(pid, {}).get('ppid')
        while cur and cur not in out and cur in self.procs:
            out.add(cur)
            cur = self.procs[cur]['ppid']
        return out

    def holders(self, path):
        """Pids that hold `path` open (read lazily, once per snapshot: the fd links of every process)."""
        if self._open is None:
            self._open = {}
            for pid in self.procs:
                fd_dir = os.path.join(self.root, str(pid), 'fd')
                try:
                    for fd in os.listdir(fd_dir):
                        try:
                            self._open.setdefault(os.readlink(os.path.join(fd_dir, fd)), set()).add(pid)
                        except OSError:
                            continue
                except OSError:
                    continue
        return self._open.get(path, set())


def snapshot(root=None):
    return Snapshot(root)


def bash_tool_command(argv):
    """The command a Bash-tool shell was given (`bash -c 'source <…/shell-snapshots/…> … eval <command> …'`), or None."""
    if len(argv) < 3 or os.path.basename(argv[0]) not in ('bash', 'sh', 'zsh') or '-c' not in argv:
        return None
    text = argv[argv.index('-c') + 1] if argv.index('-c') + 1 < len(argv) else ''
    if 'shell-snapshots' not in text:
        return None
    at = text.find('eval ')
    if at < 0:
        return None
    rest = text[at + 5:]
    try:
        return shlex.split(rest)[0]
    except (ValueError, IndexError):
        m = re.match(r"\s*'(.*)'(?:\s|$)", rest, re.S)
        return m.group(1) if m else None


# ---------------------------------------------------------------- parsing a wait

WATCHER = re.compile(r'supervisor-lock(?![\w-]).*?(?<![\w-])wait(?:-closer)?(?![\w-])', re.S)
HEAVY_RUN = re.compile(r'^\s*(?:\S*/)?heavy-job\s+(?:run|hold)\b')
HEAVY_WAIT = re.compile(r'(?<![\w-])heavy-job\s+wait(?![\w-])')
HEAVY_MEMORY = re.compile(r'(?<![\w-])heavy-job\s+memory\b[^\n;&|)]*--wait')
CLOUD_WAIT = re.compile(r'(?<![\w-])cloud-tests\s+wait(?![\w-])')
BUILD_WAIT = re.compile(r'(?<![\w-])cloud-tests\s+build-wait(?![\w-])')
LOOP = re.compile(r'\b(until|while)\b(.*?)(?:;|\n|&&)\s*do\b(.*)\bdone\b', re.S)
FOR_LOOP = re.compile(r'\bfor\b(.*?)(?:;|\n)\s*do\b(.*)\bdone\b', re.S)
SLEEP = re.compile(r'\bsleep\s+(\d+(?:\.\d+)?)([smhd]?)(?![\w.])')
BARE_SLEEP = re.compile(r'^\s*sleep\s+(\d+(?:\.\d+)?)([smhd]?)\s*$')
FOLLOW = re.compile(r'(?<![\w-])(?:tail\s+(?:-[A-Za-z]*[fF][A-Za-z]*|--follow(?:=\w+)?)\b|inotifywait\b[^\n;&|]*\s-\w*m)')
COUNTED = re.compile(r'\$\(\s*seq\s+(?:\d+\s+)?(\d+)\s*\)|\{\s*\d+\s*\.\.\s*(\d+)\s*\}|'
                     r'\(\(\s*\w+\s*=\s*\d+\s*;\s*\w+\s*<=?\s*(\d+)')
UNITS = {'': 1, 's': 1, 'm': 60, 'h': 3600, 'd': 86400}


def duration(number, unit=''):
    return float(number) * UNITS.get(unit or '', 1)


def leading_timeout(text):
    """(seconds, the command after it) when `text` starts with `timeout [options] DURATION`, else (None, text)."""
    m = re.match(r'\s*(?:\S*/)?timeout\s+', text)
    if not m:
        return None, text
    rest = text[m.end():]
    while True:
        opt = re.match(r'(-\S+)\s+', rest)
        if not opt:
            break
        rest = rest[opt.end():]
        if opt.group(1) in ('-s', '-k', '--signal', '--kill-after'):
            skip = re.match(r'\S+\s+', rest)
            rest = rest[skip.end():] if skip else rest
    d = re.match(r'(\d+(?:\.\d+)?)([smhd]?)(?:\s+|$)', rest)
    if not d:
        return None, text
    return duration(d.group(1), d.group(2)), rest[d.end():]


def timeout_before_loop(text):
    """The bound of a `timeout N` that starts a command before any loop of `text`, or None."""
    kw = re.search(r'\b(?:until|while|for)\b', text)
    limit = kw.start() if kw else len(text)
    for m in re.finditer(r'(?:^|&&|;|\|\||\()\s*((?:\S*/)?timeout\s+[^\n]*)', text):
        if m.start(1) >= limit:
            break
        seconds, _rest = leading_timeout(m.group(1))
        if seconds is not None:
            return seconds
    return None


def segment(text, match):
    """The simple command that starts at `match` (up to the next ; & | newline or closing parenthesis)."""
    tail = text[match.start():]
    end = re.search(r'[;&|\n)]', tail)
    return tail[:end.start()] if end else tail


def option_seconds(seg, name, scale=1.0):
    m = re.search(r'(?<![\w-])' + re.escape(name) + r'(?:=|\s+)(\d+(?:\.\d+)?)', seg)
    return float(m.group(1)) * scale if m else None


def assignments(text):
    return {m.group(1): m.group(2).strip('"\'') for m in
            re.finditer(r'(?<![\w$-])([A-Za-z_]\w*)=("[^"]*"|\'[^\']*\'|[^\s;&|()]+)', text)}


def substitute(value, variables, home):
    def var(m):
        name = m.group(1) or m.group(2)
        return variables.get(name, os.environ.get('HOME', home) if name == 'HOME' else m.group(0))
    out = re.sub(r'\$\{(\w+)\}|\$(\w+)', var, value)
    if out.startswith('~'):
        out = os.path.expanduser(out) if not home else home + out[1:]
    return out


def shell_tokens(seg):
    try:
        return shlex.split(seg)
    except ValueError:
        return seg.split()


def file_of_reader(seg, command):
    """The file argument of a `grep`, `tail` or `cat` simple command, or None."""
    toks = shell_tokens(seg)
    if not toks or os.path.basename(toks[0]) != command:
        return None
    positional, i, pattern_given = [], 1, False
    takes = {'grep': ('-e', '-f', '-m', '-A', '-B', '-C', '--regexp', '--file', '--max-count'),
             'tail': ('-n', '-c', '--lines', '--bytes', '-s', '--sleep-interval', '--pid'), 'cat': ()}[command]
    while i < len(toks):
        tok = toks[i]
        if tok == '--':
            positional += toks[i + 1:]
            break
        if tok.startswith('-') and tok != '-':
            if tok in takes:
                pattern_given = pattern_given or tok in ('-e', '--regexp', '-f', '--file')
                i += 1
        else:
            positional.append(tok)
        i += 1
    if command == 'grep' and not pattern_given and positional:
        positional = positional[1:]
    files = [t for t in positional if not t.startswith('-')]
    return files[0] if files else None


OTHER_WORK_FILLER = re.compile(
    r"""\btimeout\s+(?:-\S+\s+)*\d+\w*|\b(?:bash|sh)\s+-c\b|\bcd\s+\S+|\bexport\s+\S+|\bset\s+[-+]\w+|\becho\b[^;&|\n]*"""
    r"""|\b(?:true|false)\b|(?<![\w$-])[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|[^\s;&|()]+)|\d*[<>]+&?\S*|[;&|(){}!:\n'"\s]""")


def has_other_work(text, start, end):
    """True when `text` outside [start, end) holds a command that is not a wait's own scaffolding: the command then
    does more than wait, and its age alone says nothing about it."""
    rest = text[:start] + ' ' + text[end:]
    return bool(OTHER_WORK_FILLER.sub(' ', rest).strip())


def parse_wait(cmd):
    """The wait a command is, or None: {shape, canonical, bound_s, job, runs, pids, pgreps, files, absence,
    command}. `bound_s` is None when nothing bounds it."""
    text = (cmd or '').strip()
    if not text or WATCHER.search(text):
        return None
    lead_bound, inner = leading_timeout(text)
    if HEAVY_RUN.match(inner):
        return None
    bounds = []
    if lead_bound is not None:
        bounds.append(lead_bound)
    elif (b := timeout_before_loop(text)) is not None:
        bounds.append(b)
    wait = {'command': text, 'canonical': None, 'pids': [], 'pgreps': [], 'files': [], 'content': [], 'absence': None,
            'jobs': re.findall(r'(?<![\w-])(' + DETACHED_ID + r')(?![\w-])', text),
            'runs': re.findall(r'(?<![\w-])(' + RUN_ID + r')(?![\w-])', text)}
    variables = assignments(text)
    canon, span_ = None, None
    m = HEAVY_WAIT.search(text)
    if m:
        seg = segment(text, m)
        canon, t = 'heavy-job wait', option_seconds(seg, '--timeout')
        span_ = (m.start(), m.start() + len(seg))
        if t:
            bounds.append(t)
    elif (m := HEAVY_MEMORY.search(text)):
        seg = segment(text, m)
        canon, t = 'heavy-job memory --wait', option_seconds(seg, '--max-wait')
        span_ = (m.start(), m.start() + len(seg))
        if t:
            bounds.append(t)
    elif (m := BUILD_WAIT.search(text)):
        canon = 'cloud-tests build-wait'
        seg = segment(text, m)
        span_ = (m.start(), m.start() + len(seg))
        t = option_seconds(seg, '--timeout-min', 60)
        bounds.append(t if t else DEFAULT_BUILD_WAIT_S)
    elif (m := CLOUD_WAIT.search(text)):
        canon = 'cloud-tests wait'
        seg = segment(text, m)
        span_ = (m.start(), m.start() + len(seg))
        t = option_seconds(seg, '--timeout')
        bounds.append(t if t else DEFAULT_CLOUD_WAIT_S)
    if canon:
        wait.update(shape='canonical', canonical=canon)
    else:
        loop = LOOP.search(text)
        counted = None
        if not loop:
            fl = FOR_LOOP.search(text)
            if fl and SLEEP.search(fl.group(2)) and (c := COUNTED.search(fl.group(1))):
                counted = int(next(g for g in c.groups() if g))
                s = SLEEP.search(fl.group(2))
                bounds.append(counted * duration(s.group(1), s.group(2)))
                loop = fl
        if loop and SLEEP.search(text):
            wait['shape'] = 'poll loop'
            span_ = (loop.start(), loop.end())
            cond, body = (loop.group(2), loop.group(3)) if loop.re is LOOP else (loop.group(1), loop.group(2))
            keyword = loop.group(1) if loop.re is LOOP else 'for'
            scan_loop(wait, keyword, cond, body, variables)
        elif FOLLOW.search(inner):
            wait['shape'] = 'follow'
            fm = FOLLOW.search(inner)
            span_ = (text.find(fm.group(0)), text.find(fm.group(0)) + len(segment(inner, fm)))
            target = file_of_reader(segment(inner, fm), 'tail')
            if target:
                wait['content'].append(substitute(target, variables, ''))
        else:
            sm = BARE_SLEEP.match(inner)
            if sm:
                wait['shape'] = 'sleep'
                span_ = (0, len(text))
                bounds.append(duration(sm.group(1), sm.group(2)))
            elif re.match(r'\s*sleep\s+infinity\s*$', inner):
                wait['shape'] = 'sleep'
                span_ = (0, len(text))
            else:
                return None
    wait['bound_s'] = min(bounds) if bounds else None
    wait['compound'] = bool(span_) and has_other_work(text, *span_)
    wait['variables'] = variables
    return wait


def scan_loop(wait, keyword, cond, body, variables):
    """Fills the targets of a poll loop from what its condition tests (and the body's reads of files)."""
    for m in re.finditer(r'(!\s*)?\bkill\s+-0\s+(\S+)|(!\s*)?\bps\s+-p\s+(\S+)|(!\s*)?/proc/(\d+)', cond):
        neg = bool(m.group(1) or m.group(3) or m.group(5))
        wait['pids'].append(substitute(m.group(2) or m.group(4) or m.group(6), variables, '').strip('"\''))
        wait['absence'] = (keyword == 'while') != neg if wait['absence'] is None else wait['absence']
    for m in re.finditer(r'(!\s*)?\b(pgrep|pidof)\b([^\n;&|)]*)', cond):
        toks = [t for t in shell_tokens(m.group(3)) if not re.match(r'^(?:\d*|&)[<>]', t)]
        full = any(t.startswith('-') and not t.startswith('--') and 'f' in t for t in toks)
        pats = [t for t in toks if not t.startswith('-')]
        if pats:
            wait['pgreps'].append({'pattern': substitute(pats[-1], variables, ''), 'full': full})
            wait['absence'] = (keyword == 'while') != bool(m.group(1)) if wait['absence'] is None else wait['absence']
    for m in re.finditer(r'(?:\[\[?|\btest)\s+(?:!\s*)?-[efsdrwL]\s+("[^"]*"|\'[^\']*\'|\S+)', cond):
        wait['files'].append(substitute(m.group(1).strip('"\''), variables, ''))
    for command in ('grep', 'tail', 'cat'):
        for m in re.finditer(r'(?<![\w-])' + command + r'\b[^\n;&|)]*', cond + '\n' + body):
            target = file_of_reader(m.group(0), command)
            if target:
                wait['content'].append(substitute(target, variables, ''))
    for m in re.finditer(r'(?<![\w-])ls\s+(?:-\w+\s+)*("[^"]*"|\'[^\']*\'|[^\s;&|)]+)', cond):
        wait['files'].append(substitute(m.group(1).strip('"\''), variables, ''))


def shape_label(wait):
    return wait['canonical'] or wait['shape']


# ---------------------------------------------------------------- developer paths

def developer_paths(configured=None):
    """The folders waiting for which is waiting for the developer: the `developer_wait_paths` of the config piece, with
    `$XDG_<NAME>_DIR` tokens resolved at run time (the variable, `xdg-user-dir`, then ~/Downloads or ~/Desktop)."""
    out = []
    for entry in (settings.DEVELOPER_WAIT_PATHS if configured is None else configured):
        m = re.fullmatch(r'\$\{?XDG_(\w+?)_DIR\}?', entry)
        path = ''
        if m:
            path = os.environ.get(f'XDG_{m.group(1)}_DIR', '')
            if not path:
                try:
                    path = subprocess.run(['xdg-user-dir', m.group(1)], capture_output=True, text=True,
                                          timeout=5).stdout.strip()
                except (OSError, subprocess.SubprocessError):
                    path = ''
            if not path or os.path.realpath(path) == os.path.realpath(os.path.expanduser('~')):
                path = os.path.join('~', {'DOWNLOAD': 'Downloads', 'DESKTOP': 'Desktop'}.get(m.group(1), m.group(1).title()))
        else:
            path = os.path.expandvars(entry)
        out.append(os.path.realpath(os.path.expanduser(path)))
    return out


def under(path, folders):
    real = os.path.realpath(os.path.expanduser(path))
    return any(real == f or real.startswith(f.rstrip('/') + '/') for f in folders)


# ---------------------------------------------------------------- targets

def detached_root():
    return os.path.expanduser(os.environ.get('HEAVY_JOB_DETACHED_DIR') or '~/.local/state/heavy-job/detached')


def detached_state(job_id, snap):
    """(state, exit record, log tail) of a detached heavy job: queued | running | finished | dead | unknown."""
    base = os.path.join(detached_root(), job_id)
    if not os.path.isdir(base):
        return 'unknown', None, ''
    job, runner, exit_info = (util.read_json(os.path.join(base, n)) for n in ('job.json', 'runner.json', 'exit.json'))
    if exit_info is not None:
        return 'finished', exit_info, log_tail(os.path.join(base, 'log'))
    if isinstance(runner, dict):
        argv = (snap.procs.get(runner.get('pid')) or {}).get('argv') or []
        if '_detached' in argv and job_id in argv:
            return ('running' if runner.get('admitted') else 'queued'), None, ''
        return 'dead', None, log_tail(os.path.join(base, 'log'))
    if isinstance(job, dict) and time.time() - (util.num(job.get('requested_ts')) or time.time()) > 60:
        return 'dead', None, log_tail(os.path.join(base, 'log'))
    return 'queued', None, ''


def log_tail(path, lines=2):
    try:
        with open(path, errors='replace') as fh:
            tail = [l.strip() for l in fh.readlines()[-lines:] if l.strip()]
    except OSError:
        return ''
    return util.clip(' / '.join(tail), 160)


def cloud_tests_bin():
    return os.path.expanduser(os.environ.get('CLOUD_TESTS_BIN') or os.environ.get('SUPERVISOR_CLOUD_TESTS')
                              or '~/.claude/scripts/cloud-tests')


def cloud_run_state(run, cwd):
    """`state` of a cloud run from the ledger entry `cloud-tests result RUN` prints (it reads the ledger only: no
    network, no launch), or None when it cannot be read."""
    path = cloud_tests_bin()
    if not os.path.isfile(path):
        return None
    try:
        out = subprocess.run([path, '--repo', cwd or os.getcwd(), 'result', run], capture_output=True, text=True,
                             timeout=20)
        data = json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return data.get('state') if isinstance(data, dict) else None


class Env:
    """What classification reads: the snapshot, the clock and the settings (overridable by tests)."""

    def __init__(self, snap=None, now=None, cwd=None, **cfg):
        self.snap = snap or snapshot()
        self.now = time.time() if now is None else now
        self.cwd = cwd
        self.unbounded_after_s = cfg.get('unbounded_after_s', settings.WAIT_UNBOUNDED_AFTER_MIN * 60)
        self.max_bound_s = cfg.get('max_bound_s', settings.max_bound_min(cwd) * 60)
        self.stale_s = cfg.get('stale_s', settings.WAIT_STALE_OUTPUT_MIN * 60)
        self.dev_paths = cfg.get('dev_paths') or developer_paths()
        self.grace_s = cfg.get('grace_s', float(os.environ.get('SUPERVISOR_WAITS_GRACE_S') or DEAD_GRACE_S))
        self.run_state = cfg.get('run_state', cloud_run_state)


def resolve_path(path, cwd, variables=None):
    path = os.path.expanduser(path)
    return path if os.path.isabs(path) else os.path.join(cwd or '', path)


def classify(wait, pid, env):
    """(class, proof) of a wait that runs as process `pid`, by the precedence of design D3."""
    snap, now = env.snap, env.now
    start = (snap.procs.get(pid) or {}).get('start')
    age = None if start is None else max(0, now - start)
    cwd = snap.cwd(pid) or env.cwd or ''
    mature = age is None or age >= env.grace_s
    queued = None
    for job in wait['jobs']:
        state, exit_info, tail = detached_state(job, snap)
        if state in ('finished', 'dead') and mature:
            if state == 'finished':
                code, ended = (exit_info or {}).get('code'), (exit_info or {}).get('ended') or ''
                at = f' a las {util.clock(ended)}' if ended else ''
                return 'JOB_DONE', (f'el trabajo {job} terminó con código {code}{at}'
                                    + (f'; últimas líneas: {tail}' if tail else ''))
            return 'JOB_DONE', f'el trabajo {job} murió sin dejar código de salida' + (f'; últimas líneas: {tail}' if tail else '')
        if state == 'queued':
            queued = job
    if wait['canonical'] or wait['runs']:
        for run in wait['runs']:
            state = env.run_state(run, cwd)
            if state in ('done', 'mismatch', 'expired', 'local') and mature:
                return 'JOB_DONE', f'la ejecución en la nube {run} ya terminó ({state})'
    if mature:
        for raw in wait['pids']:
            if raw.isdigit() and not snap.alive(int(raw)):
                return 'TARGET_DEAD', f'el pid {raw} ya no existe'
        for p in wait['pgreps']:
            if wait['absence'] is not False and p['full']:
                try:
                    rx = re.compile(p['pattern'])
                except re.error:
                    continue
                inside = snap.subtree(pid) | snap.ancestors(pid)
                outside = [q for q, info in snap.procs.items()
                           if q not in inside and rx.search(' '.join(info['argv']))]
                if not outside and rx.search(wait['command']):
                    return 'TARGET_DEAD', (f'el patrón «{p["pattern"]}» solo coincide con el propio bucle: no puede '
                                           f'dejar de encontrarse')
        for path in wait['content']:
            full = resolve_path(path, cwd)
            try:
                st = os.stat(full)
            except OSError:
                continue
            quiet = now - st.st_mtime
            inside = snap.subtree(pid)
            if quiet >= env.stale_s and not (snap.holders(os.path.realpath(full)) - inside):
                return 'STALE_OUTPUT', (f'{path} ({st.st_size} bytes) no crece desde hace {util.span(quiet)} y ningún '
                                        f'proceso ajeno al bucle lo tiene abierto')
    for path in wait['files'] + wait['content']:
        if under(resolve_path(path, cwd), env.dev_paths):
            return 'DEVELOPER', f'espera algo que solo el desarrollador puede dejar en {path}'
    bound = wait['bound_s']
    if bound is None and age is not None and age >= env.unbounded_after_s and not wait.get('compound'):
        return 'UNBOUNDED', f'lleva {util.span(age)} sin ningún límite de tiempo'
    if bound is not None and bound > env.max_bound_s:
        return 'OVERLONG', f'su límite es de {util.span(bound)}, por encima de {util.span(env.max_bound_s)}'
    if queued:
        return 'QUEUED_TARGET', f'el trabajo {queued} sigue en la cola de la máquina'
    resolved = bool(wait['jobs'] or wait['runs'] or wait['pids'] or wait['pgreps'] or wait['files'] or wait['content']
                    or wait['shape'] in ('sleep', 'follow'))
    return ('LIVE', 'acotada y con su objetivo vivo') if resolved else ('UNKNOWN_TARGET', 'acotada, objetivo sin resolver')


def wait_record(session, pid, wait, env):
    cls, proof = classify(wait, pid, env)
    start = env.snap.procs.get(pid, {}).get('start') or env.now
    return {'wid': f'{session}:{pid}:{int(start)}', 'session': session, 'pid': pid, 'age_s': int(max(0, env.now - start)),
            'shape': shape_label(wait), 'bound_s': wait['bound_s'], 'class': cls, 'dead': cls in DEAD_CLASSES,
            'proof': proof, 'command': util.clip(wait['command'], 400), 'head': util.clip(wait['command'], 60),
            'target': (wait['jobs'] or wait['runs'] or wait['pids'] or [p['pattern'] for p in wait['pgreps']]
                       or wait['content'] or wait['files'] or [None])[0], 'driven': False}


# ---------------------------------------------------------------- sessions

def cli_pids(snap):
    """CLI session id -> pid of its live process, from the app's per-process records."""
    from . import census
    out = {}
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        sid, pid = rec.get('sessionId'), rec.get('pid')
        if isinstance(sid, str) and isinstance(pid, int) and snap.alive(pid):
            out[sid] = pid
    return out


def commands_under(snap, cli_pid):
    """[(pid, command text)] of the Bash-tool commands that descend from the CLI process `cli_pid`."""
    out = []
    for pid in sorted(snap.subtree(cli_pid) - {cli_pid}):
        cmd = bash_tool_command(snap.procs[pid]['argv'])
        if cmd is not None:
            out.append((pid, cmd))
    return out


def session_waits(rows, snap, now=None, env=None):
    """The waits of every live row with a CLI process: wait records, each naming its session."""
    env = env or Env(snap, now)
    pids = cli_pids(snap)
    out = []
    for row in rows:
        pid = pids.get(row.get('cli'))
        if not row.get('live') or pid is None:
            continue
        for child, cmd in commands_under(snap, pid):
            wait = parse_wait(cmd)
            if wait is not None:
                out.append(wait_record(row['id'], child, wait, env))
    return out


def stuck_waits(cli_pid, snap=None, env=None):
    """The dead waits under a CLI process when every Bash-tool command alive under it is one (no heavy job, no other
    command, no live wait), else None: the session has nothing of its own running, only waits that cannot end well."""
    snap = snap or snapshot()
    env = env or Env(snap)
    dead = []
    for pid in sorted(snap.subtree(cli_pid) - {cli_pid}):
        argv = snap.procs[pid]['argv']
        cmd = bash_tool_command(argv)
        if cmd is None:
            continue
        wait = parse_wait(cmd)
        if wait is None or wait.get('compound'):
            return None
        rec = wait_record('-', pid, wait, env)
        if not rec['dead']:
            return None
        dead.append(rec)
    return dead or None


# ---------------------------------------------------------------- state files

def waits_dir():
    return os.path.join(util.home(), 'waits')


def path_of(key, name):
    return os.path.join(waits_dir(), f'{key}.{name}.json')


def read_cache(key, local=None, now=None):
    now = time.time() if now is None else now
    cache = util.read_json(path_of(key, 'cache'), None)
    if not isinstance(cache, dict) or now - (util.num(cache.get('time')) or 0) > CACHE_FRESH_S:
        return None
    return cache if local is None or cache.get('owner') == local else None


def sent_records(key):
    data = util.read_json(path_of(key, 'sent'), {})
    return data if isinstance(data, dict) else {}


def attended(key, rec):
    sent = sent_records(key).get(rec['wid'])
    return bool(sent and sent.get('delivery') in ATTENDING and (util.num(sent.get('step')) or 0) >= rec.get('step', 1))


def current_step(key, wid, now=None):
    """The step a dead wait stands at: 1 when never announced, +1 (up to MAX_STEP) once the last announcement is
    `deadwait_reannounce_min` old, from the announcements `announce_once` persisted."""
    now = time.time() if now is None else now
    data = util.read_json(os.path.join(util.home(), 'announced', f'{key}.deadwait.json'), {})
    data = data if isinstance(data, dict) else {}
    latest = max([n for n in range(1, MAX_STEP + 1) if f'{wid}#{n}' in data] or [0])
    if latest == 0:
        return 1
    if latest < MAX_STEP and now - (util.num(data[f'{wid}#{latest}']) or 0) >= settings.DEADWAIT_REANNOUNCE_MIN * 60:
        return latest + 1
    return latest


def deadwait_line(rec):
    return (f'DEADWAIT {rec["session"]} {rec["class"]} pid={rec["pid"]} {util.span(rec["age_s"])} step={rec["step"]} '
            f'«{rec["head"]}» — {rec["proof"]}')


def driven_by_developer(row, now):
    """True when the developer wrote in the session within `presence_min` (unknown counts as absent)."""
    from . import human_turns
    if not row.get('transcript'):
        return False
    try:
        return human_turns.human_seen_since(row['transcript'], now - settings.PRESENCE_MIN * 60) is not None
    except (TimeoutError, OSError):
        return False


def compute(rows, now=None, snap=None):
    """Wait records of the sessions of `rows`, with `driven`, `step` and `attended` set on the dead ones' behalf by the
    caller that knows the lock (see `poll`)."""
    now = time.time() if now is None else now
    snap = snap or snapshot()
    records = session_waits(rows, snap, now)
    by_id = {r['id']: r for r in rows}
    for rec in records:
        rec['driven'] = rec['dead'] and driven_by_developer(by_id[rec['session']], now)
    return records


def poll(project, owner_id, rows, now=None, snap=None):
    """One poll of the watcher: classify the waits of every session, write the cache the Stop hooks read and return the
    DEADWAIT lines due (once per (session, pid, step); a step grows while the wait outlives its announcement)."""
    from . import cloud, lock as lock_mod
    now = time.time() if now is None else now
    key = project['key']
    records = compute(rows, now, snap)
    items = []
    for rec in records:
        rec['step'] = current_step(key, rec['wid'], now) if rec['dead'] else 0
        rec['attended'] = bool(rec['dead'] and attended(key, rec))
        if rec['dead'] and not rec['driven']:
            items.append((f'{rec["wid"]}#{rec["step"]}', deadwait_line(rec)))
    lines = cloud.announce_once(key, 'deadwait', items, settings.DEADWAIT_REANNOUNCE_MIN * 60, now)
    with lock_mod.Store():
        util.write_json_atomic(path_of(key, 'cache'), {'time': now, 'owner': owner_id, 'waits': records})
    return lines


# ---------------------------------------------------------------- texts

CANONICAL_HOWTO = ('`heavy-job wait <id> --timeout <segundos>` para un trabajo de heavy-job, `cloud-tests wait <run> '
                   '--timeout <segundos>` para una ejecución en la nube, o `timeout <segundos> …` delante de cualquier '
                   'otro bucle')
REMEDY_DEVELOPER = ('Si lo que esperas lo tiene que hacer el desarrollador, no esperes: registra la pregunta con '
                    '`~/.claude/scripts/ask-queue add --project "$PWD" --question … --default "No hacerlo" --why … '
                    '--blocks "<lo que de verdad bloquea>"` y sigue con lo que no dependa de ello.')


def text_for(session, waits):
    """The message the supervisor sends to `session` about its dead waits (design D5), or '' when there are none."""
    dead = [w for w in waits if w['session'] == session and w['dead']]
    if not dead:
        return ''
    lines = ['[espera muerta] Tienes en marcha esperas que ya no pueden acabar bien:']
    for w in dead:
        lines.append(f'- pid {w["pid"]}, {w["class"]}, desde hace {util.span(w["age_s"])}: «{w["head"]}». {w["proof"]}.')
    lines.append('Páralas tú, cada una por su pid (`kill <pid>`; si la lanzaste como tarea en segundo plano, con '
                 'TaskStop): ningún otro puede pararlas. Lee el resultado que esperabas, actúa según él y, desde ahora, '
                 f'espera con un comando acotado: {CANONICAL_HOWTO}. ' + REMEDY_DEVELOPER)
    return '\n'.join(lines)


# ---------------------------------------------------------------- Stop gates

def bump(path, key, limit, now=None, keep_s=48 * 3600):
    """Count one block of `key` in `path`; False when it already reached `limit` (the block is not given)."""
    from . import lock as lock_mod
    now = time.time() if now is None else now
    with lock_mod.Store():
        data = util.read_json(path, {})
        data = {k: v for k, v in (data if isinstance(data, dict) else {}).items()
                if isinstance(v, dict) and now - (util.num(v.get('at')) or 0) < keep_s}
        entry = data.get(key) or {'n': 0}
        if entry['n'] >= limit:
            return False
        data[key] = {'n': entry['n'] + 1, 'at': now}
        util.write_json_atomic(path, data)
    return True


def stop_block(owner, local):
    """Stop-hook reason for a dead wait of a session of the project that nobody attended (or the owner's own), or ''."""
    key = owner.get('key')
    cache = read_cache(key, local)
    if cache is None:
        return ''
    for rec in cache.get('waits') or []:
        if not isinstance(rec, dict) or not rec.get('dead') or rec.get('driven'):
            continue
        own = rec.get('session') == local
        if not own and attended(key, rec):
            continue
        if not bump(path_of(key, 'blocks'), f'{rec["wid"]}#{rec.get("step", 1)}', settings.WAITS_STOP_BLOCKS_MAX):
            continue
        if own:
            return (f'Antes de terminar el turno: tienes una espera propia muerta ({rec["class"]}, pid {rec["pid"]}, '
                    f'«{rec["head"]}»): {rec["proof"]}. Páralo tú con `kill {rec["pid"]}` (o TaskStop), lee el '
                    f'resultado y espera desde ahora con un comando acotado: {CANONICAL_HOWTO}.')
        return (f'Antes de terminar el turno: la sesión {rec["session"]} de {owner.get("project")} tiene una espera '
                f'muerta ({rec["class"]}, pid {rec["pid"]}, «{rec["head"]}», paso {rec.get("step", 1)}): {rec["proof"]}. '
                f'Solo ella puede pararla. Imprime el mensaje con `~/.claude/scripts/supervisor-lock waits --text '
                f'{rec["session"]}`, envíaselo con SendMessage y regístralo: `~/.claude/scripts/supervisor-lock waits '
                f'--sent {rec["session"]} --pid {rec["pid"]} --delivery delivered|queued|error`.')
    return ''


def own_stop_block(payload, now=None):
    """Stop-hook reason for a dead wait under the session's own CLI process, once per (pid, class), or ''. It reads
    only that process's subtree, so it needs nothing the supervisor's watcher wrote."""
    try:
        session = str(payload.get('session_id') or '')
        snap = snapshot()
        pid = cli_pids(snap).get(session)
        if pid is None:
            return ''
        env = Env(snap, now, cwd=payload.get('cwd'))
        records = []
        for child, cmd in commands_under(snap, pid):
            wait = parse_wait(cmd)
            if wait is not None:
                records.append(wait_record(session, child, wait, env))
        dead = [r for r in records if r['dead']]
        for rec in dead:
            if bump(path_of('own', 'blocks'), f'{session}:{rec["pid"]}:{rec["class"]}', 1, now):
                return text_for(session, [rec])
    except Exception:
        util.hook_log('hook-errors.log', 'own-stop-block\n' + __import__('traceback').format_exc().rstrip())
    return ''


def stop_own(payload, lock):
    """`own_stop_block` for a session of a live, unpaused supervision, else ''. Paused projects and fallback episodes
    keep every session still: nothing is asked of them."""
    from . import providers
    if providers.pause_of((lock or {}).get('checkout')) or providers.fallback_of():
        return ''
    return own_stop_block(payload)


def stop_supervised(payload):
    """The Stop block json when a supervised or questions session ends its turn with a dead wait of its own, else ''.
    Never raises."""
    session = str(payload.get('session_id') or '')
    try:
        from . import session_roles
        role, lock = session_roles.session_role(session, payload.get('cwd'))
        if role not in ('supervised', 'mailbox'):
            return ''
        reason = stop_own(payload, lock)
        return json.dumps({'decision': 'block', 'reason': reason}) if reason else ''
    except Exception:
        util.hook_log('hook-errors.log', f'waits-stop-supervised {session[:8]}\n' + __import__('traceback').format_exc().rstrip())
        return ''


# ---------------------------------------------------------------- the launch gate

def suggested(wait, command, seconds):
    seconds = int(seconds)
    if wait['canonical'] and 'wait' in wait['canonical']:
        base = re.sub(r'\s--timeout(?:-min)?(?:=|\s+)\d+', '', command)
        return f'{base.rstrip()} --timeout{"-min" if "build" in wait["canonical"] else ""} ' \
               f'{seconds // 60 if "build" in wait["canonical"] else seconds}'
    return f"timeout {seconds} bash -c {shlex.quote(command)}"


def gate_decide(command, background, terminal=False, cwd=None, max_bound_s=None, dev_paths=None):
    """What `wait-gate` denies a command for, as (rule, reason), or None. `background` is Bash's run_in_background;
    `terminal` the app terminal tool: both can run without end, which a foreground Bash call or a Monitor cannot (their
    tools bound them). Rules: `developer`, `self-match`, `hand-poll`, `unbounded`, `too-long`."""
    if not (background or terminal):
        return None
    wait = parse_wait(command)
    if wait is None:
        return None
    max_s = settings.max_bound_min(cwd) * 60 if max_bound_s is None else max_bound_s
    folders = developer_paths() if dev_paths is None else dev_paths
    for path in wait['files'] + wait['content']:
        if under(resolve_path(path, cwd), folders):
            return ('developer', f'Esto espera algo que solo el desarrollador puede dejar en {path}: una espera no se lo '
                    f'pide. ' + REMEDY_DEVELOPER)
    for p in wait['pgreps']:
        try:
            self_match = p['full'] and re.search(p['pattern'], command)
        except re.error:
            self_match = False
        if self_match:
            return ('self-match', f'El patrón «{p["pattern"]}» de pgrep -f aparece en este mismo comando, así que pgrep '
                    f'encontraría siempre el propio shell y la espera no acabaría nunca. Espera por el pid (`until ! '
                    f'kill -0 <pid> 2>/dev/null; do sleep 5; done`, dentro de `timeout <segundos>`) o por el trabajo '
                    f'(`heavy-job wait <id> --timeout <segundos>`).')
    if not wait['canonical']:
        for job in wait['jobs']:
            return ('hand-poll', f'Esto sondea a mano el trabajo {job}: para eso existe el comando canónico, que '
                    f'devuelve su código de salida: `heavy-job wait {job} --timeout {min(int(max_s), 3600)}`.')
        for run in wait['runs']:
            return ('hand-poll', f'Esto sondea a mano la ejecución en la nube {run}: para eso existe el comando '
                    f'canónico: `cloud-tests wait {run} --timeout {min(int(max_s), 3600)}`.')
    bound = wait['bound_s']
    if bound is None and wait.get('compound'):
        return None   # it does other work besides waiting: a bound is not the wait's to set (as in the detector)
    if bound is None or bound > max_s:
        fix = suggested(wait, command, min(int(max_s), 3600))
        why = 'no tiene ningún límite de tiempo' if bound is None else \
            f'su límite ({util.span(bound)}) pasa de {util.span(max_s)}'
        return ('unbounded' if bound is None else 'too-long',
                f'Una espera en segundo plano {why}: si su objetivo muere o el patrón nunca coincide, la sesión se '
                f'queda parada para siempre. Acótala con `timeout`/`--timeout`: `{fix}`. Al acabar el límite, '
                f'mira el resultado y, si hace falta, vuelve a esperar.')
    return None


# ---------------------------------------------------------------- command line

def cmd_waits(args):
    from . import census, lock as lock_mod, projects
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None))
    key = project['key']
    now = time.time()
    if args.sent:
        return record_sent(key, args)
    rows = census.collect_sessions(project, False, {}, activity=True)
    records = compute(rows, now)
    for rec in records:
        if rec['dead']:
            rec['step'] = current_step(key, rec['wid'], now)
            rec['attended'] = attended(key, rec)
    if args.text:
        text = text_for(args.text, records)
        if not text:
            print(f'waits: {args.text} no tiene esperas muertas', file=__import__('sys').stderr)
            return 1
        print(text)
        return 0
    if args.session:
        records = [r for r in records if r['session'] == args.session]
    if args.json:
        print(json.dumps({'key': key, 'waits': records}, indent=2))
        return 0
    for r in records:
        flags = (' driven' if r['driven'] else '') + (f' attended(step {r["step"]})' if r.get('attended') else '')
        bound = util.span(r['bound_s']) if r['bound_s'] is not None else 'sin límite'
        print(f'{"DEAD" if r["dead"] else "WAIT"} {r["session"]} {r["class"]} pid={r["pid"]} {util.span(r["age_s"])} '
              f'{r["shape"]} bound={bound}{flags} «{r["head"]}» — {r["proof"]}')
    print(f'waits: {len(records)} in {key}, {sum(1 for r in records if r["dead"])} dead')
    return 0


def record_sent(key, args):
    import sys
    from . import lock as lock_mod
    if args.delivery not in SENT_DELIVERIES or args.pid is None:
        util.die('waits --sent needs --pid and --delivery delivered|queued|error', 2)
    cache = read_cache(key)
    rec = next((r for r in (cache or {}).get('waits') or []
                if r['session'] == args.sent and r['pid'] == args.pid and r.get('dead')), None)
    if rec is None:
        print(f'waits: no hay una espera muerta con pid {args.pid} en {args.sent} (cache del vigilante)', file=sys.stderr)
        return 1
    with lock_mod.Store():
        data = sent_records(key)
        data[rec['wid']] = {'session': args.sent, 'pid': args.pid, 'step': rec.get('step', 1),
                            'delivery': args.delivery, 'at': time.time()}
        util.write_json_atomic(path_of(key, 'sent'), data)
    print(f'SENT {args.sent} pid={args.pid} step={rec.get("step", 1)} {args.delivery}')
    return 0
