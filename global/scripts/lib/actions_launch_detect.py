"""Does a shell line start a GitHub Actions run? Shared by hooks/actions-launch-gate and scripts/actions-launch.

A launch is `gh workflow run`, `gh run rerun`, a `gh api` or curl call to a `/dispatches` or `/rerun` endpoint, or a
`gh alias set` that hides one of them. It is followed through wrappers (timeout, env, flock, heavy-job run...), `bash -c`,
eval, loops, command substitutions, here-documents fed to a shell, pipes into a shell, shell scripts (read from disk, or
from the here-document of the same line that writes them), make targets, package scripts, and direct calls in Python, Node,
PHP, Ruby or Perl code. Text that only mentions one of them (echo, grep, a commit message, a document) is not a launch.

What cannot be parsed is not a launch: only a command identified as one is ever reported. Not seen: a command assembled
at run time by a program, an alias that already exists, a compiled program, a script on another machine or in a container.

`scan` also reports the calls to the real launcher, with their arguments and the environment variables the line changes for
them. A file elsewhere with the launcher's name is judged by what it runs.
"""
import json
import os
import re
import shlex
from collections import namedtuple

import heavy_job_classifier as hj

Launcher = namedtuple('Launcher', 'args changed')
Found = namedtuple('Found', 'launch launchers')

MAX_DEPTH = 8
MAX_BYTES = 256 * 1024
DEFAULT_LAUNCHER = '~/.claude/scripts/actions-launch'
HELP = {'--help', '-h'}
CODE_OPTS = {'python': {'-c'}, 'node': {'-e', '--eval', '-p', '--print'}, 'php': {'-r'}, 'ruby': {'-e'}, 'perl': {'-e', '-E'}}
TEXT_PROGS = {'echo', 'printf'}
# Programs that run what follows, beyond those the heavy-job classifier unwraps: their command starts at the first argument
# that is `gh`, a shell, the launcher or a script file; a quoted argument is read as a command line of its own.
CARRIERS = {'watch', 'tmux', 'screen', 'systemd-run', 'ssh', 'script', 'doas', 'chrt', 'taskset', 'setpriv', 'strace', 'unbuffer',
            'retry', 'op', 'doppler', 'dotenv', 'direnv', 'mise', 'sem', 'firejail', 'flock'}
GH_VALUE_OPTS = {'-R', '--repo', '--hostname'}
API_VALUE_OPTS = GH_VALUE_OPTS | {'-X', '--method', '-f', '--raw-field', '-F', '--field', '-H', '--header', '-q', '--jq', '-t',
                                  '--template', '--input', '--cache', '-p', '--preview'}
ENDPOINT = re.compile(r'(?:^|/)(?:dispatches|rerun|rerun-failed-jobs)/?(?:\?.*)?$')
HTTP_TOOLS = {'curl', 'wget', 'http', 'https', 'xh'}
HTTP_URL = re.compile(r'(?:api\.github\.com/|/actions/(?:workflows|runs|jobs)/)\S*/?(?:dispatches|rerun|rerun-failed-jobs)\b')
HIDDEN = re.compile(r'workflow\s+run|run\s+rerun|/dispatches|/rerun')
SAID = re.compile(r'\bworkflow\s+run\b|\brun\s+rerun\b')
QUOTED = re.compile(r"'[^']*'" + r'|"[^"]*"')
# What decides which files, programs and session the launcher reads: it is never called with these changed.
GUARDED = re.compile(r'^(?:HOME|PATH|BASH_ENV|ENV|PYTHON\w*|LD_\w+|CLAUDE_\w+|SUPERVISOR_\w+|GIT_\w+)$')
VARIABLE = re.compile(r'\$(?:\{([A-Za-z_]\w*)(?::?-([^}]*))?\}|([A-Za-z_]\w*))')
HEREDOC = re.compile(r'(?<!<)<<(?!<)-?\s*(?:\'([^\']+)\'|"([^"]+)"|(\\?)([A-Za-z_]\w*))')
WRITES_TO = re.compile(r'(?:>\|?|\btee\s+(?:-a\s+)?)\s*(["\']?)([^\s"\'<>|&;]+)\1')
HERE_STRING = re.compile(r'(?:^|[\s;&|/])(?:ba|da|z|a)?sh\s+(?:-s\s+)?<<<\s*(\'[^\']*\'|"[^"]*")')
ALIAS = re.compile(r'\balias\s+([\w.-]+)=(["\']?)([^"\';&|\n]+)\2')
SHELL_STDIN = re.compile(r'(?:^|[\s;&|/])(?:ba|da|z|a)?sh\s+(?:-s\s+)?<\s*([^\s;&|<>()]+)')
CALL = re.compile(r'\b(?:run|call|check_call|check_output|[Pp]open|system|shell_exec|passthru|exec\w*|spawn\w*)\s*\(\s*'
                  r'(?=[\[(]?\s*[rbf]?["\'`])(.{0,400})', re.S)
