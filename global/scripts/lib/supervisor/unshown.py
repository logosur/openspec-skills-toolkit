"""Deliverables nobody has shown to the developer yet: the detector behind `supervisor-lock unshown` and its gates.

A result the developer must see or judge (a video, a review page, a report, a poster) is not delivered by existing on
disk: it is delivered when a session sends it with `SendUserFile` or opens it in his Chrome. Closing and archiving the
sessions of a project must wait for that, or the work that made the file is gone before anybody looked at it.

What counts as a deliverable (modified within `unshown.window_h` hours, in the project tree and all its worktrees):
review pages and reports (`review*.html`, `revision*.html`, `informe*.html`) wherever they are, and, inside a `final/` or
`review/` folder, video and audio files, posters (`*-poster.png|jpg`) and images. Working and input folders
(`unshown.skip_dirs`: out, assets, sources, input, work, scratch, ...) are not walked at all. They are grouped by
delivery folder: one entry per folder.

What counts as shown: after the file was last written, a `SendUserFile` call of a session (not of a subagent, whose
files are never seen to reach him) listed it and its result said it was delivered, a `google-chrome` command named
it, or such a call or command was about a page that links to it (`src`, `href`, `poster`, `url()`, a relative path from
the page's folder). The evidence is read from the main transcripts of every session on the machine, archived ones included,
by their raw bytes (a transcript is up to hundreds of MB), with a cache that only reads what a transcript grew since.
A deliverable that is not for him is waived with `--waive PATH --why "<reason>"`, kept in the project's registry folder.

The result is `partial` when the time budget ran out before every transcript was read: a gate never acts on it."""
import glob
import hashlib
import json
import mmap
import os
import re
import subprocess
import time
from urllib.parse import quote, unquote

from . import projects, settings, transcripts, turn_budget, util

MEDIA_EXT = frozenset(('.mp4', '.webm', '.mov', '.mp3', '.wav'))
IMAGE_EXT = frozenset(('.png', '.jpg', '.jpeg'))
IMAGE_DIRS = ('final', 'review')
PAGE_NAME = re.compile(r'^(?:review|revision|revisión|informe)[^/]*\.html?$', re.I)
POSTER_NAME = re.compile(r'-poster\.(?:jpe?g|png)$', re.I)
NOT_A_DELIVERY = re.compile(r'template|\.tmpl|\.example\.', re.I)
SKIP_DIRS = frozenset(('node_modules', '.git', 'vendor', '.venv', 'venv', '__pycache__', '.cache', 'cache', 'caches',
                       '.next', '.nuxt', '.tox', '.gradle', '.npm', '.yarn', 'site-packages'))
SLACK_S = 2.0               # a file written this close after the showing is still the file that was shown
MIN_WHY = 10
MAX_LINE = 4 << 20          # a transcript line longer than this is never a tool call of ours
PAGE_MAX_BYTES = 4 << 20
FLOOR_SLACK_S = 5
CACHE_KEEP_S = 8 * 86400
NEEDLES = (b'"name":"SendUserFile"', b'"name": "SendUserFile"', b'google-chrome')
CHROME = re.compile(r'(?<![\w/.-])google-chrome(?:-stable)?(?=\s)')
LINK = re.compile(r'''(?:\b(?:src|href|poster|data-src|data-video)\s*=\s*|url\(\s*)["']?([^"'\s)>]+)''', re.I)
HTML_TOKEN = re.compile(r'''(?:file://)?(/[^\s'"<>|;&]+\.html?)\b''', re.I)


GATE_TTL_S = 120   # a hook has a few seconds: it trusts what the watcher found in the last two minutes


def ttl_s():
    """How long a scan result is reused by the gates and the watcher (seconds)."""
    try:
        return max(0.0, float(os.environ.get('SUPERVISOR_UNSHOWN_TTL', 60)))
    except ValueError:
        return 60.0


def gate_ttl():
    return ttl_s() if 'SUPERVISOR_UNSHOWN_TTL' in os.environ else GATE_TTL_S


