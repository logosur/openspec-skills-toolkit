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
import math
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
DEFAULT_BUILD_WAIT_S = 5400   # `cloud-tests build-wait` without --timeout-min: the target's 60 min plus its two overheads
MAX_STEP = 3
END_OF_TURN_BUDGET_S = 2.0    # the end-of-turn check runs under `timeout 4`: classifying may take at most half of it
WATCHER_BUDGET_S = 20.0       # one watcher round: what it has not reached is judged on the next one
DETACHED_ID = r'\d{8}-\d{6}-[0-9a-f]{6}'
RUN_ID = r'\d{8}-\d{6}-[0-9a-f]{4}'
SENT_DELIVERIES = ('delivered', 'queued', 'error')
ATTENDING = ('delivered', 'queued')


def proc_root():
    return os.environ.get('SUPERVISOR_PROC_ROOT') or '/proc'


# ---------------------------------------------------------------- /proc

class Snapshot:
    """One pass over the processes of the current uid: pid -> {ppid, pgid, argv, start (epoch s)}."""

    def __init__(self, root=None):
        self.root = root or proc_root()
        self.procs = {}
        self.children = {}
        self._open = None
        boot = self.boot = self._boot_time()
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
                ppid, pgid, start = int(fields[1]), int(fields[2]), int(fields[19]) / tick + boot
            except (OSError, ValueError, IndexError):
                continue
            pid = int(name)
            self.procs[pid] = {'ppid': ppid, 'pgid': pgid, 'argv': argv, 'start': start}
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
SHELLS = waitparse.SHELLS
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
            'files': [], 'content': [], 'absence': None, 'span': (a, b) if ctx['direct'] else None, 'option_span': None,
            'top': ctx['top'], 'sole': ctx['sole'], 'text': region, 'insert_at': None, 'option': None, 'unit': 1,
            'local_refs': local_refs(region, ctx['variables']), 'heredoc': bool(ctx.get('heredoc'))}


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


def analyze_bodies(text, start, ctx, bound, src, scan):
    """Judge the here-document bodies that the shell stage starting at `start` reads as its program: the body is its
    code, inside the same bound as the stage, and no proposal ever edits it (`heredoc` on its parts)."""
    for body in waitparse.shell_bodies(text):
        if body['consumer'] == start:
            inner = text[body['s']:body['e']]
            sub = dict(ctx, bound=bound, bound_src=src, direct=False, depth=ctx['depth'] + 1, sole=False, heredoc=True,
                       variables=assignments(inner))
            analyze(text, body['s'], body['e'], sub, scan)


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
        elif sub == 'memory' and any(resolve_option(v, CANONICAL['heavy-job memory --wait']['options']) == '--wait'
                                     for v in values if v.startswith('--')):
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
            analyze_bodies(text, ws[0]['s'], ctx, bound, src, scan)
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
    if name in ('source', '.'):
        analyze_bodies(text, ws[0]['s'], ctx, bound, src, scan)         # `source /dev/stdin <<EOF`: the body is the code
        return
    if name in SCAFFOLD or name in PASSIVE or name in PROBES:
        return
    scan.work = True


# What each canonical wait command accepts, read from its own argparse definition (heavy-job and cloud-tests): the
# option that bounds it, its unit in seconds, the value it takes without it, and every option of its parser (argparse
# accepts any unique prefix of a long option, so `--timeout` also reads as `--time` and, for `build-wait`, as
# `--timeout-min`). `zero_is_none`: a 0 means «without limit» (heavy-job), not «stop at once» (cloud-tests).
CANONICAL = {
    'heavy-job wait': {'option': '--timeout', 'unit': 1, 'default': None, 'zero_is_none': True,
                       'options': ('--help', '--lines', '--timeout'), 'valued': ('--lines', '--timeout')},
    'heavy-job memory --wait': {'option': '--max-wait', 'unit': 1, 'default': None, 'zero_is_none': True,
                                'options': ('--help', '--need', '--wait', '--max-wait', '--interval', '--json',
                                            '--brief'), 'valued': ('--need', '--max-wait', '--interval')},
    'cloud-tests wait': {'option': '--timeout', 'unit': 1, 'default': DEFAULT_CLOUD_WAIT_S, 'zero_is_none': False,
                         'options': ('--help', '--timeout', '--interval'), 'valued': ('--timeout', '--interval')},
    'cloud-tests build-wait': {'option': '--timeout-min', 'unit': 60, 'default': DEFAULT_BUILD_WAIT_S,
                               'zero_is_none': False, 'options': ('--help', '--timeout-min'),
                               'valued': ('--timeout-min',)},
}


def resolve_option(token, options):
    """The long option of `options` that `token` (`--timeout`, `--time=5`) names for argparse, or None."""
    name = token.split('=', 1)[0]
    if name in options:
        return name
    hits = [o for o in options if len(name) > 2 and o.startswith(name)]
    return hits[0] if len(hits) == 1 else None


def read_option(args, spec):
    """(value in the option's unit, span of the value in the text, or None) of the last use of the bounding option of
    a canonical command among its words `args`; (None, None) when it is not given or not a number."""
    found = (None, None)
    i = 0
    while i < len(args):
        word = args[i]
        token = word['v']
        if token.startswith('--') and len(token) > 2:
            option = resolve_option(token, spec['options'])
            if option is not None and option in spec['valued']:
                raw, value, span = word['w'], None, None
                if '=' in token:
                    value = token.split('=', 1)[1]
                    span = (word['s'] + raw.index('=') + 1, word['e'])
                elif i + 1 < len(args):
                    value, span = args[i + 1]['v'], (args[i + 1]['s'], args[i + 1]['e'])
                    i += 1
                if option == spec['option']:
                    m = re.fullmatch(r'\d+(?:\.\d+)?', value or '')
                    found = (float(value), span) if m else (None, None)
        i += 1
    return found


