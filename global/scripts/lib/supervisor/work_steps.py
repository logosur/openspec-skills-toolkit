"""The steps of an OpenSpec change (prepara-tarea, repasa-spec, run-spec), read from disk.

A step is done when the files it writes exist and say so; what a session says of itself is never read. Nothing here
knows about sessions, roles or locks: `work_role` asks and decides. A file that cannot be read counts as missing, and a
git that cannot answer as «no new change», so a broken repository never invents a demand.
"""
import glob
import os
import re

PREPARE, REVIEW, RUN = 'prepara-tarea', 'repasa-spec', 'run-spec'
STEPS = (PREPARE, REVIEW, RUN)
READY_LINE = 'Verdict: **READY TO APPLY**'
INTEGRATION = ('refs/remotes/origin/HEAD', 'refs/heads/main', 'refs/remotes/origin/main', 'refs/heads/master',
               'refs/remotes/origin/master', 'refs/heads/develop', 'refs/remotes/origin/develop')
CHANGES = os.path.join('openspec', 'changes')
MAX_BYTES = 1 << 20

_OPEN = re.compile(r'^\s*[-*]\s+\[ \]', re.M)
_BOX = re.compile(r'^\s*[-*]\s+\[[ xX]\]', re.M)
_PENDING = re.compile(r'^[\s>*_`]*Gaps pending \(mejora \+ apply\):\s*[*_`]*\s*\d+', re.M)
_NO = r'(?:NOT|NO|NOT YET|A[UÚ]N NO|TODAV[IÍ]A NO)\s+(?:YET\s+)?'
_VERDICT = re.compile(
    rf'\b(?P<no>{_NO}(?:READY|APPLIED|APLICAD[OA])\b|NEEDS HYDRATION|BLOCKED|UNSAFE TO APPLY)'
    r'|\b(?P<yes>READY[ -]TO[ -]APPLY|APPLIED|APLICAD[OA])\b')
_SAID = re.compile(r'^[\s>|*_`-]*(?:verdict|veredicto)\b[\s:|*_`]*(\S.*)$', re.I)
_SAID_WORD = re.compile(
    rf'\b(?P<no>{_NO}(?:READY|LIST[OA]|APPLIED|APLICAD[OA]|APPLY)\b|NEEDS HYDRATION|BLOCKED|BLOQUEAD[OA]|UNSAFE|PENDING'
    r'|PENDIENTE)|\b(?P<yes>READY|LIST[OA] PARA APLICAR|APPLIED|APLICAD[OA]|APPLY COMPLETE)\b', re.I)
_RUN_DONE = re.compile(r'READY TO DEPLOY|DEPLOYED')
_RUN_OTHER = re.compile(r'RUNNING|BLOCKED|NO PROGRESS|NOT DEPLOYED|NOT READY')


def read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read(MAX_BYTES)
    except (OSError, ValueError):
        return ''


