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

from . import settings, util, waitparse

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

DETACHED_RX = re.compile(r'(?<![\w-])(' + DETACHED_ID + r')(?![\w-])')
RUN_RX = re.compile(r'(?<![\w-])(' + RUN_ID + r')(?![\w-])')
COUNTED = re.compile(r'\$\(\s*seq\s+(?:\d+\s+)?(\d+)\s*\)|\{\s*\d+\s*\.\.\s*(\d+)\s*\}|'
                     r'\(\(\s*\w+\s*=\s*\d+\s*;\s*\w+\s*<=?\s*(\d+)')
UNITS = {'': 1, 's': 1, 'm': 60, 'h': 3600, 'd': 86400}
SHELLS = ('bash', 'sh', 'zsh', 'dash')
# stages that only set things up, report or read: never «other work», never a wait
SCAFFOLD = ('cd', 'pushd', 'popd', 'export', 'set', 'unset', 'shopt', 'source', '.', 'echo', 'printf', 'date', 'true',
            'false', ':', 'break', 'continue', 'exit', 'return', 'local', 'declare', 'let', 'read', 'trap', 'mkdir',
            'touch', 'basename', 'dirname', 'realpath', 'readlink', 'pwd', 'type', 'which', 'hash', 'umask', 'eval')
# passive readers and filters (after a pipe, or a report like `; tail -5 log`): never «other work»
PASSIVE = ('tail', 'head', 'grep', 'egrep', 'fgrep', 'rg', 'tee', 'cat', 'sed', 'awk', 'cut', 'tr', 'sort', 'uniq',
           'wc', 'jq', 'less', 'more', 'column', 'fold', 'nl', 'xargs', 'ls', 'stat', 'find', 'file', 'du', 'df', 'diff')
# what a poll loop tests its target with: looking, not working
PROBES = ('test', '[', '[[', 'kill', 'ps', 'pgrep', 'pidof', 'pkill', 'curl', 'wget', 'nc', 'ss', 'netstat', 'lsof',
          'fuser', 'systemctl', 'docker', 'git')
HEAVY_PROBES = ('status', 'scan', 'jobs', 'logs', 'classify', 'memory')
CLOUD_PROBES = ('status', 'result', 'brief', 'poll', 'run-state', 'check', 'local-guard')


def duration(number, unit=''):
    return float(number) * UNITS.get(unit or '', 1)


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


class Scan:
    """What the stages of one script hold: the wait parts, and whether any stage works or sleeps."""

    def __init__(self):
        self.parts, self.work, self.sleeps, self.exempt = [], False, False, False


def new_part(shape, text, a, b, ctx, bound, src, canonical=None):
    region = text[a:b]
    return {'shape': shape, 'canonical': canonical, 'bound_s': bound, 'bound_src': src, 'works': False,
            'jobs': DETACHED_RX.findall(region), 'runs': RUN_RX.findall(region), 'pids': [], 'pgreps': [],
            'files': [], 'content': [], 'absence': None, 'span': (a, b) if ctx['direct'] else None,
            'top': ctx['top'], 'sole': ctx['sole'], 'text': region, 'insert_at': None, 'option': None, 'unit': 1,
            'local_refs': local_refs(region, ctx['variables'])}


def local_refs(region, variables):
    """True when `region` reads a shell value a child `bash -c` would not have: `$!`, `$$`, `$?`, a positional
    parameter, or a variable assigned in the same command."""
    if re.search(r'\$[!$?#@*0-9]|\$\{[!$?#@*0-9]', region):
        return True
    return any(re.search(r'\$\{?' + re.escape(name) + r'(?![\w])', region) for name in variables)


def bound_of(ctx, bounds):
    """(seconds, source) of the tightest of the bounds around a stage and its own `timeout` words."""
    bound, src = ctx['bound'], ctx['bound_src']
    for seconds, tok in bounds:
        if bound is None or seconds < bound:
            bound, src = seconds, ({'kind': 'timeout', 'span': (tok['s'], tok['e'])} if ctx['direct'] else None)
    return bound, src


def analyze(text, a, b, ctx, scan):
    """Judge every stage of `text[a:b]` into `scan`."""
    segments = waitparse.split(text, a, b)
    sole = ctx['sole'] and len(segments) == 1 and len(segments[0]['stages']) == 1
    for seg in segments:
        for (sa, sb) in seg['stages']:
            sub = dict(ctx, sole=sole)
            if ctx['depth'] == 0:
                sub['top'] = (sa, sb)
            analyze_stage(text, sa, sb, sub, scan)