def canonical_part(text, a, b, ctx, scan, canonical, args, bound, src):
    spec = CANONICAL[canonical]
    part = new_part('canonical', text, a, b, ctx, bound, src, canonical)
    value, span = read_option(args, spec)
    own, own_src = None, None
    if value is None:
        if spec['default'] is not None:
            own, own_src = spec['default'], {'kind': 'default'} if ctx['direct'] else None
    elif value > 0 or not spec['zero_is_none']:
        own = value * spec['unit']
        own_src = {'kind': 'option', 'span': span} if ctx['direct'] and span else None
    if own is not None and (part['bound_s'] is None or own < part['bound_s']):
        part['bound_s'], part['bound_src'] = own, own_src
    sub = canonical.split()[1]
    word = next((w for w in args if w['v'] == sub), None)
    part.update(option=spec['option'], unit=spec['unit'], option_span=span if ctx['direct'] else None,
                insert_at=word['e'] if word and ctx['direct'] else None)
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


def cloud_state_dir():
    return os.path.expanduser(os.environ.get('CLOUD_TESTS_STATE') or '~/.claude/state/cloud-tests')


def cloud_run_state(run, cwd=None, key=None):
    """`state` of a cloud run, read straight from the ledger files of `cloud-tests` (STATE_DIR/<project>.json), or None
    when it cannot be read. It never starts a process and never takes the ledger lock: the ledger is replaced
    atomically, so a plain read sees a whole file, and `cloud-tests result` would rewrite it under an exclusive lock
    that another session may hold (review point 6). With `key` only that project's ledger is read: a run of another
    project is not found (review m7)."""
    base = cloud_state_dir()
    try:
        names = sorted(n for n in os.listdir(base) if n.endswith('.json') and not n.endswith('.tmp'))
    except OSError:
        return None
    if key:
        names = [n for n in names if n == f'{key}.json']
    for name in names:
        try:
            with open(os.path.join(base, name)) as fh:
                text = fh.read()
            if run not in text:
                continue
            data = json.loads(text)
        except (OSError, ValueError):
            continue
        entry = ((data.get('runs') or {}).get(run)) if isinstance(data, dict) and isinstance(data.get('runs'), dict) else None
        if isinstance(entry, dict) and isinstance(entry.get('state'), str):
            return entry['state']
    return None


class Env:
    """What classification reads: the snapshot, the clock and the settings (overridable by tests)."""

    def __init__(self, snap=None, now=None, cwd=None, **cfg):
        self.snap = snap or snapshot()
        self.now = time.time() if now is None else now
        self.cwd = cwd
        self.unbounded_after_s = cfg.get('unbounded_after_s', settings.WAIT_UNBOUNDED_AFTER_MIN * 60)
        self.max_bound_s = cfg.get('max_bound_s', settings.max_bound_min(cwd) * 60)
        self.max_canonical_s = cfg.get('max_canonical_s', settings.max_canonical_bound_min(cwd) * 60)
        self.stale_s = cfg.get('stale_s', settings.WAIT_STALE_OUTPUT_MIN * 60)
        self.dev_paths = cfg.get('dev_paths') or developer_paths()
        self.grace_s = cfg.get('grace_s', float(os.environ.get('SUPERVISOR_WAITS_GRACE_S') or DEAD_GRACE_S))
        self.run_state = cfg.get('run_state', cloud_run_state)
        # time the whole classification may take: past it the expensive questions are skipped and the wait lets pass
        self.budget_s = cfg.get('budget_s')
        self.started = time.monotonic()

    def spent(self):
        return self.budget_s is not None and time.monotonic() - self.started >= self.budget_s


def resolve_path(path, cwd, variables=None):
    path = os.path.expanduser(path)
    return path if os.path.isabs(path) else os.path.join(cwd or '', path)


VARIABLE_WAITS = {'heavy-job wait': ('jobs', DETACHED_RX), 'cloud-tests wait': ('runs', RUN_RX),
                  'cloud-tests build-wait': ('runs', RUN_RX)}


def resolve_variable_targets(wait, pid, snap):
    """(wait, unresolved) for a canonical wait whose id is a shell value (`heavy-job wait "$ID"`): the real id is read from
    the arguments of the processes under the shell, and the wait is judged by that job or run. When it cannot be read
    the wait is `unresolved`: nothing is known about its target, so it is never called dead (second review)."""
    unresolved, parts, found, opaque = False, [], {'jobs': [], 'runs': []}, []
    for part in wait['parts']:
        kind = VARIABLE_WAITS.get(part['canonical'])
        if kind and not part[kind[0]] and '$' in part['text']:
            args = ' '.join(' '.join((snap.procs.get(m) or {}).get('argv') or []) for m in snap.subtree(pid) if m != pid)
            ids = kind[1].findall(args)
            if ids:
                part = dict(part, **{kind[0]: ids[:1]})
                found[kind[0]] += ids[:1]
            else:
                unresolved = True
                opaque.append(part)
        parts.append(part)
    # «unresolved» only when nothing else open is left to judge: another wait with no limit in the same command is still one
    unresolved = unresolved and all(p in opaque for p in wait['parts'] if p['bound_s'] is None and not p['works'])
    if not unresolved and not found['jobs'] and not found['runs']:
        return wait, False
    return dict(wait, parts=parts, jobs=wait['jobs'] + found['jobs'], runs=wait['runs'] + found['runs']), unresolved


