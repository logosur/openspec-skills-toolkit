"""What the root of a project may not do itself, and the count of what is doubtful (supervision-hierarchy, H2, H37 to H39, H43).

The root audits, directs and archives; who carries a mission does the work. So in the root's session a call that certainly
changes, merges, publishes or installs something is denied, and one that only may do it is counted. `carriers.who` says who
calls; a command never can.

  gate(payload)       what the hook supervised-skills-gate prints for a PreToolUse, or ''
  begin(payload)      note a call that went ahead: `root_effects` finds afterwards, by what changed, what no list here foresees
  judge(event, caller, settings)   Verdict(action, cls, sign): `pass`, `count` or `deny`, before the mode is applied
  mode(settings, now)              `count` or `deny`. The only reader of `root_executes`. In `count` a certain case passes and
                                   is recorded as a denial that would have been; during an episode of the reserve mode too
  report(key, since), report_text  how many calls of each class were counted and denied in a period
  round_line(key, settings, since) the line of the round: the mode, the count, or that the control is not working
  unknown_callers(key, since)      calls whose caller could not be known. It raises when the log cannot be read

Certain means read in a command that runs, never in a text that mentions one. Only the proven root is stopped: its session, and no
agent in the event. Any other call passes; when nobody knows its mission it is counted (`unknown`). Who carries a mission has its
rules too: its worktree, its steps and the commands of `mission`. Only who may run those commands does not depend on the mode:
`count` denies nothing else.

The log, <supervisor home>/root-gate/<key>.jsonl, has the time, the class, the first word and a sign of each call; never the
command, which only `root_effects` keeps, cut and without secrets. An error here lets the call through, and is logged and told in the next round.
"""
import functools
import json
import os
import re
import time
import traceback
from collections import Counter, namedtuple

from . import carriers, child_skills, root_routes, util, work_role, work_steps

Verdict = namedtuple('Verdict', 'action cls sign', defaults=('pass', '', ''))
PASS, COUNT, DENY, WOULD_DENY, ERROR = 'pass', 'count', 'deny', 'would-deny', 'error'
COMMAND = '~/.claude/scripts/supervisor-lock'
FILE_TOOLS = {'Write': 'file_path', 'Edit': 'file_path', 'MultiEdit': 'file_path', 'NotebookEdit': 'notebook_path'}
SHELL_TOOLS = ('Bash', 'Monitor')
WRITE_DIRS = '`.claude/toolkit-override/supervision.json`: {"root_write_dirs": ["~/notas/mi-proyecto"]}, con todo lo que cuelga de ella'
OPENER = '__start_session'
MAX_SCRIPTS, MAX_SCRIPT_DEPTH, MAX_PATHS = 12, 4, 500
MAX_LOG = 2 << 20
SEEN = {}       # of the last call that was let through: key, lock, caller and call, for `root_effects`

WHAT = {'write': 'escribir fuera de la carpeta de supervisión', 'merge': 'integrar', 'main': 'mover la rama principal',
        'push': 'subir a la rama principal o subir etiquetas', 'pr-merge': 'integrar un pull request',
        'workflow': 'lanzar un workflow', 'release': 'publicar una versión', 'deploy': 'desplegar', 'install': 'instalar',
        'heavy': 'lanzar trabajos pesados (suites, e2e, navegador) en los huecos de esta máquina',
        'launch': 'lanzar a otro agente sin decir qué misión lleva'}

DEVICES = re.compile(r'/dev/(?!shm/|sd|nvme|mapper/)')
INTERPRETERS = re.compile(r'(?:python|pypy)[\d.]*|node|nodejs|perl|ruby|php[\d.]*|bun|deno|tsx|ts-node')
TAKES_VALUE = {'-W', '-X', '-r', '--require', '--import', '-I', '-d', '-M', '--loader', '-C', '-f', '--file', '-j', '--directory'}
SHELLS = ('bash', 'sh', 'zsh', 'dash', 'ash', 'ksh')
DEPLOYS = re.compile(r'(?:.+-)?deploy(?:\.sh)?')
TARGETS = re.compile(r'(?:deploy|release|publish|prod-)')
LOOKS = re.compile(r'(?:deploy|release|publish)[:_-](?:smoke|check|verify|status|dry-?run|logs?|plan|diff)')   # it looks at one
SUITES = {'pytest', 'py.test', 'phpunit', 'jest', 'vitest', 'playwright', 'maestro', 'paratest', 'pest', 'tox', 'nox', 'ctest',
          'unittest'}
BROWSERS = {'playwright', 'maestro'}
TEST_FILE = re.compile(r'\.(?:py|php|[cm]?[jt]sx?)(?:::.*)?$')
SUITE_TARGET = re.compile(r'(?:test|ci$|smoke|e2e|check)')
MANAGERS = ('npm', 'pnpm', 'yarn', 'bun', 'composer')
STORE_UPLOADS = re.compile(r'(?:supply|deliver|pilot|upload_to_\w+|submit|beta|deploy\w*|release\w*|publish\w*)')
# what the text of a program in another language shows. It is a sign, never a reason: most of them only mention it
SIGNS = (('push', re.compile(r'git\W{1,6}push')), ('merge', re.compile(r'(?:git|pr)\W{1,6}merge')),
         ('workflow', re.compile(r'workflow\W{1,6}run|actions-launch')), ('release', re.compile(r'release\W{1,6}create')),
         ('deploy', re.compile(r'\bdeploy')),
         ('write', re.compile(r"""open\([^)\n]*,\s*(?:mode=)?['"][rb]*[wax+]|write_text|write_bytes|writeFile|appendFile"""
                              r"""|file_put_contents|File\.write|os\.(?:remove|unlink|rename|replace)|shutil\.""")))
GIT_KNOWN = set('''add am annotate apply archive bisect blame branch bundle cat-file check-attr check-ignore checkout cherry
cherry-pick clean clone commit config count-objects describe diff diff-files diff-index diff-tree fetch for-each-ref format-patch
fsck gc grep hash-object help init log ls-files ls-remote ls-tree merge merge-base merge-tree mv name-rev notes prune pull push
range-diff rebase reflog remote repack replace rerere reset restore rev-list rev-parse revert rm shortlog show show-branch
show-ref sparse-checkout stash status submodule switch symbolic-ref tag update-index update-ref var verify-commit version
worktree write-tree'''.split())


# --------------------------------------------------------------------------------------------------------------- the mode

def mode(settings, now=None, cwd=None):
    """`deny`, or `count` when the project says so or is under an episode of the reserve mode."""
    from . import providers
    if settings.root_executes(cwd) != DENY:
        return COUNT
    return COUNT if providers.fallback_of(now, project=cwd) else DENY


# ---------------------------------------------------------------------------------------------------------------- the log

def log_path(key):
    return os.path.join(util.home(), 'root-gate', re.sub(r'[^\w.-]', '_', str(key)) + '.jsonl')


def record(key, verdict, word='', now=None, action=None):
    """One line of the log. `word`: the first word of the command, or the tool."""
    path = log_path(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if (os.path.getsize(path) if os.path.exists(path) else 0) > MAX_LOG:
        os.replace(path, path + '.1')
    line = {'at': round(time.time() if now is None else now, 3), 'action': action or verdict.action, 'cls': verdict.cls,
            'word': util.clip(word, 40), 'sign': util.clip(verdict.sign, 40)}
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (json.dumps(line, ensure_ascii=False) + '\n').encode())      # one write, so two hooks do not mix
    finally:
        os.close(fd)