def analyze_stage(text, a, b, ctx, scan):
    blk = waitparse.block(text, a, b)
    if blk:
        return analyze_block(text, a, b, blk, ctx, ctx['bound'], ctx['bound_src'], scan)
    ws, _redirs = waitparse.words(text, a, b)
    while ws and ws[0]['t'] == 'kw' and ws[0]['w'] in ('then', 'else', 'elif', 'do', '!', 'time'):
        ws = ws[1:]
    if not ws:
        return
    k, bounds, _assigns = waitparse.strip_prefixes(ws)
    bound, src = bound_of(ctx, bounds)
    if k >= len(ws):
        return
    if ws[k]['t'] == 'kw':
        # `timeout 600 until …; done` is not valid shell, but read it as the bounded loop it means
        blk = waitparse.block(text, ws[k]['s'], b)
        if blk:
            return analyze_block(text, ws[k]['s'], b, blk, ctx, bound, src, scan)
        return
    name, args = waitparse.command_name(ws[k]['v']), ws[k + 1:]
    values = [w['v'] for w in args]
    if name == 'supervisor-lock':
        scan.exempt = True                  # the supervisor's own watcher has its own gate (`wait_armed`)
        return
    if name == 'heavy-job':
        sub = next((v for v in values if not v.startswith('-')), '')
        if sub in ('run', 'hold'):
            scan.work = True                # a job, not a wait: the queue rules cover it
        elif sub == 'wait':
            canonical_part(text, a, b, ctx, scan, 'heavy-job wait', args, bound, src)
        elif sub == 'memory' and any(v == '--wait' for v in values):
            canonical_part(text, a, b, ctx, scan, 'heavy-job memory --wait', args, bound, src)
        elif sub not in HEAVY_PROBES:
            scan.work = True
        return
    if name == 'cloud-tests':
        rest = [v for v in values]
        while rest and rest[0].startswith('-'):
            rest = rest[2:] if rest[0] == '--repo' else rest[1:]
        sub = rest[0] if rest else ''
        if sub in ('wait', 'build-wait'):
            canonical_part(text, a, b, ctx, scan, f'cloud-tests {sub}', args, bound, src)
        elif sub not in CLOUD_PROBES:
            scan.work = True
        return
    if name in SHELLS:
        script = next((i for i, v in enumerate(values) if re.fullmatch(r'-[a-zA-Z]*c[a-zA-Z]*', v)), None)
        if script is None or script + 1 >= len(values):
            scan.work = True
            return
        inner = values[script + 1]
        sub = dict(ctx, bound=bound, bound_src=src, direct=False, depth=ctx['depth'] + 1, variables=assignments(inner))
        analyze(inner, 0, len(inner), sub, scan)
        return
    if name == 'tail' and any(re.fullmatch(r'-[A-Za-z]*[fF][A-Za-z]*', v) or v.startswith('--follow') for v in values):
        if ctx['in_loop']:
            return
        part = new_part('follow', text, a, b, ctx, bound, src)
        target = file_of_reader(text[ws[k]['s']:b], 'tail')
        if target:
            part['content'].append(substitute(target, ctx['variables'], ''))
        scan.parts.append(part)
        return
    if name == 'inotifywait':
        if ctx['in_loop']:
            return
        monitor = any(v in ('-m', '--monitor') or re.fullmatch(r'-[a-zA-Z]*m[a-zA-Z]*', v) for v in values)
        own = None if monitor else option_seconds(text[a:b], '-t') or option_seconds(text[a:b], '--timeout')
        if own and (bound is None or own < bound):
            bound, src = own, None
        scan.parts.append(new_part('follow', text, a, b, ctx, bound, src))
        return
    if name == 'sleep':
        if ctx['in_loop']:
            scan.sleeps = True
            return
        total = 0.0
        for v in values:
            m = re.fullmatch(r'(\d+(?:\.\d+)?)([smhd]?)', v)
            if m:
                total += duration(m.group(1), m.group(2))
            elif v in ('infinity', 'inf'):
                total = None
                break
        own = total if total else None
        if own is not None and (bound is None or own < bound):
            bound, src = own, ({'kind': 'sleep'} if ctx['direct'] else None)
        scan.parts.append(new_part('sleep', text, a, b, ctx, bound, src))
        return
    if name == 'wait':
        part = new_part('wait', text, a, b, ctx, bound, src)
        part['pids'] = [v for v in values if v.isdigit()]
        part['works'] = True                # it waits for the command's own background jobs (D2 decision)
        scan.parts.append(part)
        return
    if name in SCAFFOLD or name in PASSIVE or name in PROBES:
        return
    scan.work = True