def requesting(pid, snap):
    """True while a `cloud-tests request` runs under the shell `pid`: the command has not reached its wait yet, and
    stopping it would lose the run it is asking for."""
    for child in snap.subtree(pid) - {pid}:
        argv = (snap.procs.get(child) or {}).get('argv') or []
        at = next((n for n, arg in enumerate(argv[:3]) if os.path.basename(arg) == 'cloud-tests'), None)
        if at is not None:
            rest = argv[at + 1:]
            while rest and rest[0].startswith('-'):
                rest = rest[2:] if rest[0] == '--repo' else rest[1:]
            if rest[:1] == ['request']:
                return True
    return False


def classify(wait, pid, env):
    """(class, proof) of a wait that runs as process `pid`, by the precedence of design D3."""
    snap, now = env.snap, env.now
    if requesting(pid, snap):
        return 'LIVE', 'todavía está pidiendo la ejecución en la nube: aún no ha empezado a esperar'
    wait, unresolved = resolve_variable_targets(wait, pid, snap)
    start = (snap.procs.get(pid) or {}).get('start')
    age = None if start is None else max(0, now - start)
    cwd = snap.cwd(pid) or env.cwd or ''
    mature = age is None or age >= env.grace_s
    queued = None
    states = {}
    for job in wait['jobs']:
        state, exit_info, tail = detached_state(job, snap)
        states[job] = state
        if state in ('finished', 'dead') and mature:
            if state == 'finished':
                code, ended = (exit_info or {}).get('code'), (exit_info or {}).get('ended') or ''
                at = f' a las {util.clock(ended)}' if ended else ''
                return 'JOB_DONE', (f'el trabajo {job} terminó con código {code}{at}'
                                    + (f'; últimas líneas: {tail}' if tail else ''))
            return 'JOB_DONE', f'el trabajo {job} murió sin dejar código de salida' + (f'; últimas líneas: {tail}' if tail else '')
        if state == 'queued':
            queued = job
    if mature and not env.spent():
        # the age comes first: a young wait is never judged dead, so nothing is read for it (review point 6)
        for run in wait['runs']:
            state = env.run_state(run, cwd)
            if state in ('done', 'mismatch', 'expired', 'local'):
                return 'JOB_DONE', f'la ejecución {run} de cloud-tests ya terminó ({state})'
    if mature and not env.spent():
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
    # a wait with no limit of its own whose target is still alive ends when that target ends (`heavy-job wait` returns
    # when the job finishes or dies): it is classified by its target, never called dead for lacking a bound
    live = unbounded_live_target(wait, states, env, cwd)
    if wait['unbounded'] and age is not None and age >= env.unbounded_after_s and not live and not unresolved:
        return 'UNBOUNDED', f'lleva {util.span(age)} sin ningún límite de tiempo'
    for part in wait['parts']:
        cap = part_cap_s(part, env)
        if part['bound_s'] is not None and part['bound_s'] > cap:
            return 'OVERLONG', f'su límite es de {util.span(part["bound_s"])}, por encima de {util.span(cap)}'
    if unresolved:
        return 'UNKNOWN_TARGET', 'espera un trabajo o una ejecución cuyo id está en una variable y no se pudo leer: no se sabe si acabó'
    if queued:
        return 'QUEUED_TARGET', f'el trabajo {queued} sigue en la cola de la máquina'
    if live:
        return 'LIVE', f'sin límite de tiempo, pero espera {live} y acaba cuando él acabe'
    resolved = bool(wait['jobs'] or wait['runs'] or wait['pids'] or wait['pgreps'] or wait['files'] or wait['content']
                    or wait['shape'] in ('sleep', 'follow'))
    if wait['bound_s'] is None:
        # only a loop or `wait` that does its own work has no bound and is still not dead: never call it «acotada»
        return ('LIVE' if resolved else 'UNKNOWN_TARGET',
                'sin límite de tiempo, pero hace su propio trabajo' + ('' if resolved else '; objetivo sin resolver'))
    return ('LIVE', 'acotada y con su objetivo vivo') if resolved else ('UNKNOWN_TARGET', 'acotada, objetivo sin resolver')


def unbounded_live_target(wait, states, env, cwd):
    """Words naming the live target («el trabajo X, en marcha») when every unbounded wait of the command ends with a
    target that is still alive, else ''. Only a canonical `heavy-job wait` and a poll loop of a detached job or a cloud
    run can: they end when that job or run does. A queued job counts (the queue rules judge it, `QUEUED_TARGET`); a
    run whose state could not be read in time is given the benefit of the doubt."""
    open_parts = [p for p in wait['parts'] if p['bound_s'] is None and not p['works']]
    found = ''
    for part in open_parts:
        if part['canonical'] != 'heavy-job wait' and part['shape'] != 'poll loop':
            return ''
        here = ''
        for job in part['jobs']:
            if states.get(job) == 'running':
                here = f'el trabajo {job}, que sigue en marcha'
            elif states.get(job) == 'queued':
                here = f'el trabajo {job}, que sigue en cola'
        if not here and part['shape'] == 'poll loop':
            for run in part['runs']:
                state = 'sent' if env.spent() else env.run_state(run, cwd)
                if state in ('queued', 'sent', 'superseded'):
                    here = f'la ejecución {run} de cloud-tests, que sigue en curso'
        if not here:
            return ''
        found = found or here
    return found