def entries(key, since=0, until=None):
    """The lines of the log in a period. ValueError or OSError when it cannot be read: «nothing happened» is another answer."""
    out, path = [], log_path(key)
    for name in (path + '.1', path):
        try:
            with open(name, encoding='utf-8', errors='replace') as fh:
                lines = fh.read().splitlines()
        except FileNotFoundError:
            continue
        bad = 0
        for line in lines:
            try:
                one = json.loads(line)
                at = float(one['at'])
            except (ValueError, TypeError, KeyError):
                bad += 1
                continue
            if at < since:
                bad = 0                                 # a broken line before this one is older than the period
            elif until is None or at < until:
                out.append(one)
        if bad:
            raise ValueError(f'{bad} lines of {name} cannot be read')
    return out


def unknown_callers(key, since):
    """How many calls since that moment came from a caller that could not be identified (H39)."""
    return sum(1 for one in entries(key, since) if one.get('cls') == carriers.UNKNOWN)


def report(key, since=0, until=None):
    """{action: Counter of classes} of a period."""
    out = {name: Counter() for name in (COUNT, WOULD_DENY, DENY, ERROR)}
    for one in entries(key, since, until):
        out.setdefault(one.get('action'), Counter())[one.get('cls') or '-'] += 1
    return out


def _classes(counter):
    return ', '.join(f'{name} {count}' for name, count in counter.most_common()) or 'ninguna'


def report_text(key, since=0, until=None):
    """What `supervisor-lock root-gate --report` prints: one line for each class and action, with its commonest sign."""
    found = entries(key, since, until)
    rows = Counter((one.get('action'), one.get('cls') or '-') for one in found)
    if not rows:
        return 'Nada contado ni negado en ese periodo.'
    out = []
    for (action, cls), count in sorted(rows.items(), key=lambda row: (row[0][0] or '', -row[1])):
        signs = Counter(one.get('sign') or one.get('word') for one in found if (one.get('action'), one.get('cls') or '-') == (action, cls))
        out.append(f'{action} {cls}: {count} ({", ".join(f"{name or chr(45)} {n}" for name, n in signs.most_common(3))})')
    return '\n'.join(out)


def round_line(key, settings, since, now=None, cwd=None):
    """What the round of the root says of this control (H38)."""
    try:
        found = report(key, since)
    except (OSError, ValueError) as exc:
        return f'El control de la supervisora no se puede leer ({util.clip(exc, 100)}): no se sabe qué ha pasado en esta ronda.'
    broken = sum(found[ERROR].values())
    line = (f'Control de la supervisora en `{mode(settings, now, cwd)}`: contadas {_classes(found[COUNT])}; se habrían negado '
            f'{_classes(found[WOULD_DENY])}; negadas {_classes(found[DENY])}.')
    if broken:
        line = f'El control de la supervisora no funciona: {broken} errores en hook-errors.log, y esas llamadas pasaron. ' + line
    return line + _effects(key, since, cwd, now)


def _effects(key, since, checkout, now):
    from . import root_effects
    try:
        if checkout:
            root_effects.look(key, checkout, now, every=60)         # the watcher may have just looked
        return root_effects.round_text(key, since, checkout)
    except Exception:           # pylint: disable=broad-except  # what could not be looked at is not «nothing happened»
        util.hook_log('hook-errors.log', f'root-effects\n{traceback.format_exc().rstrip()}')
        return ' Lo que cambió por su efecto no se ha podido mirar.'


def cmd_root_gate(args):
    """The mode, and with --report what was counted and denied by class in a period (H37)."""
    from . import projects, root_effects, settings
    project = projects.resolve(args.dir)
    print(f'root_executes: {mode(settings, cwd=project["checkout"])}')
    if args.report:
        try:
            print(report_text(project['key'], time.time() - args.hours * 3600))
            effects = root_effects.report_text(project['key'], time.time() - args.hours * 3600)
            if effects:
                print(effects)
        except (OSError, ValueError) as exc:
            print(f'The count cannot be read: {exc}')
            return 5
    return 0


# ------------------------------------------------------------------------------------------------------- one call, judged