CODE_LAUNCH = re.compile(r'^\s*(?:[rbf]\s+)?(?:(?:\S*/)?(?:ba|da|z)?sh\s+-\w*c\s+)?(?:(?:\S*/)?gh\s+){1,2}(?:(?:-R|--repo)\s+\S+\s+)?'
                         r'(?:workflow\s+run|run\s+rerun|api\b[^\n;]*/(?:dispatches|rerun))\b')


class _Hit(Exception):
    """A launch was identified; its text says how."""


def _base(word):
    return os.path.basename(word)


def _family(prog):
    """The interpreter family of a program name (`python3.12` -> `python`), or None."""
    name = re.sub(r'[\d.]+$', '', prog)
    return 'node' if name == 'nodejs' else name if name in CODE_OPTS else None


def commands(text):
    """The simple commands (word lists) of a shell text, or [] when it does not parse."""
    text = hj._prepare(text)
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
        lexer.whitespace_split, lexer.commenters = True, ''
        list(lexer)
    except ValueError:
        return []
    return hj._split_commands(text)


def heredocs(text):
    """[(the line that opens it, its body, whether its delimiter is quoted)] of a shell text."""
    lines, out, i = text.split('\n'), [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        for found in HEREDOC.finditer(line):
            word = found.group(1) or found.group(2) or found.group(4)
            end = next((j for j in range(i, len(lines)) if lines[j].strip() == word), None)
            if end is not None:
                out.append((line, '\n'.join(lines[i:end]), not (found.group(4) and not found.group(3))))
                i = end + 1
    return out


def substitutions(text, quotes=True):
    """The commands inside `$(...)` and backticks that a shell would run; with `quotes`, not those in single quotes."""
    out, i, double = [], 0, False
    while i < len(text):
        c = text[i]
        if c == '\\':
            i += 2
            continue
        if quotes and c == '"':
            double = not double
        elif quotes and c == "'" and not double:
            end = text.find("'", i + 1)
            i = len(text) if end < 0 else end
        elif c == '`':
            end = i + 1
            while end < len(text) and text[end] != '`':
                end += 2 if text[end] == '\\' else 1
            out.append(text[i + 1:end])
            i = end
        elif (text.startswith('$(', i) and not text.startswith('$((', i)) or (not double and text[i:i + 2] in ('<(', '>(')):
            depth, end = 1, i + 2
            while end < len(text) and depth:
                depth += {'(': 1, ')': -1}.get(text[end], 0)
                end += 1
            out.append(text[i + 2:end - 1])
            i = end - 1
        i += 1
    return out


class _Walk:
    def __init__(self, cwd, launcher):
        self.cwd = cwd or os.getcwd()
        self.launcher = os.path.realpath(os.path.expanduser(launcher))
        self.vars, self.aliases, self.files, self.changed, self.running, self.launchers = {}, {}, {}, set(), set(), []
        self.hidden = False     # some command read says `workflow run` outside quotes

    # ------------------------------------------------------------------------------------------------ words and files

    def expand(self, word):
        """`word` with its variables and `~` replaced, or None when one is unknown or a substitution is left."""
        def value(found):
            name = found.group(1) or found.group(3)
            known = self.vars.get(name, os.environ.get(name))
            if known is None and found.group(2) is None:
                raise KeyError(name)
            return known or found.group(2) or ''
        try:
            out = VARIABLE.sub(value, word)
        except KeyError:
            return None
        return None if '$' in out or '`' in out else os.path.expanduser(out)

    def words(self, args):
        """Arguments with their variables replaced and split, as the shell does with an unquoted one."""
        out = []
        for arg in args:
            text = self.expand(arg) if '$' in arg else arg
            out.extend([arg] if text is None else text.split() if '$' in arg else [text])
        return out

    def path(self, word):
        text = self.expand(word)
        return os.path.normpath(os.path.join(self.cwd, text)) if text else None

    def read(self, path):
        if path in self.files:
            return self.files[path]
        try:
            if not os.path.isfile(path) or os.path.getsize(path) > MAX_BYTES:
                return None
            with open(path, 'rb') as handle:
                data = handle.read(MAX_BYTES)
        except OSError:
            return None
        return None if b'\0' in data[:4096] else data.decode('utf-8', 'replace')

    # ------------------------------------------------------------------------------------------------ texts

    def text(self, text, depth=0):
        """Judge every simple command of a shell text. `cd` and variables last until its end."""
        if depth > MAX_DEPTH:
            return
        saved = self.cwd
        try:
            self._text(text, depth)
        finally:
            self.cwd = saved

    def _text(self, text, depth):
        for line, body, quoted in heredocs(text):
            target = WRITES_TO.search(line)
            if target and self.path(target.group(2)):
                self.files[self.path(target.group(2))] = body
            readers = [self.unwrapped(argv) for argv in commands(HEREDOC.sub(' ', line))]
            if any(self.reads_stdin(argv) for argv in readers):
                self.text(body, depth + 1)
            if any(argv and _family(_base(argv[0])) and argv[1:2] in ([], ['-']) for argv in readers):
                self.code(body)
            if not quoted:
                for inner in substitutions(body, quotes=False):
                    self.text(inner, depth + 1)
        text = hj._strip_heredocs(text)
        for inner in substitutions(hj._prepare(text)):
            self.text(inner, depth + 1)
        for body in HERE_STRING.findall(text):
            self.text(body[1:-1], depth + 1)
        self.aliases.update({name: value.split() for name, _quote, value in ALIAS.findall(text)})
        self.hidden = self.hidden or bool(SAID.search(QUOTED.sub(' ', hj._prepare(text))))
        for word in SHELL_STDIN.findall(text):
            self.script(word, [], True, depth)
        found = commands(text)
        if any(self.reads_stdin(self.unwrapped(argv)) for argv in found):    # `echo "..." | sh`, `cat file | sh`
            for argv in map(hj._strip_leading, found):
                if argv and _base(argv[0]) in TEXT_PROGS:
                    self.text(' '.join(argv[1:]), depth + 1)
                elif argv and _base(argv[0]) == 'cat':
                    for word in argv[1:]:
                        self.script(word, [], True, depth)
        for argv in found:
            if argv[0] == 'cd' and len(argv) == 2 and self.path(argv[1]):
                self.cwd = self.path(argv[1])
            elif argv[0] == 'unset':
                self.changed.update(filter(GUARDED.match, argv[1:]))
            elif all(hj.ASSIGN_RE.match(w) for w in (argv[1:] if argv[0] in ('export', 'declare', 'local') else argv)):
                for word in argv:
                    self.assign(word, self.changed)
            else:
                self.argv(argv, depth)

    def assign(self, word, changed):
        name, equals, value = word.partition('=')
        if equals:
            text = self.expand(value)
            if text is not None:
                self.vars[name] = text
            if GUARDED.match(name):
                changed.add(name)

    @staticmethod
    def unwrapped(argv):
        """`argv` without assignments and plain wrappers: enough to know which program reads the standard input."""
        for _ in range(10):
            argv = hj._strip_leading(argv)
            step = hj._wrapper_step(_base(argv[0]), argv[1:]) if argv else None
            if not step or step[0] != 'argv':
                return argv
            argv = step[1]
        return argv

    @staticmethod
    def reads_stdin(argv):
        """True for a shell that takes its commands from the standard input."""
        return bool(argv) and _base(argv[0]) in hj.SHELLS and '-n' not in argv \
            and ('-s' in argv or all(a.startswith('-') and 'c' not in a for a in argv[1:]))

    @staticmethod
    def code(text):
        """Judge the source of a program that is not a shell script: only a direct call that launches counts."""
        for call in CALL.finditer(text):
            if CODE_LAUNCH.match(re.sub(r'[\[\](),"\'`]+', ' ', call.group(1))):
                raise _Hit('código que llama a gh')

    def script(self, word, args, via_shell, depth):
        """Judge the script a command runs, by its content."""
        path = self.path(word)
        text = self.read(path) if path else None
        if text is None or path in self.running or depth > MAX_DEPTH or set(args) & hj.DRY_RUN_FLAGS:
            return
        self.running.add(path)
        saved = self.vars
        self.vars = {}
        try:
            head = text.split('\n', 1)[0]
            if head.startswith('#!') and not via_shell and not hj.SHELL_SHEBANG_RE.match(head.encode()):
                self.code(text)
            else:
                self.text(hj._chosen_arm(text, args), depth + 1)
        except _Hit as hit:
            raise _Hit(f'{hit}, en el script {_base(path)}') from None
        finally:
            self.vars = saved
            self.running.discard(path)

    # ------------------------------------------------------------------------------------------------ one command

    def argv(self, argv, depth):
        changed = set(self.changed)
        for _ in range(40):
            while argv and (hj.ASSIGN_RE.match(argv[0]) or argv[0] in hj.KEYWORDS):
                if hj.ASSIGN_RE.match(argv[0]) and GUARDED.match(argv[0].partition('=')[0]):
                    changed.add(argv[0].partition('=')[0])
                argv = argv[1:]
            if not argv:
                return
            if '$' in argv[0]:
                known = self.expand(argv[0])
                if known is None:       # `$TOOL workflow run`: whatever the variable holds, nothing else reads like this
                    self.gh(argv[1:], unknown=True)
                    return
                argv = known.split() + argv[1:]
                if not argv:
                    return
            argv = self.aliases.pop(argv[0], argv[:1]) + argv[1:]
            prog, args = _base(argv[0]), argv[1:]
            if self.is_launcher(argv[0]):
                self.launchers.append(Launcher(args, sorted(changed)))
                return
            if prog == 'gh':
                self.gh(args)
                return
            if prog in HTTP_TOOLS:
                if any(HTTP_URL.search(a) for a in args):
                    raise _Hit(f'{prog} a la API de GitHub Actions')
                return
            if prog in ('eval', 'trap'):
                self.text(' '.join(args) if prog == 'eval' else (args or [''])[0], depth + 1)
                return
            if prog in ('source', '.'):
                if args:
                    self.script(args[0], args[1:], True, depth)
                return
            if prog == 'env':
                argv = self.env(args, changed, depth)
                continue
            if prog in CARRIERS:
                argv = self.carried(args, depth)
                continue
            if prog in ('make', 'gmake'):
                self.make(args, depth)
                return
            step = hj._wrapper_step(prog, args)
            if step is None and prog in ('npm', 'pnpm', 'yarn', 'bun'):
                self.package_script(prog, args, depth)
                return
            if step is None and _family(prog):
                argv = self.interpreter(_family(prog), args)
                continue
            via_shell = False
            if step is None:
                if prog in hj.SHELLS and '-n' in args[:1]:
                    return              # only its syntax is checked
                step = hj._interpreter_step(prog, args)
                via_shell = step is not None and step[0] == 'argv'
            if step is None:
                if '/' in argv[0] or self.path(argv[0]) in self.files:
                    self.script(argv[0], args, False, depth)
                return
            if step[0] == 'cmd':
                self.text(step[1], depth + 1)
                return
            if step[0] not in ('argv', 'batch') or not step[1]:
                return
            argv = step[1]
            if via_shell and not self.is_launcher(argv[0]):
                self.script(argv[0], argv[1:], True, depth)
                return
            if len(argv) == 1 and re.search(r'\s', argv[0]):
                self.text(argv[0], depth + 1)
                return

    def is_launcher(self, word):
        path = self.path(word) if '/' in word or '$' in word else None
        return bool(path) and os.path.realpath(path) == self.launcher

    def env(self, args, changed, depth):
        """What `env` runs; the variables it sets, drops or empties are noted."""
        i = 0
        while i < len(args) and args[i].startswith('-') and args[i] != '--':
            if args[i] in ('-S', '--split-string'):
                self.text(' '.join(args[i + 1:]), depth + 1)
                return []
            if args[i] in ('-i', '-', '--ignore-environment'):
                changed.add('env -i')
            if args[i] in ('-u', '--unset') and GUARDED.match((args[i + 1:] or [''])[0]):
                changed.add(args[i + 1])
            i += 2 if args[i] in ('-u', '--unset', '-C', '--chdir') else 1
        return args[i + 1:] if args[i:i + 1] == ['--'] else args[i:]

    def carried(self, args, depth):
        """The command a CARRIERS program runs (its quoted arguments are judged here), or []."""
        for i, arg in enumerate(args):
            if re.search(r'\s', arg):
                self.text(arg, depth + 1)
            elif _base(arg) == 'gh' or _base(arg) in hj.SHELLS or self.is_launcher(arg) \
                    or ('/' in arg and not arg.startswith('-') and i and os.path.isfile(self.path(arg) or '')
                        and os.access(self.path(arg), os.X_OK)):
                return args[i:]
        return []

    def interpreter(self, family, args):
        """Judge a Python, Node, PHP, Ruby or Perl call; returns what is left to judge (`python -m MODULE`, the launcher)."""
        i = 0
        while i < len(args) and args[i].startswith('-') and args[i] != '-':
            if args[i] in CODE_OPTS[family]:
                self.code((args[i + 1:] or [''])[0])
                return []
            if args[i] == '-m' and family == 'python':
                return args[i + 1:]
            i += 2 if args[i] in ('-W', '-X', '-r', '--require', '--import', '--loader', '-d') else 1
        if i >= len(args) or args[i] == '-':
            return []
        if self.is_launcher(args[i]):
            return args[i:]
        path = self.path(args[i])
        text = self.read(path) if path else None
        if text and not set(args[i + 1:]) & hj.DRY_RUN_FLAGS:
            try:
                self.code(text)
            except _Hit as hit:
                raise _Hit(f'{hit}, en el script {_base(path)}') from None
        return []

    def make(self, args, depth):
        if any(a in hj.MAKE_DRY_LONG or re.fullmatch(r'-[A-Za-z]*[nq][A-Za-z]*', a) for a in args):
            return
        folder, name = self.cwd, None
        for option, value in zip(args, args[1:]):
            if option in ('-C', '--directory'):
                folder = self.path(value) or folder
            elif option in ('-f', '--file', '--makefile'):
                name = value
        path = os.path.join(folder, name) if name else hj._find_up(folder, ('GNUmakefile', 'makefile', 'Makefile'))
        rules = hj._make_rules(self.read(path) or '') if path else {}
        targets = [a for a in hj._positionals(args, hj.MAKE_VALUE_OPTS) if '=' not in a]
        todo, seen = targets or [t for t in rules if not t.startswith('.')][:1], set()
        saved, self.cwd = self.cwd, os.path.dirname(path) if path else self.cwd
        try:
            while todo:
                target = todo.pop()
                if target in seen or target not in rules:
                    continue
                seen.add(target)
                todo.extend(rules[target][0])
                for line in rules[target][1]:
                    line = re.sub(r'\$[({]MAKE[)}]', 'make', re.sub(r'^[@+\-]+\s*', '', line))
                    self.text(re.sub(r'\$\((\w+)\)', r'$\1', line).replace('$$', '$'), depth + 1)
        except _Hit as hit:
            raise _Hit(f'{hit}, en el objetivo de make {target}') from None
        finally:
            self.cwd = saved

    def package_script(self, prog, args, depth):
        words = hj._positionals(args, hj.NPM_VALUE_OPTS)
        name = words[1] if words[:1] in (['run'], ['run-script']) and len(words) > 1 else words[0] if words else ''
        folder = next((self.path(v) for o, v in zip(args, args[1:]) if o in ('--prefix', '-C', '--cwd', '--dir')), None)
        path = hj._find_up(folder or self.cwd, ('package.json',))
        try:
            scripts = json.loads(self.read(path) or '{}').get('scripts') if path else None
        except (ValueError, AttributeError):
            scripts = None
        saved, self.cwd = self.cwd, os.path.dirname(path) if path else self.cwd
        try:
            for key in (f'pre{name}', name, f'post{name}'):
                if isinstance(scripts, dict) and isinstance(scripts.get(key), str):
                    self.text(scripts[key], depth + 1)
        except _Hit as hit:
            raise _Hit(f'{hit}, en el script «{name}» del package.json') from None
        finally:
            self.cwd = saved

    def gh(self, args, unknown=False):
        """Judge the arguments of `gh`. `unknown`: the program is a variable nobody can resolve."""
        args = self.words(args)
        words = hj._positionals(args, API_VALUE_OPTS)
        if HELP & set(args):
            return
        if words[:2] in (['workflow', 'run'], ['run', 'rerun']):
            raise _Hit(f'gh {" ".join(words[:2])}')
        if self.hidden and '$' in (words or [''])[0]:       # `gh "$@"` in a line that also says `workflow run`
            raise _Hit('gh con un subcomando que da la misma orden')
        if unknown:
            return
        if words[:2] == ['alias', 'set'] and HIDDEN.search(' '.join(words[2:])):
            raise _Hit('un alias de gh que lanza ejecuciones')
        if words[:1] == ['api'] and any(ENDPOINT.search(w) for w in words[1:]):
            method = ''
            for i, arg in enumerate(args):
                if arg in ('-X', '--method'):
                    method = (args[i + 1:] or [''])[0]
                elif arg.startswith(('-X', '--method=')):
                    method = arg.split('=')[-1].removeprefix('-X')
            if method.upper() != 'GET':
                raise _Hit('gh api a un endpoint que lanza ejecuciones')


def scan(command, cwd=None, launcher=DEFAULT_LAUNCHER):
    """Found(launch, launchers): how the line starts a run (None when it does not), and its calls to the launcher."""
    walk = _Walk(cwd, launcher)
    try:
        walk.text(command)
    except _Hit as hit:
        return Found(str(hit), walk.launchers)
    return Found(None, walk.launchers)


def find_launch(command, cwd=None):
    """How a shell line starts a GitHub Actions run without the launcher, or None."""
    return scan(command, cwd).launch