def part_cap_s(part, env):
    """The longest bound a part of a wait may have: canonical waits have their own, longer cap (review point 4)."""
    return env.max_canonical_s if part.get('canonical') else env.max_bound_s


def group_of(snap, pid):
    """How to reach every process of the wait that runs as `pid` (review C-b): `members` are the shell and all that
    descends from it (the stages of a pipe, `heavy-job wait`, a `tail`), `leader` is true when the shell leads its own
    process group (its pgid is its pid, read from /proc, never assumed), and `strays` are the members that left that
    group. `kill -- -<pid>` reaches the group of a leader; otherwise only the members' own pids reach them. A `sleep`
    outside the group is a `passers`, not a stray: it is the pause of a poll loop and ends by itself when the loop does."""
    members = sorted(snap.subtree(pid), key=lambda p: (p != pid, p))
    pgid = (snap.procs.get(pid) or {}).get('pgid')
    leader = pgid == pid
    outside = [m for m in members if leader and (snap.procs.get(m) or {}).get('pgid') != pgid]
    passers = [m for m in outside if m != pid and os.path.basename(((snap.procs.get(m) or {}).get('argv') or [''])[0]) == 'sleep']
    return {'pgid': pgid, 'leader': leader, 'members': members, 'strays': [m for m in outside if m not in passers],
            'passers': passers}


def wait_record(session, pid, wait, env):
    cls, proof = classify(wait, pid, env)
    start = env.snap.procs.get(pid, {}).get('start') or env.now
    return {**group_of(env.snap, pid), 'wid': f'{session}:{pid}:{int(start)}', 'session': session, 'pid': pid,
            'age_s': int(max(0, env.now - start)), 'shape': shape_label(wait), 'bound_s': wait['bound_s'], 'class': cls, 'dead': cls in DEAD_CLASSES,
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
    env = env or Env(snap, now, budget_s=WATCHER_BUDGET_S)
    pids = cli_pids(snap)
    out = []
    for row in rows:
        pid = pids.get(row.get('cli'))
        if not row.get('live') or pid is None:
            continue
        for child, cmd in commands_under(snap, pid):
            wait = parse_wait(cmd)
            if wait is None:
                continue
            if env.spent():
                util.hook_log('hook.log', 'waits: the round budget ran out; the remaining waits are judged next round')
                return out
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
    if not isinstance(sent, dict):         # a corrupt record counts as no record: the wait is not attended
        return False
    return bool(sent.get('delivery') in ATTENDING and (util.num(sent.get('step')) or 0) >= (util.num(rec.get('step')) or 1))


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


def stop_advice(rec):
    """How the session stops the wait of `rec` without leaving a member of it alive (review C-b). The shell of a Bash-tool
    command is the head of its pipeline: a `kill` of its pid alone leaves the other members (`heavy-job wait`, a `tail
    -f`) running and out of the detector's sight. So: the app's task tool first when the session launched it as a
    background task; else `kill -- -<pid>` when the shell leads its own process group (read from /proc, not assumed),
    plus the pids of any member that left the group; else the pids of every member. Never `pkill` or `killall`."""
    pid = rec['pid']
    members = [m for m in (rec.get('members') or [pid])]
    task = 'con TaskStop si la lanzaste como tarea en segundo plano (para toda la tarea); si no, '
    if rec.get('leader'):
        strays = rec.get('strays') or []
        extra = (' y, aparte, `kill ' + ' '.join(str(m) for m in strays) + '` (salieron de su grupo)') if strays else ''
        if strays:
            note = 'el shell es jefe de su grupo'
        elif rec.get('passers'):
            note = 'el shell es jefe de su grupo; un `sleep` pasajero queda fuera y acaba solo'
        else:
            note = 'el shell es jefe de su grupo y los demás miembros que se ven en /proc están en él'
        return task + f'`kill -- -{pid}` ({note}){extra}'
    return task + (f'`kill {" ".join(str(m) for m in members)}` (el shell no es jefe de su grupo: un `kill` solo de su '
                   f'pid dejaría vivos a los demás miembros)' if len(members) > 1 else f'`kill {pid}`')


def text_for(session, waits):
    """The message the supervisor sends to `session` about its dead waits (design D5), or '' when there are none."""
    dead = [w for w in waits if w['session'] == session and w['dead']]
    if not dead:
        return ''
    lines = ['[espera muerta] Tienes en marcha esperas que ya no pueden acabar bien:']
    for w in dead:
        lines.append(f'- pid {w["pid"]}, {w["class"]}, desde hace {util.span(w["age_s"])}: «{w["head"]}». {w["proof"]}. '
                     f'Páralo {stop_advice(w)}.')
    lines.append('Páralas tú, cada una como dice su línea: ningún otro puede pararlas. Lee el resultado que esperabas, '
                 f'actúa según él y, desde ahora, espera con un comando acotado: {CANONICAL_HOWTO}. ' + REMEDY_DEVELOPER)
    return '\n'.join(lines)


# ---------------------------------------------------------------- Stop gates

def sane_counter(entry):
    """False for a counter entry that no count of ours can have written: a `n` that is not a whole, finite number of
    zero or more (`NaN`, `Infinity`, a negative, a text, a float), or an `at` that is not a finite number. json reads
    `NaN` and `Infinity`, and either would make a block repeat without end or never be given (second review)."""
    if not isinstance(entry, dict):
        return True                         # dropped below with the old ones
    n, at = entry.get('n', 0), entry.get('at', 0)
    return (isinstance(n, int) and not isinstance(n, bool) and n >= 0
            and isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at))