def canonical_part(text, a, b, ctx, scan, canonical, args, bound, src):
    seg = text[a:b]
    part = new_part('canonical', text, a, b, ctx, bound, src, canonical)
    option, unit, default = {'heavy-job wait': ('--timeout', 1, None),
                             'heavy-job memory --wait': ('--max-wait', 1, None),
                             'cloud-tests wait': ('--timeout', 1, DEFAULT_CLOUD_WAIT_S),
                             'cloud-tests build-wait': ('--timeout-min', 60, DEFAULT_BUILD_WAIT_S)}[canonical]
    own = option_seconds(seg, option, unit)
    own_src = None
    if own:
        m = re.search(r'(?<![\w-])' + re.escape(option) + r'(?:=|\s+)(\d+(?:\.\d+)?)', seg)
        own_src = {'kind': 'option', 'span': (a + m.start(1), a + m.end(1))} if ctx['direct'] else None
    else:
        own = default
        own_src = {'kind': 'default'} if ctx['direct'] else None
    if own and (part['bound_s'] is None or own < part['bound_s']):
        part['bound_s'], part['bound_src'] = own, own_src
    sub = canonical.split()[1]
    word = next((w for w in args if w['v'] == sub), None)
    part.update(option=option, unit=unit, insert_at=word['e'] if word and ctx['direct'] else None)
    scan.parts.append(part)


def analyze_block(text, a, b, blk, ctx, bound, src, scan):
    inner_ctx = dict(ctx, bound=bound, bound_src=src, depth=ctx['depth'] + 1)
    if blk['kind'] in ('until', 'while', 'for', 'select'):
        loop_ctx = dict(inner_ctx, in_loop=True)
        inner = Scan()
        analyze(text, *blk['head'], loop_ctx, inner) if blk['kind'] != 'for' else None
        analyze(text, *blk['body'], loop_ctx, inner)
        scan.work = scan.work or inner.work
        scan.exempt = scan.exempt or inner.exempt
        count_bound = None
        if blk['kind'] == 'for':
            header = text[blk['head'][0]:blk['head'][1]]
            c = COUNTED.search(header)
            m = re.fullmatch(r'\s*\w+\s+in\s+([^$`*?\[\]{}()]*?)\s*;?\s*', header)
            count = int(next(g for g in c.groups() if g)) if c else (len(m.group(1).split()) if m else None)
            sleep = re.search(r'\bsleep\s+(\d+(?:\.\d+)?)([smhd]?)(?![\w.])', text[blk['body'][0]:blk['body'][1]])
            if count is not None and sleep:
                count_bound = count * duration(sleep.group(1), sleep.group(2))
        if inner.sleeps:
            part = new_part('poll loop', text, a, b, ctx, bound, src)
            if count_bound is not None and (part['bound_s'] is None or count_bound < part['bound_s']):
                part['bound_s'], part['bound_src'] = count_bound, None
            part['works'] = inner.work
            cond = text[blk['head'][0]:blk['head'][1]] if blk['kind'] != 'for' else ''
            body = text[blk['body'][0]:blk['body'][1]]
            scan_loop(part, blk['kind'] if blk['kind'] != 'select' else 'for', cond, body, ctx['variables'])
            part['canonical_inside'] = any(p['canonical'] for p in inner.parts)
            scan.parts.append(part)
        scan.parts.extend(inner.parts)
        return
    if blk['kind'] == 'case':
        return
    analyze(text, *blk['inner'], inner_ctx, scan)


def parse_wait(cmd):
    """The wait a command is, or None. Every stage of the command is judged by itself (B1 of the review): a wait that
    sits after a path, a pipe to a filter, or before a report is still a wait. Returns {command, parts, canonical,
    shape, bound_s, unbounded, works, compound, jobs, runs, pids, pgreps, files, content, absence, variables};
    `bound_s` is None when a wait of it has no bound, `unbounded` when one that does no other work has none."""
    text = (cmd or '').strip()
    if not text:
        return None
    variables = assignments(text)
    ctx = {'bound': None, 'bound_src': None, 'direct': True, 'in_loop': False, 'top': (0, len(text)), 'sole': True,
           'depth': 0, 'variables': variables}
    scan = Scan()
    try:
        analyze(text, 0, len(text), ctx, scan)
    except RecursionError:
        return None
    parts = scan.parts
    if not parts or scan.exempt:
        return None                         # the supervisor's own watcher is never a wait (`wait_armed` gates it)
    open_parts = [p for p in parts if p['bound_s'] is None]
    lead = next((p for p in open_parts if not p['works']), None) or (open_parts or parts)[0]
    wait = {'command': text, 'parts': parts, 'canonical': lead['canonical'], 'shape': lead['shape'],
            'bound_s': None if open_parts else max(p['bound_s'] for p in parts),
            'unbounded': any(not p['works'] for p in open_parts), 'works': bool(open_parts) and all(
                p['works'] for p in open_parts), 'compound': scan.work, 'variables': variables,
            'jobs': DETACHED_RX.findall(text), 'runs': RUN_RX.findall(text), 'absence': lead['absence']}
    for key in ('pids', 'pgreps', 'files', 'content'):
        wait[key] = [v for p in parts for v in p[key]]
    return wait