def git(top, *args, ok=(0,), codes=None):
    """The output of a git command, or None when it fails. `codes` takes the exit code of a command that ran."""
    import subprocess       # here, because a hook that runs for every call loads this module
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env['GIT_OPTIONAL_LOCKS'] = '0'
    try:
        done = subprocess.run(['git', '-C', top, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, timeout=5, env=env)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if codes is not None:
        codes.append(done.returncode)
    return done.stdout.decode('utf-8', 'surrogateescape') if done.returncode in ok else None


# ---------------------------------------------------------------------------------------------- where a file belongs

def existing(path):
    """The nearest folder above `path` that exists, resolved."""
    folder = os.path.dirname(os.path.abspath(path))
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    return os.path.realpath(folder)


def real(path):
    """`path` with its folder resolved; the last part stays, so writing over a link is judged where the link is."""
    path = os.path.abspath(path)
    folder = existing(path)
    head = os.path.dirname(path)
    rest = []
    while not os.path.isdir(head) and os.path.dirname(head) != head:
        rest.insert(0, os.path.basename(head))
        head = os.path.dirname(head)
    return os.path.join(folder, *rest, os.path.basename(path))


def checkout_of(path):
    """(top, linked worktree?) of the git checkout that holds `path`, or None."""
    folder = path if os.path.isdir(path) else existing(path)
    folder = os.path.realpath(folder)
    while True:
        mark = os.path.join(folder, '.git')
        if os.path.isdir(mark):
            return folder, False
        if os.path.isfile(mark):
            return folder, os.path.isfile(os.path.join(git_dir(folder), 'commondir'))
        if os.path.dirname(folder) == folder:
            return None
        folder = os.path.dirname(folder)


def git_dir(top):
    mark = os.path.join(top, '.git')
    if os.path.isdir(mark):
        return mark
    text = read(mark).strip()
    return os.path.normpath(os.path.join(top, text[len('gitdir:'):].strip())) if text.startswith('gitdir:') else mark


def branch(top):
    """The branch of a checkout, from its HEAD file; '' when detached or unreadable."""
    head = read(os.path.join(git_dir(top), 'HEAD')).strip()
    prefix = 'ref: refs/heads/'
    return head[len(prefix):] if head.startswith(prefix) else ''


def change_of(path):
    """(tree, slug) when `path` is under `<tree>/openspec/changes/`; slug is '' for the folder itself or the archive."""
    parts = path.split(os.sep)
    for i in range(len(parts) - 1, 0, -1):
        if parts[i] == 'changes' and parts[i - 1] == 'openspec':
            slug = parts[i + 1] if len(parts) > i + 1 else ''
            return os.sep.join(parts[:i - 1]) or os.sep, '' if slug == 'archive' else slug
    return None


def tree_of(path, top):
    """The nearest folder with an `openspec/` from `path` up to `top`, or None."""
    folder = path if os.path.isdir(path) else existing(path)
    while folder == top or folder.startswith(top.rstrip(os.sep) + os.sep):
        if os.path.isdir(os.path.join(folder, 'openspec')):
            return folder
        if folder == top:
            break
        folder = os.path.dirname(folder)
    return None


# ------------------------------------------------------------------------------------------------------------ changes

def changes(tree):
    """The names of the changes in progress of a tree."""
    base = os.path.join(tree, CHANGES)
    try:
        return sorted(name for name in os.listdir(base)
                      if name != 'archive' and not name.startswith('.') and os.path.isdir(os.path.join(base, name)))
    except OSError:
        return []


def find(tree, slug):
    """(folder of a change, archived?), or None. The newest one when it was archived more than once."""
    if not slug or os.sep in slug or slug in ('.', '..', 'archive'):
        return None
    folder = os.path.join(tree, CHANGES, slug)
    if os.path.isdir(folder):
        return folder, False
    name = re.compile(r'\d{4}-\d{2}-\d{2}-' + re.escape(slug))
    old = [path for path in glob.glob(os.path.join(glob.escape(os.path.join(tree, CHANGES, 'archive')), '*'))
           if name.fullmatch(os.path.basename(path)) or os.path.basename(path) == slug]
    return (max(old), True) if old else None


def open_tasks(folder):
    """How many tasks are not ticked, those that can only be seen in production aside."""
    text = read(os.path.join(folder, 'tasks.md'))
    return sum('[prod-verify]' not in line for line in text.split('\n') if _OPEN.match(line))


def finished(tree, slug):
    """A change is finished once archived, or when it has tasks and none is open."""
    found = find(tree, slug)
    if not found:
        return False
    folder, archived = found
    return archived or bool(_BOX.search(read(os.path.join(folder, 'tasks.md')))) and not open_tasks(folder)


def bases(top):
    """The merge bases of HEAD with every integration branch the repository has."""
    listed = git(top, 'for-each-ref', '--format=%(refname) %(objectname)', *INTEGRATION)
    tips = {line.split()[1] for line in (listed or '').splitlines() if len(line.split()) == 2}
    if not tips:        # neither name exists: the branch of the main checkout stands for them
        common = git(top, 'rev-parse', '--path-format=absolute', '--git-common-dir')
        tip = git(top, '--git-dir', common.strip(), 'rev-parse', '--verify', '-q', 'HEAD') if common else None
        tips = {tip.strip()} if tip else set()
    out = set()
    for tip in tips:
        base = git(top, 'merge-base', 'HEAD', tip)
        if base:
            out.add(base.strip())
    return sorted(out)


def new_changes(tree, top):
    """The changes of a linked worktree that no merge base with an integration branch has."""
    names = changes(tree)
    found = bases(top) if names else []
    if not found:
        return []
    prefix = os.path.relpath(os.path.join(tree, CHANGES), top)
    known = set()
    for base in found:
        listed = git(top, 'ls-tree', '-z', '--name-only', base, prefix + '/')
        if listed is None:
            return []
        known.update(os.path.basename(name) for name in listed.split('\0') if name)
    return [name for name in names if name not in known]


# -------------------------------------------------------------------------------------------------------------- steps

def has_text(text):
    """True when a Markdown text says something besides headings, comments, rules and the header row of a table."""
    lines = [line.strip() for line in re.sub(r'<!--.*?-->', '', text, flags=re.S).split('\n')]
    rule = re.compile(r'[|:\-\s*_=]+|```\w*|~~~\w*')
    for i, line in enumerate(lines):
        if not line or line.startswith('#') or rule.fullmatch(line):
            continue
        after = lines[i + 1] if i + 1 < len(lines) else ''
        if line.startswith('|') and '-' in after and after.startswith('|') and rule.fullmatch(after):
            continue
        return True
    return False


def verdict(text):
    """'yes', 'no' or '' (no verdict): the first one after the title, because a title always says ready.

    Outside a «Verdict:» line only the words in capitals count: prose says «sin código aplicado» too.
    """
    lines = text.lstrip('\ufeff\n ').split('\n')
    if lines and lines[0].startswith('#'):
        lines = lines[1:]
    for line in lines:
        said = _SAID.match(line)
        found = _SAID_WORD.search(said.group(1)) if said else _VERDICT.search(line)
        if found:
            return 'no' if found.group('no') else 'yes'
    return ''


def run_verdict(text):
    """The value of the verdict row of a RUN-LOOP.md, or '' when it has none or still lists every possible one."""
    for line in text.split('\n'):
        cells = [cell.strip() for cell in re.split(r'(?<!\\)\|', line)]
        if len(cells) >= 3 and cells[1].strip('*`').lower() == 'verdict':
            value = '|'.join(cells[2:]).strip('| ')
            return '' if '\\|' in value else value.replace('`', '').replace('*', '').strip()
    return ''


def _prepare(folder):
    missing = [name for name in ('proposal.md', 'tasks.md') if not os.path.isfile(os.path.join(folder, name))]
    if not glob.glob(os.path.join(glob.escape(folder), 'specs', '**', 'spec.md'), recursive=True):
        missing.append('specs/**/spec.md')
    verify = has_text(read(os.path.join(folder, 'VERIFY.md')))
    if not verify:
        missing.append('VERIFY.md con contenido')
    return {'name': PREPARE, 'done': not missing, 'blocks': not verify, 'missing': missing}


def _review(folder, new):
    missing, gaps = [], bool(_PENDING.search(read(os.path.join(folder, 'GAPS.md'))))
    if not gaps:
        missing.append('GAPS.md con su línea «Gaps pending (mejora + apply): N»')
    said = verdict(read(os.path.join(folder, 'READY-TO-APPLY.md')))
    if said != 'yes':
        missing.append(f'READY-TO-APPLY.md con la línea «{READY_LINE}»' + (' (ahora dice que no)' if said else ''))
    return {'name': REVIEW, 'done': not missing, 'blocks': said != 'yes' or bool(new and not gaps), 'missing': missing}


def _run(folder):
    said = run_verdict(read(os.path.join(folder, 'RUN-LOOP.md')))
    done = bool(_RUN_DONE.match(said)) and not _RUN_OTHER.search(said.split('(')[0])
    return {'name': RUN, 'done': done, 'blocks': False,
            'missing': [] if done else ['RUN-LOOP.md con veredicto READY TO DEPLOY o DEPLOYED'
                                        + (f' (ahora: {said[:60]})' if said else '')]}


def steps(folder, new=False):
    """The three steps of a change: name, done, whether it blocks a change to the product, and what is missing."""
    return [_prepare(folder), _review(folder, new), _run(folder)]


def missing(found):
    return [step['name'] for step in found if not step['done']]


def blocking(found):
    return [step for step in found if step['blocks']]