def bump(path, key, limit, now=None, keep_s=48 * 3600):
    """Count one block of `key` in `path`; False when it already reached `limit` (the block is not given). A counter
    file that exists but cannot be read as a table is never read as «nothing counted yet»: the file is reset and this
    block is let through, so a damaged file cannot make a block repeat (review m6)."""
    from . import lock as lock_mod
    now = time.time() if now is None else now
    with lock_mod.Store():
        data = util.read_json(path, {}) if not os.path.exists(path) else util.read_json(path, None)
        if not isinstance(data, dict) or not all(sane_counter(v) for v in data.values()):
            util.hook_log('wait-errors.log', f'{os.path.basename(path)}: unreadable block counters, reset')
            util.write_json_atomic(path, {})
            return False
        data = {k: v for k, v in data.items() if isinstance(v, dict) and now - (util.num(v.get('at')) or 0) < keep_s}
        entry = data.get(key) or {'n': 0}
        count = util.num(entry.get('n')) or 0     # a damaged entry is rewritten with a real count, so it stays bounded
        if count >= limit:
            return False
        data[key] = {'n': count + 1, 'at': now}
        util.write_json_atomic(path, data)
    return True


def same_process(rec, snap):
    """True when the process a cached record names is still running: the pid exists and started when the record says
    (its `wid` ends with the start second), so a recycled pid is not taken for the wait that ended."""
    try:
        started = int(str(rec['wid']).rsplit(':', 1)[-1])
        return int(snap.procs[int(rec['pid'])]['start']) == started
    except (KeyError, ValueError, TypeError):
        return False


def drop_from_cache(key, wids):
    """Take the records of `wids` out of the watcher's cache, so no later block repeats them before its next round."""
    from . import lock as lock_mod
    with lock_mod.Store():
        cache = util.read_json(path_of(key, 'cache'), None)
        if not isinstance(cache, dict) or not isinstance(cache.get('waits'), list):
            return
        cache['waits'] = [r for r in cache['waits'] if not (isinstance(r, dict) and r.get('wid') in wids)]
        util.write_json_atomic(path_of(key, 'cache'), cache)


def stop_block(owner, local):
    """Stop-hook reason for a dead wait of a session of the project that nobody attended (or the owner's own), or ''.
    The cache may be 20 minutes old and the watcher does not run during the supervisor's turn: the process a record
    names is looked up again, and a wait that has ended since is neither a block nor kept in the cache (review C2)."""
    key = owner.get('key')
    cache = read_cache(key, local)
    if cache is None:
        return ''
    gone = set()
    try:
        return _stop_block(owner, local, key, cache, gone)
    finally:
        if gone:
            try:
                drop_from_cache(key, gone)
            except OSError:
                pass


def _stop_block(owner, local, key, cache, gone):
    """One block for every dead wait that is due (review C-c): each one is counted against its own limit, but they are
    all named in the same reason, so a supervisor with six of them is stopped once, not six turns in a row."""
    snap = None
    due = []
    for rec in cache.get('waits') or []:
        if not isinstance(rec, dict) or not rec.get('dead') or rec.get('driven'):
            continue
        snap = snap or snapshot()
        if not same_process(rec, snap):
            gone.add(rec.get('wid'))
            continue
        own = rec.get('session') == local
        if not own and attended(key, rec):
            continue
        if not bump(path_of(key, 'blocks'), f'{rec["wid"]}#{rec.get("step", 1)}', settings.WAITS_STOP_BLOCKS_MAX):
            continue
        due.append((own, rec))
    if not due:
        return ''
    parts = []
    mine = [rec for own, rec in due if own]
    if mine:
        for rec in mine:
            rec.update(group_of(snap, int(rec['pid'])))
        lines = [f'({rec["class"]}, pid {rec["pid"]}, «{rec["head"]}»): {rec["proof"]}. Páralo tú {stop_advice(rec)}'
                 for rec in mine]
        count = 'una espera propia muerta' if len(mine) == 1 else f'{len(mine)} esperas propias muertas'
        parts.append(f'tienes {count} ' + '; '.join(lines)
                     + f'; lee el resultado y espera desde ahora con un comando acotado: {CANONICAL_HOWTO}.')
    sessions = []
    for own, rec in due:
        if not own and rec['session'] not in sessions:
            sessions.append(rec['session'])
    for session in sessions:
        recs = [rec for own, rec in due if not own and rec['session'] == session]
        what = '; '.join(f'({rec["class"]}, pid {rec["pid"]}, «{rec["head"]}», paso {rec.get("step", 1)}): {rec["proof"]}'
                         for rec in recs)
        sent = ' '.join(f'`~/.claude/scripts/supervisor-lock waits --sent {session} --pid {rec["pid"]} --delivery '
                        f'delivered|queued|error`' for rec in recs)
        count = 'una espera muerta' if len(recs) == 1 else f'{len(recs)} esperas muertas'
        parts.append(f'la sesión {session} de {owner.get("project")} tiene {count} '
                     f'{what}. Solo ella puede pararlas. Imprime el mensaje con `~/.claude/scripts/supervisor-lock waits '
                     f'--text {session}`, envíaselo con SendMessage y regístralo: {sent}.')
    return 'Antes de terminar el turno: ' + ' Además, '.join(parts)