class _Call:
    """What one call of a session does, read once."""

    def __init__(self, event, session, lock, settings):
        self.event, self.session, self.lock, self.settings = event, session, lock, settings
        self.checkout = os.path.realpath(lock.get('checkout') or '/')
        self.cwd, given = event.get('cwd'), event.get('tool_input')
        self.given = given if isinstance(given, dict) else {}
        self.tool = event.get('tool_name') if isinstance(event.get('tool_name'), str) else ''
        self.found, self.paths, self.word = None, [], self.tool
        self.branches, self.tags, self._mains = {}, set(), {}
        self.scripts = 0
        if self.tool in FILE_TOOLS:
            path = self.given.get(FILE_TOOLS[self.tool])
            if isinstance(path, str) and path.strip():
                self.paths = [os.path.normpath(os.path.join(self.cwd or '/', os.path.expanduser(path)))]
        elif self.tool in SHELL_TOOLS or child_skills.TERMINAL_TOOL.fullmatch(self.tool):
            from . import shell_writes
            self.found = shell_writes.of_event(event)
            self.paths = self.found.paths[:MAX_PATHS]
            self.word = next((run.prog for run in self.found.runs if run.prog != 'cd'), '')

    # ---------------------------------------------------------------------------------------------------- where it writes

    @functools.cached_property
    def allowed(self):
        """(the folders where the root may write, those of the temporary files of the machine)."""
        transcript = self.event.get('transcript_path')
        slug = re.sub(r'[^A-Za-z0-9-]', '-', self.checkout)
        own = [util.home(), os.path.join(self.checkout, '.claude', 'context', 'supervisor'),
               os.path.join(carriers.projects_dir(), slug, 'memory'),
               os.path.join(os.path.dirname(transcript), 'memory') if isinstance(transcript, str) and transcript else '',
               *self.settings.root_write_dirs(self.checkout)]
        temp = [one for one in (os.environ.get('CLAUDE_CODE_TMPDIR') or '', os.environ.get('TMPDIR') or '', '/tmp') if one]
        return [os.path.realpath(one) for one in own if one], [os.path.realpath(one) for one in temp]

    @functools.cached_property
    def deploys(self):
        return [command.split() for command in self.settings.deploy_commands(self.checkout)]

    def outside(self, paths):
        """The first of these files that is not in a folder of the root, or None. Through a link, where it ends. A temporary file is
        no product, but a worktree of the project is the project also there."""
        own, temp = self.allowed if paths else ([], [])
        for one in paths:
            real = os.path.realpath(one) if not DEVICES.match(one) else one
            if DEVICES.match(real) or any(work_role._inside(real, root) for root in own):
                continue
            if not any(work_role._inside(real, root) for root in temp) or work_role._inside(real, self.personal) \
                    or self._of_project(real):
                return one
        return None

    @property
    def _typed(self):
        given = (self.event.get('tool_input') or {}).get('command')
        return given if isinstance(given, str) else ''

    @functools.cached_property
    def personal(self):
        return os.path.realpath(os.path.expanduser('~'))

    def _of_project(self, path):
        place = work_role.place_of(path, [self.lock])
        return bool(place and work_role.is_product(place))

    # ------------------------------------------------------------------------------------------------- what it executes

    def verdicts(self):
        """Every Verdict of this call as the root's, the denials first."""
        out = []
        out_of = self.outside(self.paths)
        if out_of:
            out.append(Verdict(DENY, 'write', os.path.splitext(out_of)[1] or 'file'))
        if self.found is not None:
            out += self._of_text(self.found, 0, set())
        return sorted(dict.fromkeys(out), key=lambda one: (one.action != DENY, one.cls == 'heavy'))     # what it ran says more

    def _of_text(self, found, depth, seen):
        out, read = [Verdict(COUNT, 'unparsed', ','.join(found.unread))] if found.unread else [], set()
        for run in found.runs:
            out.append(self._run(run, found, depth, seen, read))
        for path, folder in found.scripts:
            if path not in read:
                out.append(self._script(path, folder, found, depth, seen))
        return [one for one in out if one]

    def _script(self, path, folder, found, depth, seen, given=True, args=None):
        """A shell file by the commands it runs; `script` when none of them is certain or it cannot be read."""
        from . import shell_writes
        if _installed(path):
            return None
        this = (path, folder, None if args is None else tuple(args))
        if this in seen or depth >= MAX_SCRIPT_DEPTH or self.scripts >= MAX_SCRIPTS:
            return Verdict(COUNT, 'script', 'nested')
        self.scripts += 1
        text = found.written.get(path)
        inside = shell_writes.of_script(path, folder, given, text, args)
        if inside is None:
            read = text or shell_writes.text_of(path)
            return Verdict(COUNT, 'script', _sign(read) if read is not None else 'unread')
        inside.written = {**found.written, **inside.written}
        known = self._of_text(inside, depth + 1, seen | {this})
        out_of = self.outside(inside.paths[:MAX_PATHS])
        if out_of:
            known.append(Verdict(DENY, 'write', os.path.splitext(out_of)[1] or 'file'))
        # what this same command changed in it without saying how cannot be known
        changed = 'changed' if text is None and path in found.paths else ''
        return next((one for one in known if one.action == DENY), None) \
            or Verdict(COUNT, 'script', changed or next((one.cls for one in known), ''))

    def _run(self, run, found, depth, seen, read):
        """The Verdict of one command, or None."""
        name, args, path, inline = _program(run)
        if inline is not None:
            return Verdict(COUNT, 'inline', _sign(inline))
        if name in ('ddev', 'npx', 'bunx') and args:          # what they run
            rest = args[1:] if args[0] == 'exec' else args
            rest = rest[next((i for i, one in enumerate(rest) if not (one or '').startswith('-')), len(rest)):]
            if rest and rest[0]:
                return self._run(run._replace(prog=os.path.basename(rest[0]), args=rest[1:], path=rest[0], text=''), found, depth,
                                 seen, read)
        said = self._git(args, run.folder, depth) if name == 'git' else self._named(name, args, path or run.path) \
            or self._route(name, args, run, found, depth, seen)
        if said and said.cls == 'suite' and name != 'cloud-tests':
            said = self._suite(name, args, run, said)
        whole, shell = (None, None) if said else _file_of(run, path)
        if not whole:
            return said
        if shell:
            read.add(whole)
        return self._script(whole, run.folder, found, depth, seen, shell, args)

    def _route(self, name, args, run, found, depth, seen):
        """What is not known by its name alone: a request to the API of the repository, another agent, a recipe, a shell text that
        waits for its hour."""
        if name in root_routes.SENDERS:
            said = root_routes.request(name, args, run.text)
        elif name in ('at', 'batch') and not any(re.match(r'-[lrcd]', one or '') for one in args):
            named = [args[i + 1] for i, one in enumerate(args[:-1]) if one == '-f' and args[i + 1]]
            texts = [run.text, *root_routes.fed(self._typed, run.folder or self.cwd),
                     *(root_routes._read(os.path.join(run.folder or self.cwd, one)) for one in named)]
            text = '\n'.join(filter(None, texts))
            return self._inside(name, run.folder, text, found, depth, seen) if text else Verdict(COUNT, 'inline', name)
        elif name in ('make', 'gmake') and not {'-n', '--dry-run', '--just-print', '--help', '--version'} & set(args):
            read = root_routes.recipe(run.folder or self.cwd, args)
            return self._inside(*read, found, depth, seen) if read else None
        else:
            said = root_routes.launches(name, args, run.text, run.folder or self.cwd, work_role.repository_key(self.lock),
                                         self._typed)
        return Verdict(*said) if said else None

    def _inside(self, path, folder, text, found, depth, seen):
        """The strongest Verdict of a shell text that another program runs, or None."""
        from . import shell_writes
        this = (path, folder, text)
        if this in seen or depth >= MAX_SCRIPT_DEPTH:
            return None
        inside = shell_writes.of_script(path, folder, True, text)
        inside.written = {**found.written, **inside.written}
        known = self._of_text(inside, depth + 1, seen | {this})
        out_of = self.outside(inside.paths[:MAX_PATHS])
        if out_of:
            known.append(Verdict(DENY, 'write', os.path.splitext(out_of)[1] or 'file'))
        return min(known, key=lambda one: one.action != DENY, default=None)

    def _suite(self, name, args, run, said):
        """A test run: a heavy job when the rule of the machine calls it one (a whole suite, a browser), counted when it is light."""
        if {'--version', '--help', '-h', '--list', '--collect-only'} & set(args):
            return None
        if name not in BROWSERS and None not in args and 0 < sum(bool(TEST_FILE.search(one)) for one in args) <= 5 \
                and all(one.startswith('-') or TEST_FILE.search(one) for one in args):
            return said                     # a few files by their names: known without the classifier, which takes long to load
        import heavy_job_classifier         # scripts/lib: settings puts it on the path
        found = heavy_job_classifier.classify_process([name, *(one or '' for one in args)], run.folder or self.cwd)
        return Verdict(DENY, 'heavy', found[0]) if found else said

    def _named(self, name, args, path):
        """A command known by its name and its arguments, wherever it is."""
        words = [one for one in args if one and not one.startswith('-')]
        first, second = (words + ['', ''])[:2]
        if name == 'supervisor-lock':
            return Verdict(DENY, 'merge', 'integrate') if first == 'integrate' else None
        if name == 'heavy-job':
            own = args[:args.index('--')] if '--' in args else args
            return Verdict(DENY, 'heavy', first) if first in ('run', 'hold') and not {'-h', '--help'} & set(own) else None
        if name == 'actions-launch':
            # `--check` names the rehearsal it runs before launching, so alone it launches nothing but with a workflow it does
            quiet = {'--dry-run', '--help', '-h'} & set(args) or first in ('doctor', 'log') and args[0] == first \
                or '--check' in args and not any((one or '').startswith('--workflow') for one in args)
            return None if quiet else Verdict(DENY, 'workflow', name)
        if name == 'gh':
            return _gh(args)
        for want in self.deploys:
            if want and [os.path.basename(want[0]), *want[1:]] == [name, *args][:len(want)]:
                return Verdict(DENY, 'deploy', 'deploy_commands')
        if name in ('make', 'gmake', 'just'):
            targets = _targets(args)
            if any(TARGETS.match(one) for one in targets):
                looks = {'-n', '--dry-run', '--just-print'} & set(args) or not any(TARGETS.match(one) and not LOOKS.fullmatch(one)
                                                                               for one in targets)
                return Verdict(COUNT if looks else DENY, 'deploy', 'target')
            return Verdict(COUNT, 'suite', name) if any(SUITE_TARGET.match(one) for one in targets) else None
        if name in MANAGERS:
            return _manager(name, args, words)
        if DEPLOYS.fullmatch(name):
            return Verdict(DENY, 'deploy', 'name')
        if (name, first) in (('twine', 'upload'), ('cargo', 'publish'), ('gem', 'push'), ('poetry', 'publish'), ('uv', 'publish')):
            return Verdict(DENY, 'release', name)
        if name == 'docker' and ('push' in words[:2] or first == 'buildx' and '--push' in args):
            return Verdict(DENY, 'deploy', 'docker push')
        if name == 'docker-compose' or name == 'docker' and first == 'compose':
            takes = {'-f', '--file', '-p', '--project-name', '--profile', '--env-file', '--project-directory', '--ansi', '--progress', '--parallel'}
            does = [one for one in _after_options(args, takes) if one != 'compose'][:1]
            return Verdict(COUNT, 'stack', 'compose') if does and does[0] in ('up', 'down', 'restart', 'rm', 'stop') else None
        if name == 'fastlane' or name == 'stores' and first == 'fastlane':
            return Verdict(DENY, 'release', 'store') if any(STORE_UPLOADS.fullmatch(one) for one in words[:4]) else None
        if name == 'eas' and first == 'submit' or name in ('altool', 'xcrun') and {'--upload-app', '--upload-package'} & set(args) \
                or name in ('iTMSTransporter', 'xcrun') and 'upload' in words:
            return Verdict(DENY, 'release', 'store')
        if _installs(name, args, words):
            return Verdict(DENY, 'install', name)
        if name in SUITES or name == 'cloud-tests' and first == 'build' \
                or name in ('go', 'cargo', 'flutter', 'dart', 'dotnet') and first == 'test':
            return Verdict(COUNT, 'suite', name)
        if name in ('scp', 'sftp', 'ssh') or name == 'rsync' and any(re.match(r'(?:[\w.-]+@)?[\w.-]+:', one) for one in words):
            return Verdict(COUNT, 'copy', name)
        return None

    # ------------------------------------------------------------------------------------------------------------ git

    def _top(self, folder):
        found = work_steps.checkout_of(folder) if folder else None
        return found[0] if found else None

    def branch(self, folder):
        """The branch checked out in `folder` when this command gets there; '' when it is not known."""
        top = self._top(folder)
        return self.branches.get(top, work_steps.branch(top) if top else '')

    def mains(self, folder):
        """The names of the main branch of the repository of `folder`."""
        top = self._top(folder)
        if top not in self._mains:
            head = work_steps.read(os.path.join(work_role.common_dir(top), 'refs/remotes/origin/HEAD')).strip() if top else ''
            mark = 'ref: refs/remotes/origin/'
            self._mains[top] = {'main', 'master'} | ({head[len(mark):]} if head.startswith(mark) else set())
        return self._mains[top]

    def _git(self, args, folder, depth=0):
        if not args or args[0] is None:
            return Verdict(COUNT, 'unparsed', 'git') if args else None
        sub, args = args[0], args[1:]
        words = [one for one in args if one is None or not one.startswith('-')]
        on_main = self.branch(folder) in self.mains(folder)
        if sub == 'push':
            return self._push(args, folder)
        if sub in ('merge', 'rebase', 'cherry-pick'):
            return Verdict(COUNT if {'--abort', '--quit'} & set(args) else DENY, 'merge', sub)
        if sub == 'commit':
            return Verdict(COUNT, 'commit', 'commit') if '--dry-run' not in args else None
        if sub in ('checkout', 'switch'):
            return self._switch(sub, args, folder)
        if sub == 'tag':
            self.tags.update(one for one in words if one)
            return None
        if sub in ('pull', 'fetch'):
            return self._pull(sub, args, folder, on_main)
        if sub in ('branch', 'update-ref'):
            moves = sub == 'update-ref' or any(re.fullmatch(r'-[a-zA-Z]*[fmMdDC][a-zA-Z]*|--(?:force|move|delete|copy)', one or '')
                                               for one in args)
            if not moves or sub == 'branch' and {'--list', '-l', '--contains', '--merged'} & set(args):
                return None
            named = words[:1] if sub == 'update-ref' or {'-f', '--force'} & set(args) else words
            hit = any(one and (_short(one) in self.mains(folder) or one == 'HEAD' and on_main) for one in named)
            return Verdict(DENY if hit else COUNT, 'main' if hit else 'branch', sub)
        if sub == 'reset':
            keeps = not {'--hard', '--keep', '--merge', '--soft'} & set(args)
            target = [one for one in words if one not in (None, 'HEAD')] if '--' not in args else []
            if keeps and (len(target) != 1 or not re.fullmatch(r'HEAD[~^@].*|[0-9a-f]{7,40}|(?:origin|refs)/.+', target[0])):
                return None
            return Verdict(DENY if on_main else COUNT, 'main' if on_main else 'branch', sub)
        if sub in ('am', 'apply', 'revert'):
            if {'--check', '--stat', '--numstat', '--summary', '--abort', '--show-current-patch'} & set(args):
                return None
            return Verdict(DENY if on_main else COUNT, 'main' if on_main else 'branch', sub)
        if sub not in GIT_KNOWN and depth < MAX_SCRIPT_DEPTH:
            top = self._top(folder)
            value = (work_steps.git(top, 'config', '--get', f'alias.{sub}') or '').strip() if top else ''
            if value:
                from . import shell_writes
                walk = shell_writes._Walk(folder)
                walk.alias(value, args)
                return next(iter(sorted(self._of_text(walk.found, depth + 1, set()), key=lambda one: one.action != DENY)), None)
        return None

    def _switch(self, sub, args, folder):
        """Follow a change of branch, because what comes after it in the line is done there."""
        top, made = self._top(folder), None
        for flag in ('-b', '-B', '-c', '-C', '--create', '--force-create', '--orphan'):
            if flag in args[:-1]:
                made = args[args.index(flag) + 1]
                if flag in ('-B', '-C', '--force-create') and made in self.mains(folder):
                    return Verdict(DENY, 'main', sub)
        words = [one for one in args if one is None or not one.startswith('-')]
        target = made or (words[0] if len(words) == 1 and '--' not in args else None)
        if top and target and (made or self._is_branch(top, target)):
            self.branches[top] = target
        elif top and '--detach' in args:
            self.branches[top] = ''
        return None

    def _is_branch(self, top, name):
        return any(work_steps.git(top, 'rev-parse', '-q', '--verify', ref + name) is not None
                   for ref in ('refs/heads/', 'refs/remotes/origin/'))

    def _pull(self, sub, args, folder, on_main):
        words = _after_options(args, {'-o', '--depth', '--upload-pack', '-j', '--jobs', '-s', '--strategy', '-X', '--shallow-since'})
        refs = words[1:]
        if any(ref and ':' in ref and _short(ref.split(':', 1)[1]) in self.mains(folder) for ref in refs):
            return Verdict(DENY, 'main', sub)
        if sub == 'fetch':
            return None
        if None in words:
            return Verdict(COUNT, 'unparsed', sub)
        own = not refs or len(refs) == 1 and _short(refs[0]) == self.branch(folder)
        return Verdict(DENY if on_main and not own else COUNT, 'main' if on_main and not own else 'pull', sub)

    def _push(self, args, folder):
        """Denied when a branch it pushes is the main one, or a tag is; the references, or the branch checked out."""
        if {'-n', '--dry-run'} & set(args):
            return None
        if {'--tags', '--all', '--mirror', '--branches'} & set(args):
            return Verdict(DENY, 'push', 'tags' if '--tags' in args else 'all')
        words, mains = _after_options(args, {'-o', '--push-option', '--receive-pack', '--exec', '--repo'}), self.mains(folder)
        refs = words if any((one or '').startswith('--repo') for one in args) else words[1:]
        if not refs:
            if words[:1] == [None]:
                return Verdict(COUNT, 'unparsed', 'push')
            refs = self._default(folder)
        doubt, top, tagged = False, self._top(folder), False
        for ref in refs:
            if ref is None:
                doubt = True
                continue
            if ref == 'tag' or tagged:
                return Verdict(DENY, 'push', 'tag')
            source, colon, target = ref.lstrip('+').partition(':')
            target = target if colon and target else source if not colon else ''
            if target in ('HEAD', '@'):
                target = self.branch(folder)
            if not target and colon or '*' in target and not target.startswith('refs/tags') or _short(target) in mains:
                return Verdict(DENY, 'push', 'main')
            if target.startswith('refs/tags/') or target in self.tags or top and not target.startswith('refs/') and \
                    os.sep not in target and re.match(r'v?\d', target) and not self._is_branch(top, target):
                return Verdict(DENY, 'push', 'tag')
        return Verdict(COUNT, 'unparsed' if doubt else 'push', 'push')

    def _default(self, folder):
        """What a push without references sends: the branch checked out, or the one it follows when git is told so."""
        top, branch = self._top(folder), self.branch(folder)
        if top and branch and branch not in self.mains(folder):
            how = (work_steps.git(top, 'config', '--get', 'push.default') or '').strip()
            if how in ('upstream', 'tracking'):
                return [(work_steps.git(top, 'config', '--get', f'branch.{branch}.merge') or '').strip() or branch]
            if how == 'matching':
                return [':']
        return [branch] if branch else []