def scan_loop(wait, keyword, cond, body, variables):
    """Fills the targets of a poll loop from what its condition tests (and the body's reads of files)."""
    for m in re.finditer(r'(!\s*)?\bkill\s+-0\s+(\S+)|(!\s*)?\bps\s+-p\s+(\S+)|(!\s*)?/proc/(\d+)', cond):
        neg = bool(m.group(1) or m.group(3) or m.group(5))
        wait['pids'].append(substitute(m.group(2) or m.group(4) or m.group(6), variables, '').strip('"\''))
        wait['absence'] = (keyword == 'while') != neg if wait['absence'] is None else wait['absence']
    for m in re.finditer(r'(!\s*)?\b(pgrep|pidof|pkill)\b([^\n;&|)]*)', cond):
        toks = [t for t in shell_tokens(m.group(3)) if not re.match(r'^(?:\d*|&)[<>]', t)]
        full = any((t.startswith('-') and not t.startswith('--') and 'f' in t) or t == '--full' for t in toks)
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


def hand_polls(wait):
    """The parts that poll by hand what has a canonical command (a detached job id or a cloud run id in a loop or a
    follow), each with the canonical command for it."""
    return [p for p in wait['parts'] if not p['canonical'] and not p.get('canonical_inside') and (p['jobs'] or p['runs'])]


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
        self.max_canonical_s = cfg.get('max_canonical_s', self.max_bound_s)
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
    if wait['unbounded'] and age is not None and age >= env.unbounded_after_s:
        return 'UNBOUNDED', f'lleva {util.span(age)} sin ningún límite de tiempo'
    for part in wait['parts']:
        cap = part_cap_s(part, env)
        if part['bound_s'] is not None and part['bound_s'] > cap:
            return 'OVERLONG', f'su límite es de {util.span(part["bound_s"])}, por encima de {util.span(cap)}'
    if queued:
        return 'QUEUED_TARGET', f'el trabajo {queued} sigue en la cola de la máquina'
    resolved = bool(wait['jobs'] or wait['runs'] or wait['pids'] or wait['pgreps'] or wait['files'] or wait['content']
                    or wait['shape'] in ('sleep', 'follow'))
    if wait['bound_s'] is None:
        # only a loop or `wait` that does its own work has no bound and is still not dead: never call it «acotada»
        return ('LIVE' if resolved else 'UNKNOWN_TARGET',
                'sin límite de tiempo, pero hace su propio trabajo' + ('' if resolved else '; objetivo sin resolver'))
    return ('LIVE', 'acotada y con su objetivo vivo') if resolved else ('UNKNOWN_TARGET', 'acotada, objetivo sin resolver')


def part_cap_s(part, env):
    """The longest bound a part of a wait may have: canonical waits have their own, longer cap (review point 4)."""
    return env.max_canonical_s if part.get('canonical') else env.max_bound_s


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
    max_canonical_s = max_s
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
    open_parts = [part for part in wait['parts'] if part['bound_s'] is None]
    long_parts = [part for part in wait['parts'] if part['bound_s'] is not None and part['bound_s'] > (
        max_canonical_s if part['canonical'] else max_s)]
    if open_parts or long_parts:
        # every stage that waits is judged by itself, whatever surrounds it (B1): a loop that also works is denied
        # too, but the proposal bounds it and lets it work, and the detector never calls it a dead wait
        bound = None if open_parts else max(part['bound_s'] for part in long_parts)
        fix = suggested(wait, command, min(int(max_s), 3600))
        why = 'no tiene ningún límite de tiempo' if bound is None else \
            f'su límite ({util.span(bound)}) pasa de {util.span(max_s)}'
        return ('unbounded' if bound is None else 'too-long',
                f'Una espera en segundo plano {why}: si su objetivo muere o el patrón nunca coincide, la sesión se '
                f'queda parada para siempre. Acótala con `timeout`/`--timeout`: `{fix}`. Al acabar el límite, '
                f'mira el resultado y, si hace falta, vuelve a esperar.')
    return None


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