def state_dir():
    return os.path.join(util.home(), 'unshown')


def wanted():
    return bool(settings.UNSHOWN['enabled'])


# ---------------------------------------------------------------- the deliverables on disk

class Budget:
    def __init__(self, seconds):
        self.deadline = time.monotonic() + seconds if seconds else None

    def check(self):
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise TimeoutError('unshown scan over budget')


def kind_of(name, ext, in_delivery_folder):
    """media | page | poster | image, or None when the file is not a deliverable. A review page or report counts
    wherever it is; a video, audio, poster or image only inside a `final/` or `review/` folder (what a render leaves in
    its working folders is not delivered)."""
    if NOT_A_DELIVERY.search(name):
        return None
    if ext in ('.html', '.htm'):
        return 'page' if PAGE_NAME.match(name) else None
    if not in_delivery_folder:
        return None
    if ext in MEDIA_EXT:
        return 'media'
    if POSTER_NAME.search(name):
        return 'poster'
    if ext in IMAGE_EXT:
        return 'image'
    return None


def group_dir(path, kind, root):
    """The folder a file is delivered in: the nearest `final`/`review` folder for an image, its own folder otherwise."""
    folder = os.path.dirname(path)
    if kind != 'image':
        return folder
    probe = folder
    while probe.startswith(root) and probe != root:
        if os.path.basename(probe) in IMAGE_DIRS:
            return probe
        probe = os.path.dirname(probe)
    return folder


def walk(root, floor, budget, skip=()):
    """[{path, kind, mtime, root}] of the deliverables under `root` written at or after `floor` (epoch s)."""
    found = []
    stack = [(root, False)]
    while stack:
        folder, in_delivery = stack.pop()
        budget.check()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            try:
                if entry.is_dir(follow_symlinks=False):
                    if name in SKIP_DIRS or name in skip or (name == 'worktrees' and os.path.basename(folder) == '.claude'):
                        continue
                    stack.append((entry.path, in_delivery or name in IMAGE_DIRS))
                    continue
                # outside a delivery folder only a page counts (`kind_of`): every other name is left at once
                if not in_delivery and not name.lower().endswith(('.html', '.htm')):
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                kind = kind_of(name, os.path.splitext(name)[1].lower(), in_delivery)
                if kind is None:
                    continue
                mtime = entry.stat(follow_symlinks=False).st_mtime
            except OSError:
                continue
            if mtime >= floor:
                found.append({'path': entry.path, 'kind': kind, 'mtime': mtime, 'root': root})
    return found