def _short(ref):
    return re.sub(r'^(?:refs/)?heads/', '', (ref or '').lstrip('+'))


def _after_options(args, takes):
    """The words of a command that are not options nor the value of one."""
    out, skip = [], False
    for i, one in enumerate(args):
        if skip:
            skip = False
        elif one == '--':
            return out + list(args[i + 1:])
        elif one in takes:
            skip = True
        elif one is None or not one.startswith('-'):
            out.append(one)
    return out


def _targets(args):
    return [one for one in _after_options(args, {'-C', '-f', '-j', '-o', '-W', '-I', '--directory', '--file', '--makefile'})
            if one and '=' not in one]


def _sign(text):
    return next((name for name, rx in SIGNS if rx.search(text or '')), '')


def _installed(path):
    """True for a command of the machine, which is judged by its name and never by its text."""
    return os.path.dirname(path) in (os.path.expanduser('~/.claude/scripts'), os.path.expanduser('~/.local/bin'))


def _of_system(path):
    return path.startswith(('/usr/', '/bin/', '/sbin/', '/opt/', '/snap/')) or '/node_modules/.bin/' in path


def _program(run):
    """(name, arguments, file it runs or None, inline program or None): what an interpreter is given, by its own name."""
    args = run.args
    if run.prog == 'eval':
        return run.prog, args, None, ''
    shell = run.prog in SHELLS
    if not shell and run.prog not in ('source', '.') and not INTERPRETERS.fullmatch(run.prog):
        return run.prog, args, None, None
    i = 0
    while i < len(args) and args[i] and args[i].startswith('-') and args[i] != '-':
        one = args[i]
        if shell and re.fullmatch(r'-[abd-z]*n[abd-z]*', one):
            return run.prog, args, None, None                       # it only checks the text
        if shell and not one.startswith('--') and 'c' in one or not shell and re.fullmatch(r'-[a-zA-Z]*[ceEr]|--eval|--print|-p', one) \
                and not (one == '-r' and run.prog.startswith('node')):
            return run.prog, args, None, run.text
        if one == '-m' and run.prog.startswith(('python', 'pypy')):
            return (args[i + 1] or '' if args[i + 1:] else ''), args[i + 2:], None, None
        i += 2 if one in TAKES_VALUE or shell and one in ('-o', '-O') else 1
    if run.prog in ('bun', 'deno') and args[i:i + 1] == ['run']:
        i += 1
    file = args[i] if i < len(args) else None
    if file in (None, '-') or shell and '-s' in args[:i]:
        return run.prog, args, None, run.text if run.text or file == '-' else None
    if run.prog in ('bun', 'deno') and '.' not in file and '/' not in file:
        return run.prog, args, None, None
    return os.path.basename(file), args[i + 1:], file, None