def own_stop_block(payload, now=None):
    """Stop-hook reason for a dead wait under the session's own CLI process, once per (pid, class), or ''. It reads
    only that process's subtree, so it needs nothing the supervisor's watcher wrote."""
    try:
        session = str(payload.get('session_id') or '')
        snap = snapshot()
        pid = cli_pids(snap).get(session)
        if pid is None:
            return ''
        env = Env(snap, now, cwd=payload.get('cwd'), budget_s=END_OF_TURN_BUDGET_S)
        records = []
        for child, cmd in commands_under(snap, pid):
            wait = parse_wait(cmd)
            if wait is None:
                continue
            if env.spent():
                util.hook_log('hook.log', 'waits: end-of-turn budget exhausted; the turn is let through')
                break
            records.append(wait_record(session, child, wait, env))
        dead = [r for r in records if r['dead']]
        # one block for all of them (review C-c): each wait is counted once, the text names every dead wait of the session
        new = [rec for rec in dead if bump(path_of('own', 'blocks'), f'{session}:{rec["pid"]}:{rec["class"]}', 1, now)]
        if new:
            return text_for(session, dead)
    except Exception:
        util.hook_log('hook-errors.log', 'own-stop-block\n' + __import__('traceback').format_exc().rstrip())
    return ''


def stop_own(payload, lock):
    """`own_stop_block` for a session of a live, unpaused supervision, else ''. Paused projects and fallback episodes
    keep every session still: nothing is asked of them."""
    from . import providers
    if providers.pause_of((lock or {}).get('checkout')) or providers.fallback_of(project=(lock or {}).get('checkout')):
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

PROPOSAL_S = 3600           # the bound a proposal gives: one look an hour; the wait is armed again when it ends
NO_PROPOSAL = ('No hay una orden lista que proponer para esta: acótala a mano, con `timeout <segundos>` delante de la '
               'espera (o `--timeout <segundos>` si es `heavy-job wait` o `cloud-tests wait`), sin cambiar nada más.')