def git_lines(repo, args):
    out = subprocess.run(['git', '-C', repo, '--literal-pathspecs', *args], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    if out.returncode != 0:
        return None
    return [p for p in out.stdout.decode('utf-8', 'replace').split('\0') if p]


def worktrees_of(repo):
    listing = projects.git(['worktree', 'list', '--porcelain'], repo) or ''
    return [line[9:].rstrip('/') for line in listing.splitlines() if line.startswith('worktree ')]


def roots_of(project):
    """[(folder, is_worktree)]: the checkout, plus every worktree of the repository (of each repository inside a
    workspace) that lives outside it. The folder `.claude/worktrees` of the checkout is walked as its own roots."""
    checkout = os.path.realpath(project['checkout'])
    repos = [checkout]
    if project.get('kind') == 'workspace':
        try:
            repos = [e.path for e in os.scandir(checkout) if e.is_dir() and os.path.exists(os.path.join(e.path, '.git'))]
        except OSError:
            repos = []
    roots, seen = [(checkout, False)], {checkout}
    for repo in repos:
        for path in worktrees_of(repo):
            real = os.path.realpath(path)
            if real in seen or real == os.path.realpath(repo) or not os.path.isdir(real):
                continue
            seen.add(real)
            roots.append((real, True))
    return roots


def drop_stale_checkouts(found, root):
    """In a worktree, a tracked file git sees as unchanged was only written by the checkout that made the worktree: its
    modification time says nothing about when the work was done. A file that is untracked or modified stays."""
    if not found:
        return found
    rels = [os.path.relpath(f['path'], root) for f in found]
    try:
        tracked = git_lines(root, ['ls-files', '-z', '--', *rels])
        changed = git_lines(root, ['diff', '--name-only', '-z', 'HEAD', '--', *rels])
    except (OSError, subprocess.SubprocessError):
        return found
    if tracked is None or changed is None:
        return found
    stale = set(tracked) - set(changed)
    return [f for f, rel in zip(found, rels) if rel not in stale]


def deliverables(project, floor, budget):
    found = []
    for root, is_worktree in roots_of(project):
        here = walk(root, floor, budget, frozenset(settings.UNSHOWN['skip_dirs']))
        found += drop_stale_checkouts(here, root) if is_worktree else here
    unique = {}
    for item in found:
        unique.setdefault(os.path.realpath(item['path']), item)
    return list(unique.values())


# ---------------------------------------------------------------- waivers

def waivers_path(project):
    return os.path.join(project['checkout'], '.claude', 'context', 'supervisor', 'unshown-waivers.json')


def read_waivers(project):
    data = util.read_json(waivers_path(project), {})
    return {k: v for k, v in (data if isinstance(data, dict) else {}).items()
            if isinstance(v, dict) and util.num(v.get('at')) is not None}


def waived_by(waivers, item):
    for path, waiver in waivers.items():
        if (item['path'] == path or item['path'].startswith(path.rstrip('/') + '/')) \
                and item['mtime'] <= waiver['at'] + SLACK_S:
            return path
    return None


def add_waiver(project, path, why, by=None):
    """Record that `path` (a file, or a folder and what is in it today) is not for the developer. Raises ValueError."""
    why = ' '.join(str(why or '').split())
    if len(why) < MIN_WHY:
        raise ValueError(f'--why needs the concrete reason, at least {MIN_WHY} characters')
    real = os.path.abspath(os.path.expanduser(path))
    if not os.path.exists(real):
        raise ValueError(f'{real} does not exist')
    data = read_waivers(project)
    data[real] = {'why': why, 'at': time.time(), 'by': by or os.environ.get('CLAUDE_CODE_SESSION_ID') or '-',
                  'date': util.now_iso()}
    util.write_json_atomic(waivers_path(project), data)
    return real


# ---------------------------------------------------------------- what was shown, from the transcripts

def project_slugs(project):
    names = [os.path.realpath(project['checkout'])]
    names += [r for r, _ in roots_of(project)]
    base = os.path.join(os.path.dirname(names[0]), 'worktrees', os.path.basename(names[0]))
    names.append(base)
    return tuple(sorted({transcripts.slug_of(n) for n in names}))


def in_project_dirs(path, slugs):
    folder = os.path.relpath(path, transcripts.projects_dir()).split(os.sep, 1)[0]
    return any(folder == s or folder.startswith(s + '-') for s in slugs)


def read_cache():
    data = util.read_json(os.path.join(state_dir(), 'events.json'), {})
    return data if isinstance(data, dict) else {}


def event_from_line(line, line_start, fallback_ts):
    """The showing events of one transcript line (a list), or []."""
    if b'"tool_use"' not in line:
        return []
    try:
        rec = json.loads(line)
    except ValueError:
        return []
    if not isinstance(rec, dict) or rec.get('type') != 'assistant':
        return []
    ts = util.parse_ts(rec.get('timestamp')) or fallback_ts
    cwd = rec.get('cwd') if isinstance(rec.get('cwd'), str) else ''
    out = []
    for item in transcripts.content_items(rec):
        if item.get('type') != 'tool_use' or not isinstance(item.get('input'), dict):
            continue
        name, tool_input = str(item.get('name') or ''), item['input']
        if name.endswith('SendUserFile'):
            files = [v for key in ('files', 'file', 'path', 'paths')
                     for v in (tool_input.get(key) if isinstance(tool_input.get(key), list) else [tool_input.get(key)])
                     if isinstance(v, str) and v]
            files = [f if os.path.isabs(f) else os.path.join(cwd, f) for f in files]
            if files:
                out.append({'ts': ts, 'k': 's', 'v': files, 'ls': line_start, 'id': str(item.get('id') or '')})
        elif name == 'Bash' or name.endswith('run_in_terminal'):
            command = tool_input.get('command')
            if isinstance(command, str) and CHROME.search(command):
                out.append({'ts': ts, 'k': 'c', 'v': command[:6000], 'ls': line_start})
    return out


RESULT_WINDOW = 4 << 20       # how far after its call a tool's result is looked for
FAILED = re.compile(r'denied|error|failed|cancel|not delivered|rejected|refused', re.I)


def delivery_state(mm, call_id, after):
    """True when the SendUserFile call `call_id` got a result that is not a failure, False when it failed, None when
    the result is not there (yet)."""
    if not call_id:
        return None
    end = min(len(mm), after + RESULT_WINDOW)
    for form in (f'"tool_use_id": "{call_id}"'.encode(), f'"tool_use_id":"{call_id}"'.encode()):
        pos = mm.find(form, after, end)
        while pos >= 0:
            ls = mm.rfind(b'\n', 0, pos) + 1
            le = mm.find(b'\n', pos)
            le = len(mm) if le < 0 else le
            if le - ls <= MAX_LINE:
                try:
                    rec = json.loads(mm[ls:le])
                except ValueError:
                    rec = None
                for item in transcripts.content_items(rec) if isinstance(rec, dict) else []:
                    if item.get('type') == 'tool_result' and item.get('tool_use_id') == call_id:
                        text = item.get('content')
                        text = ' '.join(str(c.get('text') or '') for c in text if isinstance(c, dict)) \
                            if isinstance(text, list) else str(text or '')
                        return not (item.get('is_error') or FAILED.search(text[:400]))
            pos = mm.find(form, le, end)
    return None


def scan_transcript(path, start, fallback_ts):
    """(showing events, where to resume) of the lines of `path` that begin at or after `start`, found by raw byte
    search. A SendUserFile counts only when its result says it reached the developer; one whose result is not there
    yet is left out and `resume` points at its line, so the next scan looks again."""
    events, resume = [], None
    with open(path, 'rb') as fh:
        if os.fstat(fh.fileno()).st_size == 0:
            return events, resume
        mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            done = set()
            for needle in NEEDLES:
                pos = start
                while True:
                    pos = mm.find(needle, pos)
                    if pos < 0:
                        break
                    ls = mm.rfind(b'\n', 0, pos) + 1
                    le = mm.find(b'\n', pos)
                    le = len(mm) if le < 0 else le
                    pos = le + 1
                    if ls in done or le - ls > MAX_LINE or ls < start:
                        continue
                    done.add(ls)
                    for ev in event_from_line(mm[ls:le], ls, fallback_ts):
                        if ev['k'] == 's':
                            state = delivery_state(mm, ev.pop('id', ''), le)
                            if state is None:
                                resume = ls if resume is None else min(resume, ls)
                            if not state:
                                continue
                        events.append(ev)
        finally:
            mm.close()
    return events, resume


def transcript_events(path, cache):
    """Cached showing events of a transcript, reading only what it grew since the last time."""
    st = os.stat(path)
    entry = cache.get(path)
    with open(path, 'rb') as fh:
        head = hashlib.sha1(fh.read(512)).hexdigest()
    if entry and entry.get('head') == head and entry.get('size') == st.st_size \
            and entry.get('mtime_ns') == st.st_mtime_ns and entry.get('resume') is None:
        return entry['events']
    start, kept = 0, []
    if entry and entry.get('head') == head and 0 < entry.get('size', 0) <= st.st_size:
        with open(path, 'rb') as fh:
            mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
            try:
                start = mm.rfind(b'\n', 0, entry['size']) + 1
            finally:
                mm.close()
        if entry.get('resume') is not None:
            start = min(start, entry['resume'])
        kept = [e for e in entry['events'] if e.get('ls', 0) < start]
    found, resume = scan_transcript(path, start, st.st_mtime)
    cache[path] = {'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'head': head, 'events': kept + found,
                   'resume': resume}
    return kept + found


def read_events(paths, cache, budget):
    events = []
    for path in paths:
        budget.check()
        try:
            events += transcript_events(path, cache)
        except OSError:
            continue
    return events


def save_cache(cache, now):
    keep = {p: e for p, e in cache.items()
            if os.path.exists(p) and now - util.file_mtime(p) < CACHE_KEEP_S}
    try:
        util.write_json_atomic(os.path.join(state_dir(), 'events.json'), keep)
    except OSError:
        pass


# ---------------------------------------------------------------- judging

def norm_keys(path):
    return {os.path.normpath(path), os.path.realpath(path)}


def links_of(page):
    """The absolute paths a page references (src, href, poster, url()), resolved from its own folder."""
    try:
        with open(page, 'rb') as fh:
            text = fh.read(PAGE_MAX_BYTES).decode('utf-8', 'replace')
    except OSError:
        return set()
    folder = os.path.dirname(page)
    out = set()
    for ref in LINK.findall(text):
        if ref.startswith(('data:', 'http:', 'https:', '#', 'mailto:', 'javascript:')):
            continue
        ref = unquote(ref.split('#', 1)[0].split('?', 1)[0])
        if ref.startswith('file://'):
            ref = ref[7:]
        if not ref:
            continue
        out |= norm_keys(ref if os.path.isabs(ref) else os.path.join(folder, ref))
    return out


def shown_times(items, events):
    """{path: epoch of the last showing} for the paths of `items`, and for what the pages shown link to."""
    home = os.path.expanduser('~')
    direct, pages = {}, {}

    def note(table, path, ts):
        for key in norm_keys(path):
            if ts > table.get(key, 0):
                table[key] = ts

    texts = []
    for ev in events:
        if ev['k'] == 's':
            for path in ev['v']:
                note(direct, path, ev['ts'])
                if path.lower().endswith(('.html', '.htm')):
                    note(pages, path, ev['ts'])
        else:
            text = ev['v'].replace('${HOME}', home).replace('$HOME', home).replace(' ~/', ' ' + home + '/')
            texts.append((ev['ts'], text))
            for token in HTML_TOKEN.findall(unquote(text)):
                note(pages, token, ev['ts'])
    for item in items:
        for ts, text in texts:
            if item['path'] in text or quote(item['path']) in text:
                note(direct, item['path'], ts)
    cover = dict(direct)
    for page, ts in pages.items():
        if not os.path.isfile(page) or util.file_mtime(page) > ts + SLACK_S:
            continue    # a page rewritten after it was shown is another page
        for target in links_of(page):
            if ts > cover.get(target, 0):
                cover[target] = ts
    return cover


def is_shown(item, cover):
    return max((cover.get(k, 0) for k in norm_keys(item['path'])), default=0) + SLACK_S >= item['mtime']


def entries_of(items, root_of):
    groups = {}
    for item in items:
        groups.setdefault(group_dir(item['path'], item['kind'], root_of(item)), []).append(item)
    out = []
    for folder, files in groups.items():
        files.sort(key=lambda f: f['path'])
        out.append({'dir': folder, 'newest': max(f['mtime'] for f in files),
                    'files': [{'path': f['path'], 'kind': f['kind'], 'mtime': f['mtime']} for f in files]})
    return sorted(out, key=lambda e: -e['newest'])


def empty(window_h, **extra):
    return dict({'enabled': True, 'window_h': window_h, 'entries': [], 'waived': [], 'partial': False,
                 'candidates': 0}, **extra)


def compute(project, now=None, budget_s=None, write_cache=True):
    """The deliverables of the project nobody has shown. Never raises for a missing file or an unreadable one; a scan
    over its budget returns what it has with `partial` true."""
    cfg = settings.UNSHOWN
    window_h = cfg['window_h']
    if not cfg['enabled']:
        return {'enabled': False, 'window_h': window_h, 'entries': [], 'waived': [], 'partial': False, 'candidates': 0}
    now = time.time() if now is None else now
    budget = Budget(budget_s)
    result = empty(window_h)
    cache = read_cache()
    try:
        items = deliverables(project, now - window_h * 3600, budget)
        result['candidates'] = len(items)
        waivers = read_waivers(project)
        waived = {}
        left = []
        for item in items:
            w = waived_by(waivers, item)
            if w:
                waived[w] = waivers[w]
            else:
                left.append(item)
        result['waived'] = [dict(w, path=p) for p, w in sorted(waived.items())]
        if left:
            floor = min(i['mtime'] for i in left) - FLOOR_SLACK_S
            every = sorted((p for p in glob.glob(os.path.join(glob.escape(transcripts.projects_dir()), '**', '*.jsonl'),
                                                recursive=True)
                            if '/subagents/' not in p and util.file_mtime(p) >= floor),
                           key=lambda p: -util.file_mtime(p))
            slugs = project_slugs(project)
            ours = [p for p in every if in_project_dirs(p, slugs)]
            events = read_events(ours, cache, budget)
            cover = shown_times(left, events)
            left = [i for i in left if not is_shown(i, cover)]
            if left:
                rest = [p for p in every if p not in set(ours)]
                events += read_events(rest, cache, budget)
                cover = shown_times(left, events)
                left = [i for i in left if not is_shown(i, cover)]
        roots = sorted((r for r, _ in roots_of(project)), key=len, reverse=True)

        def root_of(item):
            return next((r for r in roots if item['path'].startswith(r + '/')), item['root'])
        result['entries'] = entries_of(left, root_of)
    except TimeoutError:
        result['partial'] = True
        result['entries'] = entries_of([], lambda i: i['root'])
    finally:
        if write_cache:
            save_cache(cache, now)
    return result


def result_path(project):
    return os.path.join(state_dir(), f'{project["key"]}.json')


def cached(project, ttl_s=None, budget_s=8):
    """`compute`, at most once per `ttl_s` for the project: the watcher polls every few seconds. A partial result is
    not kept, so the next call goes on reading where this one stopped (the transcript cache keeps the progress)."""
    if not wanted():
        return compute(project)
    ttl_s = globals()['ttl_s']() if ttl_s is None else ttl_s
    stored = util.read_json(result_path(project), {})
    if isinstance(stored, dict) and time.time() - (util.num(stored.get('at')) or 0) < ttl_s \
            and isinstance(stored.get('result'), dict):
        return stored['result']
    result = compute(project, budget_s=budget_s)
    if not result['partial']:
        try:
            util.write_json_atomic(result_path(project), {'at': time.time(), 'result': result})
        except OSError:
            pass
    return result


def blocking(project, budget_s=8, ttl_s=None, unfinished=None):
    """The entries that hold the closing of the project's sessions; [] when none, the option is off, or the scan did
    not finish (never act on a guess), and on any error (a gate fails open). `unfinished` gets a True in those two cases."""
    try:
        if not wanted():
            return []
        result = cached(project, ttl_s=ttl_s, budget_s=budget_s)
        if result['partial'] and unfinished is not None:
            unfinished.append(True)
        return [] if result['partial'] else result['entries']
    except Exception as err:
        if unfinished is not None:
            unfinished.append(True)
        util.hook_log('hook-errors.log', f'unshown: {type(err).__name__}: {err}')
        return []


# ---------------------------------------------------------------- texts

def age(epoch, now=None):
    return util.span((time.time() if now is None else now) - epoch)


def short(entry, limit=3):
    names = [os.path.basename(f['path']) for f in entry['files']]
    more = f' y {len(names) - limit} más' if len(names) > limit else ''
    return f'{entry["dir"]} ({", ".join(names[:limit])}{more})'


def settle_s():
    """A folder written to this recently is a result still being made: the signal waits (the gates do not)."""
    try:
        return max(0.0, float(os.environ.get('SUPERVISOR_UNSHOWN_SETTLE_S', 600)))
    except ValueError:
        return 600.0


def hold_line(entry, now=None):
    return (f'HOLD-UNSHOWN {entry["dir"]} {len(entry["files"])} fichero(s), el último de hace {age(entry["newest"], now)}: '
            f'el desarrollador no lo ha visto; no se cierra ni se archiva ninguna sesión del proyecto hasta enseñárselo')


def showing_howto():
    return ('Enséñaselo como pide la regla de resultados a la vista: SendUserFile con la página de revisión (o los '
            'vídeos, audios e imágenes) y abre esa página en su Chrome con `google-chrome --profile-directory=Default '
            '<página>`, una sola ventana con todo junto, y explícale en palabras llanas qué es, qué tiene que mirar y qué '
            'se espera de él. Si algo de esa lista no es para él (una salida intermedia, un borrador interno), exímelo con '
            '`~/.claude/scripts/supervisor-lock unshown --waive <ruta> --why "<motivo concreto>"`.')


def stop_block(owner, local):
    """Stop-hook reason while the project has deliverables nobody has shown; at most once per 10 min per lock."""
    if not wanted():
        return ''
    stamp = os.path.join(state_dir(), (owner.get('key') or 'lock') + '.blocked')
    if time.time() - util.file_mtime(stamp) < 600:
        return ''
    entries = blocking(projects.project_of_lock(owner), budget_s=2.0, ttl_s=gate_ttl())
    if not entries:
        return ''
    os.makedirs(state_dir(), exist_ok=True)
    turn_budget.seal()
    open(stamp, 'w').close()
    listed = '; '.join(short(e) for e in entries[:3]) + (f'; y {len(entries) - 3} carpetas más' if len(entries) > 3 else '')
    return (f'Antes de terminar el turno: en {owner.get("project")} hay entregas que el desarrollador debe ver o juzgar y '
            f'nadie le ha enseñado: {listed}. Mientras tanto, `closable`, el vigilante y archive_session no ofrecen ni '
            f'dejan cerrar ninguna sesión del proyecto: lo que se archiva sin que lo vea se pierde de vista. '
            f'{showing_howto()} `~/.claude/scripts/supervisor-lock unshown` lista lo que falta.')


def deny_reason(project_name, entries, tool):
    verb = 'archivar' if tool.endswith('archive_session') else 'vaciar'
    listed = '; '.join(short(e) for e in entries[:3]) + (f'; y {len(entries) - 3} carpetas más' if len(entries) > 3 else '')
    return (f'No se puede {verb} una sesión de {project_name}: hay entregas que el desarrollador debe ver o juzgar y '
            f'nadie le ha enseñado: {listed}. Cerrar sesiones antes de eso hace que lo hecho se pierda de vista. '
            f'{showing_howto()}')


# ---------------------------------------------------------------- the PreToolUse gate

GATED_TOOLS = ('mcp__ccd_session_mgmt__archive_session', 'mcp__ccd_session_mgmt__clear_session')


def target_cwd(payload):
    """The folder of the session the tool acts on: its app record's, or the caller's for `self`."""
    from . import census
    tool_input = payload.get('tool_input') if isinstance(payload.get('tool_input'), dict) else {}
    target = tool_input.get('session_id')
    if isinstance(target, str) and target.startswith('local_'):
        pattern = os.path.join(os.path.dirname(census.app_glob()), glob.escape(target) + '.json')
        for rec in census.read_json_files(pattern):
            if isinstance(rec.get('cwd'), str) and rec['cwd']:
                return rec['cwd']
    return payload.get('cwd') if isinstance(payload.get('cwd'), str) else None


def gate_decide(payload):
    """Deny json for archive_session / clear_session on a session of a project with deliverables nobody has shown, else
    ''. Fails open: a missing folder, a scan over its budget or any error allows the call. A session clearing itself
    (`clear_session` on `self`) passes here: it is not a closing. It is not harmless either, because the clear empties the
    conversation the developer reads, so a supervisor clearing itself answers to `recycle_unseen.gate_decide`, which runs
    before this one."""
    try:
        if not wanted():
            return ''
        tool = str(payload.get('tool_name') or '')
        tool_input = payload.get('tool_input') if isinstance(payload.get('tool_input'), dict) else {}
        if tool not in GATED_TOOLS or (tool.endswith('clear_session') and tool_input.get('session_id') in (None, '', 'self')):
            return ''
        cwd = target_cwd(payload)
        if not cwd or not os.path.isdir(cwd):
            return ''
        try:
            project = projects.resolve(cwd)
        except SystemExit:
            return ''
        entries = blocking(project, budget_s=2.5, ttl_s=gate_ttl())
        if not entries:
            return ''
        reason = deny_reason(project['name'], entries, tool)
        return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                  'permissionDecisionReason': reason}})
    except Exception as err:
        util.hook_log('hook-errors.log', f'unshown gate: {type(err).__name__}: {err}')
        return ''