def _file_of(run, path):
    """(file, whether a shell reads it) that a command runs, or (None, False). `path`: what an interpreter was given."""
    if path is None and '/' not in run.path:
        return None, False
    whole = os.path.normpath(os.path.join(run.folder or '/', os.path.expanduser(path or run.path)))
    if _installed(whole) or path is None and _of_system(whole):
        return None, False
    return whole, path is not None and (run.prog in SHELLS or run.prog in ('source', '.'))


def _manager(name, args, words):
    """A package manager: its publication, its scripts, and what it installs in the machine."""
    first, second = (words + ['', ''])[:2]
    if first == 'publish' or words[:2] == ['npm', 'publish']:
        return Verdict(COUNT if '--dry-run' in args else DENY, 'release', name)
    if {'-g', '--global'} & set(args) and first in ('install', 'i', 'add', 'update', 'up', 'remove', 'uninstall', 'link') \
            or words[:1] == ['global'] and second in ('add', 'require', 'remove', 'upgrade', 'update'):
        return Verdict(DENY, 'install', name)
    script = second if first in ('run', 'run-script', 'rum') else first
    if TARGETS.match(script):
        return Verdict(COUNT if LOOKS.fullmatch(script) else DENY, 'deploy', 'script')
    return Verdict(COUNT, 'suite', name) if first and re.match(r'(?:t$|tst$|test|e2e)', script) else None


def _installs(name, args, words):
    """True for the installer of this toolkit, of plugins or of packages of the machine."""
    first, second = (words + ['', ''])[:2]
    if {'--help', '--dry-run', '--simulate', '--just-print', '--check'} & set(args) or name.startswith('apt') and '-s' in args:
        return False
    return (name == 'install.sh' and first in ('install', 'uninstall', 'services') or name == 'update-claude'
            or name == 'scripts.toolkit' and first in ('install', 'uninstall', 'services')
            or name == 'claude' and first in ('plugin', 'plugins') and second in ('install', 'i', 'uninstall', 'update', 'enable',
                                                                                 'disable', 'remove', 'marketplace')
            or name in ('apt', 'apt-get', 'aptitude', 'dnf', 'yum', 'zypper', 'snap', 'flatpak', 'brew', 'port', 'apk')
            and first in ('install', 'remove', 'purge', 'upgrade', 'dist-upgrade', 'full-upgrade', 'autoremove', 'refresh', 'add',
                          'uninstall', 'reinstall', 'del')
            or name == 'dpkg' and {'-i', '--install', '-r', '-P'} & set(args)
            or name == 'pacman' and any(re.match(r'-[SRU]', one or '') for one in args)
            or name in ('pipx', 'cargo', 'go') and first in ('install', 'uninstall', 'upgrade')
            or name == 'uv' and words[:2] == ['tool', 'install'])