def bash_accepts(command):
    """False only when `bash -n` says the command is not valid shell (a missing bash is not a reason to refuse)."""
    try:
        return subprocess.run(['bash', '-n', '-c', command], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True


def command_word_offset(text, a, b):
    """Where the command word of the simple command `text[a:b]` starts, after its assignments and the builtins that
    `timeout` cannot run (`exec`, `command`, `builtin`, `time`)."""
    ws, _redirs = waitparse.words(text, a, b)
    i = 0
    while i < len(ws) and (waitparse.ASSIGNMENT.match(ws[i]['v']) or ws[i]['v'] in ('exec', 'command', 'builtin', 'time', '!')):
        i += 1
    return ws[i]['s'] if i < len(ws) else None


def judge(command, max_s, max_canonical_s, folders, cwd):
    """The rule a background command breaks as (rule, wait, parts), or None. The parts are the stages that break it
    (the open or too long waits, or the hand-made polls)."""
    wait = parse_wait(command)
    if wait is None:
        return None
    for path in wait['files'] + wait['content']:
        if under(resolve_path(path, cwd), folders):
            return 'developer', wait, [path]
    for p in wait['pgreps']:
        try:
            self_match = p['full'] and re.search(p['pattern'], command)
        except re.error:
            self_match = False
        if self_match:
            return 'self-match', wait, [p]
    polls = hand_polls(wait)
    if polls:
        return 'hand-poll', wait, polls
    # the shell's own `wait` ends when the children of that shell end: it is judged through them (a child that is itself
    # a wait without a limit is denied for what it is), never for lacking a bound of its own (review C-d)
    offenders = [part for part in wait['parts'] if part['shape'] != 'wait' and (
        part['bound_s'] is None or part['bound_s'] > (max_canonical_s if part['canonical'] else max_s))]
    if offenders:
        # every stage that waits is judged by itself, whatever surrounds it: a loop that also works is denied too, but
        # the proposal bounds it and lets it work, and the detector never calls it a dead wait
        open_ = [part for part in offenders if part['bound_s'] is None]
        return ('unbounded' if open_ else 'too-long'), wait, offenders
    return None


def bound_edit(part, command, seconds, compound=False):
    """The edit (start, end, text) that puts `seconds` on one offending stage, or None when it cannot be made in
    place. Canonical waits get their own option; a wait already inside a `timeout` gets that number changed; any
    other stage runs behind `timeout`, a loop through `bash -c`."""
    src = part.get('bound_src') or {}
    n = int(seconds)
    if part['canonical']:
        unit = part['unit']
        value = max(1, n // unit)
        if src.get('kind') == 'timeout' and part['bound_s'] is not None and src.get('span'):
            return src['span'][0], src['span'][1], str(n)
        if part.get('option_span'):
            return part['option_span'][0], part['option_span'][1], str(value)
        if part.get('insert_at') is not None:
            return part['insert_at'], part['insert_at'], f' {part["option"]} {value}'
        return None
    if src.get('kind') == 'timeout' and part['bound_s'] is not None and src.get('span'):
        return src['span'][0], src['span'][1], str(n)
    span = part.get('span')
    if span is None:
        # inside a `bash -c` script: the whole stage of the command runs behind `timeout`, as it is; not when the script
        # also does real work next to the wait (a build would be killed with it, review C-d)
        top = part.get('top')
        if top is None or (compound and not part.get('sole')):
            return None
        a, b = top
        if waitparse.block(command, a, b):
            return a, b, f'timeout {n} bash -c {shlex.quote(command[a:b])}'
        at = command_word_offset(command, a, b)
        return None if at is None else (at, at, f'timeout {n} ')
    if part['shape'] == 'wait' or part.get('local_refs'):
        return None
    a, b = span
    stage = command[a:b]
    if waitparse.block(command, a, b):
        return a, b, f'timeout {n} bash -c {shlex.quote(stage)}'
    at = command_word_offset(command, a, b)
    return None if at is None else (at, at, f'timeout {n} ')


def apply_edits(command, edits):
    for start, end, text in sorted(edits, reverse=True):
        command = command[:start] + text + command[end:]
    return command


def outermost(parts):
    """The parts that are not inside the span of another one (a bound on the outer stage bounds what is inside)."""
    kept = []
    for part in sorted(parts, key=lambda p: ((p.get('span') or (0, 0))[0], -(p.get('span') or (0, 0))[1])):
        span = part.get('span')
        if span and any(k.get('span') and k['span'][0] <= span[0] and span[1] <= k['span'][1] for k in kept):
            continue
        kept.append(part)
    return kept


def poll_edit(part, command, seconds):
    """The edit that replaces a hand-made poll with the canonical wait on its target, or None."""
    n = int(min(seconds, part['bound_s'] if part['bound_s'] else seconds))
    if part['jobs']:
        text = f'heavy-job wait {part["jobs"][0]} --timeout {n}'
    elif part['runs']:
        text = f'cloud-tests wait {part["runs"][0]} --timeout {n}'
    else:
        return None
    span = part.get('span')
    if span is None and part.get('sole'):
        span = part.get('top')              # the poll is all of a `bash -c` script: replace the whole stage
    return None if span is None else (span[0], span[1], text)


def fix_once(command, rule, parts, seconds, compound=False):
    """One round of a proposal: the command with every stage that breaks `rule` repaired, or None."""
    edits = []
    for part in outermost(parts):
        edit = poll_edit(part, command, seconds) if rule == 'hand-poll' else bound_edit(part, command, seconds, compound)
        if edit is None:
            return None
        edits.append(edit)
    return apply_edits(command, edits) if edits else None


def propose(command, first, max_s, max_canonical_s, folders, cwd):
    """The same command with its limit in its place, or None. Only a command that `judge` lets pass and `bash -n` accepts
    is ever proposed; when repairing the stages one by one does not lead there, the whole command runs behind `timeout`,
    unless it also does real work (a build, a job): a `timeout` over all of it would kill that work (review C-d)."""
    rule, _wait, parts = first
    if rule in ('developer', 'self-match'):
        return None
    candidate, current = command, (rule, parts)
    for _ in range(4):
        repaired = fix_once(candidate, current[0], current[1], min(max_s if current[0] != 'hand-poll' else PROPOSAL_S, PROPOSAL_S),
                            bool(_wait.get('compound')))
        if repaired is None or repaired == candidate:
            break
        candidate = repaired
        verdict = judge(candidate, max_s, max_canonical_s, folders, cwd)
        if verdict is None:
            if bash_accepts(candidate):
                return candidate
            break
        if verdict[0] in ('developer', 'self-match'):
            break
        current = (verdict[0], verdict[2])
    if _wait.get('compound'):
        return None                         # the command also does real work: `timeout` over all of it would kill that work
    whole = f'timeout {int(min(max_s, PROPOSAL_S))} bash -c {shlex.quote(command)}'
    if judge(whole, max_s, max_canonical_s, folders, cwd) is None and bash_accepts(whole):
        return whole
    return None


HEREDOC_WHY = {
    'unbounded': 'la espera no tiene ningún límite de tiempo: si su objetivo muere o el patrón nunca coincide, la sesión se '
                 'queda parada para siempre.',
    'too-long': 'la espera tiene un límite por encima de lo que se permite en segundo plano.',
    'hand-poll': 'sondea a mano un trabajo o una ejecución en la nube, para lo que existe el comando canónico '
                 '(`heavy-job wait <id>` o `cloud-tests wait <id>`, con su límite).'}


def gate_check(command, background, terminal=False, cwd=None, max_bound_s=None, dev_paths=None, max_canonical_s=None):
    """What `wait-gate` denies a command for, as {rule, reason, proposal}, or None. `proposal` is the same command with
    its limit in its place (it passes this gate and `bash -n`), or None when no safe one exists: the reason then
    says so. `background` is Bash's run_in_background; `terminal` the app terminal tool: both can run without end,
    which a foreground Bash call or a Monitor cannot (their tools bound them). Rules: `developer`, `self-match`,
    `hand-poll`, `unbounded`, `too-long`."""
    if not (background or terminal):
        return None
    max_s = settings.max_bound_min(cwd) * 60 if max_bound_s is None else max_bound_s
    max_c = max(settings.max_canonical_bound_min(cwd) * 60, max_s) if max_canonical_s is None else max_canonical_s
    folders = developer_paths() if dev_paths is None else dev_paths
    verdict = judge(command, max_s, max_c, folders, cwd)
    if verdict is None:
        return None
    rule, wait, parts = verdict
    if rule == 'developer':
        return {'rule': rule, 'proposal': None, 'reason': f'Esto espera algo que solo el desarrollador puede dejar en '
                f'{parts[0]}: una espera no se lo pide. ' + REMEDY_DEVELOPER + ' Si el fichero lo está descargando esta misma '
                'sesión (curl, wget), no hay forma de esperarlo en segundo plano, ni con `timeout`: solo cabe en primer '
                'plano, donde la herramienta ya acota el tiempo.'}
    if rule == 'self-match' and wait.get('absence') is False:
        # waiting for the process to APPEAR: the pattern finds the shell itself at once, so the loop ends at once and
        # waits for nothing (it does not run forever)
        return {'rule': rule, 'proposal': None, 'reason': (
            f'El patrón «{parts[0]["pattern"]}» de pgrep -f o pkill -f aparece en este mismo comando, así que encuentra '
            f'al propio shell y la espera terminaría al instante sin esperar a nada. Para esperar a que algo aparezca, '
            f'mira un fichero o un puerto que ese trabajo cree (`until [ -e <fichero> ]; do sleep 5; done`, dentro de '
            f'`timeout <segundos>`) o escribe el patrón de forma que no coincida con esta orden (`[m]ake`). ' + NO_PROPOSAL)}
    if rule == 'self-match':
        return {'rule': rule, 'proposal': None, 'reason': (
            f'El patrón «{parts[0]["pattern"]}» de pgrep -f o pkill -f aparece en este mismo comando, así que encontraría '
            f'siempre el propio shell y la espera no acabaría nunca. Espera por el pid (`until ! kill -0 <pid> '
            f'2>/dev/null; do sleep 5; done`, dentro de `timeout <segundos>`) o por el trabajo (`heavy-job wait <id> '
            f'--timeout <segundos>`). ' + NO_PROPOSAL)}
    if any(part.get('heredoc') for part in parts):
        return {'rule': rule, 'proposal': None, 'reason': (
            'Esta espera está dentro de un heredoc que alimenta a un shell (`bash <<EOF`, `sh -s <<EOF`, `cat <<EOF | '
            'bash`): su cuerpo es el programa que ese shell ejecuta, y ' + HEREDOC_WHY[rule] + ' No se propone una orden '
            'automática, porque habría que editar el cuerpo del heredoc. Pon el límite dentro del propio script (`timeout '
            '<segundos>` delante de la espera, o `--timeout <segundos>` si es `heavy-job wait` o `cloud-tests wait`), o '
            'guarda el script en un fichero y lánzalo con `timeout <segundos> bash <fichero>`.')}
    proposal = propose(command, verdict, max_s, max_c, folders, cwd)
    ending = (f'Orden propuesta, la misma con el límite en su sitio: `{proposal}`. Al acabar el límite, mira el '
              f'resultado y, si hace falta, vuelve a esperar.') if proposal else NO_PROPOSAL
    if rule == 'hand-poll':
        part = parts[0]
        if part['jobs']:
            alt = (f'`heavy-job wait {part["jobs"][0]} --timeout {PROPOSAL_S}`', f'el trabajo {part["jobs"][0]}')
        else:
            alt = (f'`cloud-tests wait {part["runs"][0]} --timeout {PROPOSAL_S}`',
                   f'la ejecución en la nube {part["runs"][0]}')
        return {'rule': rule, 'proposal': proposal, 'reason': (
            f'Esto sondea a mano {alt[1]}: para eso existe el comando canónico, que devuelve su código de salida: '
            f'{alt[0]}. ' + ending)}
    caps = [max_c if part['canonical'] else max_s for part in parts]
    if rule == 'unbounded':
        why = 'no tiene ningún límite de tiempo'
    else:
        long_ = next(part for part, cap in zip(parts, caps) if part['bound_s'] is not None and part['bound_s'] > cap)
        why = (f'tiene un límite de {util.span(long_["bound_s"])}, por encima de las '
               f'{util.span(max_c if long_["canonical"] else max_s)} que se permiten')
    return {'rule': rule, 'proposal': proposal, 'reason': (
        f'Una espera en segundo plano {why}: si su objetivo muere o el patrón nunca coincide, la sesión se queda '
        f'parada para siempre. Acótala con `timeout`/`--timeout`. ' + ending)}


def gate_decide(command, background, terminal=False, cwd=None, max_bound_s=None, dev_paths=None, max_canonical_s=None):
    """`gate_check` as the (rule, reason) pair the hook prints, or None."""
    verdict = gate_check(command, background, terminal, cwd, max_bound_s, dev_paths, max_canonical_s)
    return None if verdict is None else (verdict['rule'], verdict['reason'])


def cmd_waits(args):
    from . import census, lock as lock_mod, projects
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None))
    key = project['key']
    now = time.time()
    if args.sent:
        return record_sent(key, args)
    rows = census.collect_sessions(project, False, {}, activity=True)
    if args.agents:
        from . import stalls
        found = stalls.progress_lines([r for r in rows if not args.session or r['id'] == args.session], key, now)
        print(json.dumps({'key': key, 'agents': found}, indent=2) if args.json else '\n'.join(
            [a['line'] for a in found] + [f'agents: {len(found)} live in {key}']))
        return 0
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