# ---------------------------------------------------------------- the command

def cmd_unshown(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None))
    if args.waive:
        try:
            path = add_waiver(project, args.waive, args.why, args.session)
        except ValueError as err:
            util.die(f'unshown: {err}', 2)
        print(f'WAIVED {path}: {" ".join(args.why.split())}')
        return 0
    result = compute(project, budget_s=args.budget or None)
    entries = result['entries']
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if entries else 0
    if not result['enabled']:
        print('unshown: apagado (`unshown.enabled` de la pieza supervision)')
        return 0
    now = time.time()
    for entry in entries:
        files = ', '.join(os.path.basename(f['path']) for f in entry['files'][:6])
        more = f' y {len(entry["files"]) - 6} más' if len(entry['files']) > 6 else ''
        print(f'POR VER {entry["dir"]} — {len(entry["files"])} fichero(s), el último de hace {age(entry["newest"], now)}: '
              f'{files}{more}')
    for w in result['waived']:
        print(f'EXENTA {w["path"]} — {w.get("why")} ({str(w.get("date") or "")[:16]})')
    if result['partial']:
        print('unshown: lectura incompleta (se acabó el tiempo); vuelve a ejecutarlo, sigue donde lo dejó')
    count = sum(len(e['files']) for e in entries)
    if entries:
        print(f'unshown: {len(entries)} entrega(s) por ver ({count} ficheros) en las últimas {result["window_h"]:g} h; '
              f'{len(result["waived"])} exenta(s). Enséñalas (SendUserFile y su Chrome) o exímelas con --waive.')
        return 1
    print(f'unshown: nada por ver en las últimas {result["window_h"]:g} h '
          f'({result["candidates"]} entrega(s) mirada(s), {len(result["waived"])} exenta(s))')
    return 0


def peek(project, max_age_s=900):
    """The entries the watcher last found (its result is kept for the gates), without scanning anything: `status` and the
    reports must stay fast. [] when nothing is kept, it is older than `max_age_s`, was partial or the option is off."""
    try:
        stored = util.read_json(result_path(project), {})
        if not wanted() or not isinstance(stored, dict) or time.time() - (util.num(stored.get('at')) or 0) > max_age_s:
            return []
        entries = stored['result']['entries']
        return entries if isinstance(entries, list) else []
    except (KeyError, TypeError, OSError):
        return []


def status_line(project):
    """The one `status` line, or '' when there is nothing to say."""
    entries = peek(project)
    if not entries:
        return ''
    return (f'UNSHOWN {len(entries)} entrega(s) por enseñar al desarrollador ({sum(len(e["files"]) for e in entries)} '
            f'ficheros): no se cierra ninguna sesión hasta entonces; `supervisor-lock unshown` las lista')