def _gh(args):
    """The commands of `gh` that merge, launch or release, also when they are asked of its `api`."""
    words = _after_options(args, {'-R', '--repo', '-X', '--method', '-H', '--header', '-f', '-F', '--field', '--raw-field', '-q',
                                  '--jq', '-t', '--template', '--input', '-b', '--body', '--title', '--notes', '--hostname'})
    first, second = ([one or '' for one in words] + ['', ''])[:2]
    if first != 'api':
        cls = {('pr', 'merge'): 'pr-merge', ('workflow', 'run'): 'workflow', ('run', 'rerun'): 'workflow'}.get((first, second))
        if first == 'release' and second in ('create', 'upload', 'edit', 'delete', 'delete-asset'):
            cls = 'release'
        if cls:
            return Verdict(DENY, cls, second)
        return Verdict(COUNT, 'unparsed', 'gh') if None in words[:2] else None
    how = next((args[i + 1] for i, one in enumerate(args[:-1]) if one in ('-X', '--method')), None) \
        or next((one[2:].lstrip('=') if one.startswith('-X') else one.partition('=')[2] for one in args
                 if one and (re.match(r'-X.', one) or one.startswith('--method='))), None)
    sends = any(re.match(r'-[fF]|--(?:raw-)?field|--input', one or '') for one in args)
    said = root_routes.api(how or ('POST' if sends else 'GET'), second, ' '.join(one or '' for one in args))
    return Verdict(*said) if said else None


# ------------------------------------------------------------------------------------------------- who may run each command

def _lock_calls(call):
    """(arguments, folder or None) of each `supervisor-lock` of a call, and of the shell files it runs."""
    from . import shell_writes
    todo, seen = [(call.found, 0)] if call.found is not None else [], set()
    for found, depth in todo:
        runs = [(run, *_program(run)) for run in found.runs]
        folders = [([one or '' for one in args], run.folder) for run, name, args, _path, _inline in runs if name == 'supervisor-lock']
        for args in found.lock_calls:
            yield args, next((folder for known, folder in folders if known == args), None if depth else call.cwd)
        files = [(path, folder, True, None) for path, folder in found.scripts]
        for run, _name, args, path, inline in runs:
            whole, shell = (None, False) if inline is not None else _file_of(run, path)
            if whole:
                files.append((whole, run.folder, shell, args))
        for path, folder, given, args in files if depth < MAX_SCRIPT_DEPTH else ():
            this = (path, folder, None if args is None else tuple(args))
            if this in seen or len(seen) >= MAX_SCRIPTS or _installed(path):
                continue
            seen.add(this)
            inside = shell_writes.of_script(path, folder, given, found.written.get(path), args)
            if inside is not None:
                inside.written = {**found.written, **inside.written}
                todo.append((inside, depth + 1))


def _asked(args):
    """What a `mission` command asks: (verb, id or None, owner or None), as the command itself reads it."""
    import argparse
    import contextlib
    import io
    from . import mission_cmd, missions
    parser = argparse.ArgumentParser()
    mission_cmd.register(parser.add_subparsers())
    try:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            read = parser.parse_args(args)
        return read.verb, getattr(read, 'id', None), getattr(read, 'owner', None)
    except SystemExit:              # a word that is not known here is no reason to let it pass
        words = [one for one in args[1:] if one and not one.startswith('-')]
        return (words[0] if words else ''), next((one for one in words[1:] if missions._ID.fullmatch(one)), None), None


def _may(call, caller, key):
    """(Verdict, text) when the caller may not run a command of `supervisor-lock`, whatever the mode is; else None."""
    mine, agent = caller['id'] if isinstance(caller, dict) else None, call.event.get('agent_id')
    for args, _folder in _lock_calls(call):
        words = [one for one in args if one and not one.startswith('-')]
        verb = words[0] if words else ''
        if verb == 'mission' and caller != carriers.UNKNOWN and not {'-h', '--help'} & set(args):
            said = _mission_command(*_asked(args[args.index('mission'):]), caller, mine, agent, key)
            if said:
                return said
        scoped = any(one.startswith('--subproject') for one in args) and 'main' not in args and '--subproject=main' not in args
        takes = verb in ('acquire', 'reclaim') or verb in ('wait', 'watch') and '--guard' in args or verb == 'beat' and 'guardia' in args
        if mine and takes and not scoped and (agent or not _he_said(call.session)):
            return Verdict(DENY, 'place', verb), (
                f'Quien lleva una misión no toma el sitio de la supervisora: no coge su cerrojo ni hace guardia. Termina la tuya '
                f'({mine}) y ciérrala con `{COMMAND} mission done {mine}`.')
    return None


def _integrates_elsewhere(call, mission, key):
    """The folder outside the worktree of the mission where its carrier runs `integrate`, or None (H9, H39). Its command cannot
    tell a subagent from the session that launched it, which may own the lock."""
    from . import missions
    if not call.event.get('agent_id') and call.session.owns(*call.session.ids):
        return None                         # the supervisor of a scope integrates it from its worktrees
    for args, folder in _lock_calls(call):
        if args[:1] != ['integrate']:
            continue
        own = args[:args.index('--')] if '--' in args else args
        given = next((own[i + 1] for i, one in enumerate(own[:-1]) if one == '--dir'), None) \
            or next((one[len('--dir='):] for one in own if one.startswith('--dir=')), '')
        if folder is None and not os.path.isabs(given) or '' in own:
            continue                        # not known: the command looks at it
        folder = os.path.realpath(os.path.join(folder or '/', os.path.expanduser(given)))
        if (missions.for_worktree(key, folder) or {}).get('id') != mission['id']:
            return folder
    return None


def _mission_command(verb, named, owner, caller, mine, agent, key):
    """Who may run each command of `mission` (H39): the root what directs them, and a carrier what it says of its own and the
    direction of those that hang from it."""
    from . import missions
    sign, root = Verdict(DENY, 'mission', verb), caller == carriers.ROOT and not agent
    if verb == 'done':
        if mine and named in (mine, None):
            return None
        return sign, ('`mission done` lo dice quien lleva esa misión, cuando la ha terminado. '
                      + (f'Tú llevas {mine}.' if mine else f'Para cerrarla desde la supervisora, `{COMMAND} mission close`.'))
    if root or verb not in ('open', 'step', 'close', 'reopen', 'audit', 'wait', 'park', 'reject', 'present'):
        return None
    if mine is None:
        return sign, (f'`mission {verb}` es de la supervisora del proyecto, o de quien lleva la misión de la que cuelga. '
                      + ('Este subagente no lleva ninguna: termina y dile qué hace falta y por qué.' if agent else
                         'Díselo a ella.'))
    if verb == 'open':
        if owner in (mine, None):
            return None
        return sign, (f'Quien lleva una misión solo abre las que cuelgan de la suya: quita `--owner {owner}`. Para cualquier '
                      f'otra, díselo a la supervisora.')
    if verb in ('wait', 'park', 'reject', 'present') and named == mine:
        return None
    target = missions.get(key, named) if named and missions._ID.fullmatch(named) else None
    if target and target.get('owner') == mine:
        return None
    end = f' La tuya se termina con `{COMMAND} mission done {mine}`.' if named in (mine, None) else ''
    return sign, f'`mission {verb}` no lo hace aquí quien lleva la misión {mine}, sino quien dirige la que nombras.{end}'


def _he_said(session):
    """True when the developer has just ordered it in this session."""
    from . import settings
    from .work_role_cmd import READERS, ordered_here
    return bool(ordered_here(READERS, settings.PRESENCE_MIN, session_id=session.cli)[0])


def _elsewhere(call, mission):
    """(place, file) of the first product file a carrier writes itself outside the worktree of its mission, or None; and the
    first one inside it, or None."""
    from . import settings
    inside, tree = None, os.path.realpath(mission['worktree']) if mission.get('worktree') else None
    free = [os.path.realpath(one) for one in settings.root_write_dirs(call.checkout)]
    for path in call.paths:
        path = os.path.realpath(path)
        if any(work_role._inside(path, one) for one in free):
            continue
        place = work_role.place_of(path, [call.lock])
        if place is None or not work_role.is_product(place):
            continue
        if tree and (place.top == tree or not place.git and work_role._inside(path, tree)):
            inside = inside or (place, path)
        else:
            return (place, path), inside
    return None, inside


def _unprepared(mission, place):
    """What a feature mission lacks before its carrier changes the product, or '' (SR13)."""
    from . import work_gate
    if mission.get('kind') != work_role.FEATURE:
        return ''
    slug, tree = mission.get('slug'), place.tree
    folder = work_steps.find(tree, slug) if slug and tree else None
    if not folder:
        return 'todavía no tiene un cambio de OpenSpec en su copia de trabajo'
    found = work_steps.steps(folder[0], slug in work_steps.new_changes(tree, place.top))
    standing = namedtuple('Standing', 'state slug steps')('blocked', slug, found)
    return work_gate._lacks(standing) if work_steps.blocking(found) else ''


def _judge(call, caller, key):
    """([Verdict], text or None) of a call. The text is the one of its denial, when it is not that of `_denied`."""
    refused = _may(call, caller, key)
    if refused:
        return [refused[0]], refused[1]
    if caller == carriers.OTHER:
        return [], None
    if isinstance(caller, dict):
        folder = _integrates_elsewhere(call, caller, key)
        if folder:
            tree = caller.get('worktree')
            return [Verdict(DENY, 'place', 'integrate')], (
                f'La misión {caller["id"]} se integra desde su copia de trabajo'
                + (f', {tree}, y esta orden corre en {folder}. Repítela con `--dir {tree}`.' if tree else
                   f', y no tiene ninguna escrita: `{COMMAND} mission step {caller["id"]} --worktree <ruta> --branch <rama>` lo '
                   'dice quien la dirige.'))
        away, inside = _elsewhere(call, caller)
        if away:
            return [Verdict(DENY, 'write', 'elsewhere')], None
        if inside and call.event.get('agent_id') and call.session.owns(*call.session.ids) \
                and call.settings.session_roles_on(call.checkout):
            lacks = _unprepared(caller, inside[0])
            if lacks:
                return [Verdict(DENY, 'steps', caller.get('slug') or '')], (
                    f'Cambio del producto: {os.path.relpath(inside[1], inside[0].top)}. No se puede todavía: la misión '
                    f'{caller["id"]} es una feature y {lacks}. Haz antes esos pasos; `openspec/changes/` sí se puede escribir.')
        return [], None
    found = call.verdicts()
    if caller == carriers.UNKNOWN:
        mission = [args for args, _folder in _lock_calls(call) if args[:1] == ['mission']]
        return [Verdict(COUNT, carriers.UNKNOWN, found[0].cls if found else 'mission')] if found or mission else [], None
    return found, None


def judge(event, caller, settings, session=None):
    """The Verdict of a call made by `caller` (`carriers.who`), the strongest when it has several. The mode is not applied."""
    session = session or work_role.Session(event.get('session_id'), event.get('cwd'))
    lock = _lock_of(session, event)
    if lock is None:
        return Verdict()
    found, _text = _judge(_Call(event, session, lock, settings), caller, work_role.repository_key(lock))
    return found[0] if found else Verdict()


# ------------------------------------------------------------------------------------------------------------- the hook

def _lock_of(session, event):
    """The lock of the project this call belongs to: the one it owns (that of its folder first), the one of the mission it
    carries, or the one of its folder."""
    place = None
    if isinstance(event.get('cwd'), str) and event['cwd']:
        place = work_role.place_of(os.path.realpath(event['cwd']), session.locks)
    own = [lock for lock in session.locks if lock.get('session_id') in session.ids]
    if own:
        return next((lock for lock in own if place and lock.get('key') == place.lock.get('key')), own[0])
    carried = (work_role.read(*session.ids) or {}).get('mission_key')
    return next((lock for lock in session.locks if carried and lock.get('key') == carried), place.lock if place else None)


def _denied(call, verdict, caller):
    """The text of a certain case."""
    what = WHAT.get(verdict.cls, verdict.cls)
    if isinstance(caller, dict):
        where = caller.get('worktree')
        return (f'La misión {caller["id"]} se hace en ' + (f'su copia de trabajo, {where}' if where else 'una copia de trabajo que no '
                'tiene escrita') + ', y esta llamada escribe ella misma un fichero del producto en otra. Escríbelo allí; lo que llega a '
                f'las demás llega al integrar: `{COMMAND} integrate -- <orden del proyecto>`.')
    opens = (f'`{COMMAND} mission open --goal "<qué>" --source "<orden, spec o hallazgo>" --finish "<resultado que se puede mirar>" '
             f'--worktree <ruta> --branch <rama>`')
    if verdict.cls == 'launch':
        return carriers._needs_line(0).replace('Cada subagente que lanza la supervisora', 'Cada agente que lanza la supervisora, también '
                                               'desde la terminal, con un Workflow o con una tarea programada,') + (
            ' En un Workflow la línea va en el guion, como comentario: «// Mission: <id>».' if call.tool == root_routes.WORKFLOW else '')
    more = ''
    if verdict.cls == 'install':
        more = ' La supervisora no ejecuta acciones, y también instalar es una: lo hace quien lleva la misión, cuando termina.'
    path = call.outside(call.paths) if verdict.cls == 'write' else None
    if path and not call._of_project(os.path.realpath(path)):
        more = (f' Si {os.path.dirname(path)} es una carpeta donde la supervisora escribe por su oficio, como la de sus notas, no hace '
                f'falta misión: el proyecto la nombra en `root_write_dirs` ({WRITE_DIRS}). Esa clave da un permiso, así que la aprueba '
                f'el desarrollador; hasta entonces lo escribe otro.')
    return (f'La supervisora no lo hace ella misma: {what} es trabajo de quien lleva una misión. Ábrela con {opens} y lanza a '
            f'quien la lleve con la línea «Mission: <id>» en su encargo. Una orden del desarrollador es el origen de esa misión, no '
            f'un permiso para hacerlo aquí.{more}')


def _opens_elsewhere(call, caller, key):
    """(Verdict, text) of a session the root, or a subagent of it, opens in another project, or None (H51)."""
    if caller != carriers.ROOT and not (call.event.get('agent_id') and call.session.owns(*call.session.ids)):
        return None
    from . import root_launch
    found = root_launch.judge(call, key)
    return found and (Verdict(found[0], 'launch', 'start_session'), found[1])


def _opens_session(call, caller, key, now):
    """The denial of a session the root opens for work of its project without a mission, or None (H4). With one, the mission
    is pending until that session says it carries it."""
    from . import missions
    texts = [call.given[name] for name in ('prompt', 'background') if isinstance(call.given.get(name), str)]
    text = '\n'.join(texts)
    folder = os.path.expanduser(call.given['cwd']) if isinstance(call.given.get('cwd'), str) else call.cwd
    place = work_role.place_of(os.path.realpath(folder), call.session.locks) if folder else None
    if caller != carriers.ROOT or not work_role.marker_in(text) or place is None or work_role.repository_key(place.lock) != key:
        return None
    ids = [one for one in carriers.named(text) if one != carriers.NO_MISSION]
    if len(ids) != 1:
        return (f'Una sesión de trabajo empieza con una misión, y este encargo {"nombra varias" if ids else "no dice cuál"}. Ábrela: '
                f'`{COMMAND} mission open --goal "<qué>" --source "<orden, spec o hallazgo>" --finish "<resultado que se puede mirar>" '
                f'--worktree <ruta> --branch <rama>`. Después añade al encargo una línea propia, «Mission: <id>», y repite la '
                f'llamada.')
    try:
        mission = missions.get(key, ids[0])
    except missions.MissionError as exc:
        missions.damaged(key)
        return f'No se puede abrir una sesión para la misión {ids[0]}: {exc.text}.'
    if mission is None or mission.get('state') != missions.OPEN:
        return (f'La misión {ids[0]} ' + ('no existe' if mission is None else f'no está abierta ({mission.get("state")})')
                + f': `{COMMAND} mission list` da las que hay.')
    left = carriers.gone(mission, now) if missions.carrier_of(mission) else None
    if left is False:
        return carriers._taken(mission)
    if call.event.get('tool_use_id'):
        try:
            missions.update(key, ids[0], lambda rec: missions.set_pending(
                rec, call.event['tool_use_id'], host=call.event.get('session_id'), alive=None if left is None else False,
                started=False, now=now))
        except missions.MissionError as exc:
            if exc.code == missions.EXIT_STORE:
                raise
            return carriers._taken(mission)
    return None


def _before(payload, note):
    """The text of a denial, or ''. `note`: what an error is logged under, filled as it is known."""
    tool = payload.get('tool_name')
    if not isinstance(tool, str) or not isinstance(payload.get('tool_input'), dict) or not child_skills.lock_names():
        return ''
    shell = tool in SHELL_TOOLS or child_skills.TERMINAL_TOOL.fullmatch(tool)
    judged = shell or tool in FILE_TOOLS or tool.endswith(OPENER)
    from . import settings
    session = work_role.Session(payload.get('session_id'), payload.get('cwd'))
    lock = _lock_of(session, payload)
    if lock is None or not settings.hierarchy_on(lock.get('checkout')):
        return ''
    key, now = work_role.repository_key(lock), time.time()
    note['key'] = key
    caller = carriers.who(payload, key, session)
    if caller == carriers.ROOT and payload.get('agent_id'):
        caller = carriers.UNKNOWN               # a call with an agent in it is not the root's, and this one carries no mission
    note.update(caller=caller, lock=lock)
    if tool in carriers.LAUNCHERS:
        reason = carriers.launch(payload, key, session, now, holds=mode(settings, now, lock.get('checkout')) == DENY)
        if reason:
            return _launches(payload, caller, 'agent', reason, note, now)
    starts = root_routes.starts(tool, payload['tool_input'], key) if caller in (carriers.ROOT, carriers.UNKNOWN) else None
    if not judged and not starts:
        return ''
    call = _Call(payload, session, lock, settings) if caller != carriers.OTHER or shell else None
    if call is None:
        return ''
    note['call'] = call
    if tool.endswith(OPENER):
        elsewhere = _opens_elsewhere(call, caller, key)
        if elsewhere is None:
            reason = _opens_session(call, caller, key, now)
            return _launches(payload, caller, 'session', reason, note, now) if reason else ''
        found, text, always = [Verdict(COUNT, carriers.UNKNOWN, 'launch') if caller == carriers.UNKNOWN else elsewhere[0]], elsewhere[1], False
    elif starts:
        if starts[1] == 'launch':
            return _launches(payload, caller, starts[2], _denied(call, Verdict(*starts), caller), note, now, starts[0])
        found, text, always = [Verdict(COUNT, carriers.UNKNOWN, starts[1]) if caller == carriers.UNKNOWN else Verdict(*starts)], None, False
    else:
        found, text = _judge(call, caller, key)
        note['found'] = found
        always = bool(text) and found[0].cls == 'mission'           # who may run each command of `mission`, in any mode
    if not found:
        return ''
    certain = [one for one in found if one.action == DENY]
    denies = always or bool(certain) and mode(settings, now, call.checkout) == DENY
    try:
        for one in found:
            record(key, one, call.word, now, None if one.action != DENY or denies else WOULD_DENY)
    except OSError as exc:                  # the next round says that it cannot be read
        util.hook_log('hook-errors.log', f'root-gate log of {key}: {exc}')
    if certain and not denies and caller == carriers.ROOT and certain[0].cls == 'launch':
        from . import root_effects
        root_effects.launched(key, call.word, {}, now)
    return (text or _denied(call, certain[0], caller)) if denies else ''


def _launches(payload, caller, sign, reason, note, now, action=DENY):
    """A launch without a mission: refused in `deny`, and otherwise written down, and told by `watch` when it is the root's (H11)."""
    from . import root_effects, settings
    key, known = note['key'], caller != carriers.UNKNOWN
    denies = known and action == DENY and mode(settings, now, note['lock'].get('checkout')) == DENY
    record(key, Verdict(action, 'launch', sign) if known else Verdict(COUNT, carriers.UNKNOWN, 'launch'), payload['tool_name'], now,
           WOULD_DENY if known and action == DENY and not denies else None)
    if denies:
        return reason
    if caller == carriers.ROOT:
        root_effects.launched(key, payload['tool_name'], payload['tool_input'], now)
    return ''


def begin(payload):
    """Note the call that `gate` let through and nobody else stopped, so that its effect can be known."""
    from . import root_effects
    return root_effects.begin(payload, SEEN) if SEEN.get('caller') else ''


def gate(payload):
    """What hooks/supervised-skills-gate prints for a PreToolUse payload. It fails open, and says so in the next round."""
    if payload.get('hook_event_name') != 'PreToolUse':
        return ''
    note = {}
    SEEN.clear()
    try:
        reason = _before(payload, note)
    except Exception as exc:        # pylint: disable=broad-except
        util.hook_log('hook-errors.log', f'root-gate\n{traceback.format_exc().rstrip()}')
        if note.get('key'):
            record(note['key'], Verdict(ERROR, 'error', type(exc).__name__), str(payload.get('tool_name')))
        return ''
    if not reason:
        SEEN.update(note)
        return ''
    util.hook_log('hook.log', f'root-gate deny {payload.get("session_id")} {payload.get("tool_name")}'
                              f'{" (subagent)" if payload.get("agent_id") else ""}: {util.clip(reason, 160)}')
    return child_skills._deny(reason)
