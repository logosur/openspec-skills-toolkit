"""Which files a shell command changes, read from its text.

`changes(command, cwd)` answers what a person can see in the command: the targets of its redirections and of the usual
file commands, the commits it makes, the OpenSpec changes it creates and the `supervisor-lock` calls it holds. It
follows `cd`, assignments, wrappers, nested shells, substitutions and heredocs a shell reads. It never runs anything
but read-only git, never raises on odd input, and a target it cannot resolve is left out: the caller denies on what is
found, so a doubt must not become a finding. That something could not be read is said apart (`unread`): «writes nothing» and
«could not read» are two answers. A commit is the exception: when the files it takes cannot be known from the
text, it stands for every changed file it could take (`vague`). What a program writes by itself (`python3 build.py`) is not
seen here.

It stands alone (standard library, no other module of the package) and is imported before every shell call of a
supervised machine, so it stays small. `heavy_job_classifier` reads shell too, but it drops the redirections and costs
several times more to import.
"""
import fnmatch
import glob
import itertools
import os
import re
import shlex
import subprocess
from collections import namedtuple

MAX_TEXT = 1 << 18
MAX_DEPTH = 8
MAX_ALTERNATIVES = 60
MAX_CALLS = 300             # of the functions of a script
MAX_MATCHES = 2000          # files read for one pattern before the first ones are taken
MAX_PATCH = 1 << 21

# paths: the pathspecs of the command as written, or (); include: they go with what is staged, not instead of it; added:
# what the same command added to the index before; vague: the text does not say which files, so it counts all it could take
Commit = namedtuple('Commit', 'folder all amend paths include added vague', defaults=(False, (), False))
# folder: None when not known; paths: as in Commit, () for the whole checkout; tracked: only files git already has; forced:
# ignored ones too; vague: as in Commit
Added = namedtuple('Added', 'folder paths tracked forced vague', defaults=(False,))
# prog: the base name of what runs, without its wrappers; args: its words, None for one that is not known; path: the program as
# written; text: what it is given to read in the command itself. git comes without its global options, in the folder they name
Run = namedtuple('Run', 'prog args folder path text', defaults=('', ''))
OPERATORS = ('&>>', '<<<', '<<-', ';;&', '&>', '>>', '>|', '>&', '<&', '<>', '<<', '&&', '||', '|&', ';;', ';&', '>', '<',
             '|', '&', ';', '(', ')', '\n')
WRITING = {'>', '>>', '>|', '&>', '&>>', '<>', '>&'}
KEYWORDS = {'then', 'do', 'else', 'elif', 'if', 'while', 'until', '!', '{', '}', 'fi', 'done', 'esac', 'time'}
SCRIPTS = os.path.expanduser('~/.claude/scripts')          # the commands of the machine, which are not read
SHELLS = {'bash', 'sh', 'zsh', 'dash', 'ash', 'ksh'}
ASSIGN = re.compile(r'([A-Za-z_]\w*)\+?=')
NAME = re.compile(r'[A-Za-z_]\w*')
INLINE = re.compile(r'-[A-Za-z]*[ceE]|--eval|--print|-p')
SPECIAL = set(' \t\n;&|()<>')
_CHANGE = re.compile(r'(.*?)/openspec/changes/([^/]+)(?:/.*)?')

# wrappers that run the rest of their line: the options that take a value, and how many operands come before the command
WRAPPERS = {
    'env': ({'-u', '--unset', '-S', '--split-string'}, 0), 'nice': ({'-n', '--adjustment'}, 0),
    'ionice': ({'-c', '--class', '-n', '--classdata', '-p', '-P', '-u'}, 0), 'timeout': ({'-s', '--signal', '-k',
                                                                                     '--kill-after'}, 1),
    'coproc': (set(), 0), 'doas': ({'-u', '-C'}, 0),
    'systemd-run': ({'-u', '--unit', '-p', '--property', '-E', '--setenv', '-t', '--slice', '--description', '--uid', '--gid'}, 0),
    'nohup': (set(), 0), 'setsid': (set(), 0), 'stdbuf': ({'-i', '-o', '-e'}, 0), 'command': (set(), 0),
    'builtin': (set(), 0), 'exec': ({'-a'}, 0), 'time': ({'-f', '--format', '-o', '--output'}, 0),
    'sudo': ({'-u', '-g', '-h', '-p', '-C', '-D', '-R', '-T', '-U', '--user', '--group', '--host', '--chdir'}, 0),
    'flock': ({'-w', '--timeout', '-E', '--conflict-exit-code'}, 1), 'chronic': (set(), 0),
    'xvfb-run': ({'-e', '-f', '-n', '-p', '-s', '-w'}, 0)}


LAUNCHERS = {'heavy-job': ('run', 'hold'), 'port-lease': ('exec',), 'test-account': ('exec',)}      # theirs comes after `--`
XARGS_TAKES = {'--max-args', '--max-procs', '--delimiter', '--max-chars', '--arg-file'}


class Found:
    """What a command does: `paths` changed (absolute), `commits`, `created` (folder and name of each OpenSpec change it
    makes), `lock_calls` (the arguments of each `supervisor-lock`) and `folders` it works in. Apart, and not counted as
    something found: `runs`, each command it runs; `written`, {path: text} of what it puts in a file here; `scripts`, the (path, folder) of each file a shell reads; `unread`, what
    could not be read: a `target`, a `program`, the `syntax`, or a text too deep (`depth`) or too `long`."""

    def __init__(self):
        self.paths, self.commits, self.created, self.lock_calls, self.folders = [], [], [], [], []
        self.runs, self.scripts, self.unread = [], [], []
        self.written = {}

    def missed(self, what):
        if what not in self.unread:
            self.unread.append(what)

    def __bool__(self):
        return bool(self.paths or self.commits or self.created or self.lock_calls)


class _Bad(ValueError):
    """The text is not a shell command that would run."""


# ------------------------------------------------------------------------------------------------------------ reading

def _closing(text, i, opened, closed):
    """The index after the `closed` that matches an `opened` already read before `i`, minding quotes."""
    depth = 1
    while i < len(text):
        c = text[i]
        if c == '\\':
            i += 1
        elif c == "'":
            i = text.find("'", i + 1)
            if i < 0:
                break
        elif c == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                if text.startswith('$(', i):
                    i = _closing(text, i + 2, '(', ')') - 1
                i += 2 if text[i:i + 1] == '\\' else 1
        elif c == opened:
            depth += 1
        elif c == closed:
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    raise _Bad('no closing ' + closed)


def _dollar(text, i, quoted):
    """(part, next index) of what starts with `$` at `i`."""
    after = text[i + 1:i + 2]
    if text.startswith('$((', i):
        end = _closing(text, i + 2, '(', ')')
        return ('unknown',), end
    if after == '(':
        end = _closing(text, i + 2, '(', ')')
        return ('run', text[i + 2:end - 1]), end
    if after == '{':
        end = _closing(text, i + 2, '{', '}')
        inside = re.fullmatch(r'([A-Za-z_]\w*|[1-9])(?::?[-=](.*))?', text[i + 2:end - 1], re.S)
        return (('var', inside.group(1), inside.group(2), quoted) if inside else ('unknown',)), end
    name = NAME.match(text, i + 1)
    if name:
        return ('var', name.group(), None, quoted), name.end()
    if after and after in '123456789':
        return ('var', after, None, quoted), i + 2
    if after and after in '@*':
        return ('args',), i + 2
    if after and after in '0?#$!-':
        return ('unknown',), i + 2
    if after == "'" and not quoted:
        end = i + 2
        while end < len(text) and text[end] != "'":
            end += 2 if text[end] == '\\' else 1
        return ('text', text[i + 2:end], True), end + 1
    return ('text', '$', True), i + 1


def _word(text, i):
    """(parts, next index) of the word at `i`. A part is ('text', value, quoted), ('var', name, default, quoted),
    ('run', command), ('args',) for `$@`, or ('unknown',)."""
    parts = []
    while i < len(text):
        c = text[i]
        if c in '<>' and text[i + 1:i + 2] == '(' and not parts:
            end = _closing(text, i + 2, '(', ')')
            parts.append(('run', text[i + 2:end - 1]))
            i = end
        elif c in SPECIAL:
            break
        elif c == '\\':
            if text[i + 1:i + 2] != '\n':
                parts.append(('text', text[i + 1:i + 2], True))
            i += 2
        elif c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                raise _Bad('no closing quote')
            parts.append(('text', text[i + 1:end], True))
            i = end + 1
        elif c == '"':
            i += 1
            parts.append(('text', '', True))
            while text[i:i + 1] != '"':
                if i >= len(text):
                    raise _Bad('no closing quote')
                if text[i] == '\\':
                    follows = text[i + 1:i + 2]
                    parts.append(('text', '' if follows == '\n' else follows if follows in '$`"\\' else '\\' + follows, True))
                    i += 2
                elif text[i] == '$':
                    part, i = _dollar(text, i, True)
                    parts.append(part)
                elif text[i] == '`':
                    part, i = _ticks(text, i)
                    parts.append(part)
                else:
                    end = i
                    while end < len(text) and text[end] not in '"\\$`':
                        end += 1
                    parts.append(('text', text[i:end], True))
                    i = end
            i += 1
        elif c == '$':
            part, i = _dollar(text, i, False)
            parts.append(part)
        elif c == '`':
            part, i = _ticks(text, i)
            parts.append(part)
        else:
            end = i
            while end < len(text) and text[end] not in SPECIAL and text[end] not in '\\\'"$`':
                end += 1
            parts.append(('text', text[i:end], False))
            i = end
    return parts, i


def _ticks(text, i):
    end = i + 1
    while end < len(text) and text[end] != '`':
        end += 2 if text[end] == '\\' else 1
    if end >= len(text):
        raise _Bad('no closing `')
    return ('run', re.sub(r'\\([\\`$])', r'\1', text[i + 1:end])), end + 1


def _plain(parts):
    """The text of a word made only of text, else None."""
    return ''.join(part[1] for part in parts) if all(part[0] == 'text' for part in parts) else None


def _tokens(text):
    """[('word', parts) | ('op', operator) | ('to', operator, parts)] of a shell text. The parts of a heredoc (`<<`) are
    [its body, whether the shell expands it], filled when its lines are read."""
    out, waiting, i, start, n = [], [], 0, True, len(text)      # `start`: a command begins here
    while i < n:
        c = text[i]
        if c in ' \t':
            i += 1
            continue
        if text.startswith('\\\n', i):
            i += 2
            continue
        if c == '#':
            while i < n and text[i] != '\n':
                i += 1
            continue
        if start and text.startswith('((', i):
            i = _closing(text, i + 1, '(', ')')
            continue
        op = next((o for o in OPERATORS if text.startswith(o, i)), None)
        if op in ('<', '>') and text[i + 1:i + 2] == '(':
            op = None
        if op is None:
            digits = re.compile(r'(?:\d+|\{\w+\})(?=[<>])').match(text, i)
            if digits:
                i = digits.end()
                continue
            parts, i = _word(text, i)
            word = _plain(parts)
            if start and word == '[[':
                end = re.compile(r'\s\]\](?=[\s;&|)]|$)').search(text, i)
                if not end:
                    raise _Bad('no ]]')
                i = end.end()
            out.append(('word', parts))
            start = word in KEYWORDS or start and bool(word and ASSIGN.match(word))
            continue
        i += len(op)
        if op == '\n':
            for mark, strip, box in waiting:
                body, i = _heredoc(text, i, _plain(mark) or '', strip)
                box += [body, not any(part[-1] is True for part in mark)]
            waiting = []
        if op in WRITING or op in ('<', '<&', '<<<', '<<', '<<-'):
            while text[i:i + 1] in (' ', '\t'):
                i += 1
            parts, i = _word(text, i)
            if op in ('<<', '<<-'):
                box = []
                waiting.append((parts, op == '<<-', box))
                out.append(('to', '<<', box))
            else:
                out.append(('to', op, parts))
            continue
        out.append(('op', op))
        start = True
    for _mark, _strip, box in waiting:
        box += ['', False]          # no line follows: an empty body
    return out


def _heredoc(text, i, mark, strip):
    """(body, index after its last line). Without its last line a heredoc runs to the end, as in the shell."""
    lines = []
    while i < len(text):
        end = text.find('\n', i)
        end = len(text) if end < 0 else end
        line = text[i:end]
        i = min(end + 1, len(text))
        if (line.lstrip('\t') if strip else line) == mark:
            break
        lines.append(line)
    return '\n'.join(lines), i


# ------------------------------------------------------------------------------------------------------------ walking

class _Pattern(str):
    """A word the shell replaces with the files it matches. They are looked up only for a command that may change them."""


class _Walk:
    def __init__(self, cwd):
        self.found, self.cwd, self.vars, self.depth, self.added = Found(), cwd, {}, 0, []

    def text(self, text):
        """Read a shell text. A nested one keeps its own folder and variables."""
        if self.depth >= MAX_DEPTH:
            self.found.missed('depth')
            return
        saved, self.depth = (self.cwd, dict(self.vars)), self.depth + 1
        try:
            self._commands(_tokens(text))
        finally:
            self.depth -= 1
            self.cwd, self.vars = saved

    def _commands(self, tokens):
        words, targets, inputs, stack = [], [], [], []
        for token in tokens:
            if token[0] == 'word':
                words.append(token[1])
            elif token[0] == 'to':
                (targets if token[1] in WRITING else inputs).append(
                    token[1:] if token[1] != '<<' else ('<<', *token[2]))
            elif token[0] == 'op':
                self._command(words, targets, inputs)
                words, targets, inputs = [], [], []
                if token[1] == '(':
                    stack.append((self.cwd, dict(self.vars)))
                elif token[1] == ')' and stack:
                    self.cwd, self.vars = stack.pop()
        self._command(words, targets, inputs)

    # ---------------------------------------------------------------------------------------------------- expansion

    def expand(self, parts, later=False):
        """Every value a word may take: a list of texts, None in the place of one that is not known. With `later`, a
        pattern of file names comes as a _Pattern, for `matched`."""
        values, globs = [''], False
        for part in parts:
            if part[0] == 'text':
                adds = [part[1]]
                globs = globs or (not part[2] and bool(re.search(r'[*?\[{]', part[1])))
            elif part[0] == 'var':
                adds = self.vars.get(part[1])
                if adds is None:
                    known = os.environ.get(part[1])
                    adds = [known] if known is not None else [part[2]] if part[2] and '$' not in part[2] else [None]
            else:
                if part[0] == 'run':
                    self.text(part[1])
                adds = self._folder_of(part)
            values = _few([None if a is None or b is None else a + b for a in values for b in adds])
        if parts and parts[0][0] == 'text' and not parts[0][2] and parts[0][1].startswith('~'):
            values = [value and os.path.expanduser(value) for value in values]
        if globs:
            values = _few(list(itertools.islice((one for value in values for one in self._patterns(value)),
                                                MAX_ALTERNATIVES + 1)))
        return values if later else self.matched(values)

    def _folder_of(self, part):
        """`$(pwd)` and `$(git rev-parse --show-toplevel)` are how a command names its own checkout."""
        said = part[1].split() if part[0] == 'run' else []
        if said == ['pwd']:
            return [self.cwd]
        if said == ['git', 'rev-parse', '--show-toplevel'] and self.cwd:
            top = _git(self.cwd, 'rev-parse', '--show-toplevel')
            return [top.strip() if top else None]
        return [None]

    def _patterns(self, value):
        """The words the braces of one make, one at a time: there may be too many."""
        found = re.search(r'\{([^{}]*,[^{}]*)\}', value) if value else None
        if found:
            for option in found.group(1).split(','):
                yield from self._patterns(value[:found.start()] + option + value[found.end():])
        else:
            yield _Pattern(value) if value and re.search(r'[*?\[]', value) else value

    def matched(self, values):
        """These values with each pattern replaced by the files it matches. `**` is a plain `*`, as in a shell that was not
        told otherwise: following it down reads the whole disk below. With too many files, the pattern itself stands for
        those that are not named: git takes it as it is."""
        out = []
        for value in values:
            path = self.path(value) if isinstance(value, _Pattern) else None
            files = sorted(itertools.islice(glob.iglob(path), MAX_MATCHES)) if path else []
            out += [*files[:MAX_ALTERNATIVES - 1], value] if len(files) > MAX_ALTERNATIVES else files or [value]
        return out

    def path(self, word):
        """The absolute path of a word, or None when it or the folder is not known."""
        if not word or '\0' in word:
            return None
        if os.path.isabs(word):
            return os.path.normpath(word)
        return os.path.normpath(os.path.join(self.cwd, word)) if self.cwd else None

    def changed(self, *words):
        for word in words:
            path = self.path(word)
            if path is None and word != '':
                self.found.missed('target')
            if path and path not in self.found.paths:
                self.found.paths.append(path)

    # -------------------------------------------------------------------------------------------------- one command

    def _command(self, words, targets, inputs):
        into = []
        for op, parts in targets:
            for word in self.expand(parts):
                if op == '>&' and (word is None or re.fullmatch(r'\d*-?', word)):
                    continue
                self.changed(word)
                into.append(self.path(word))
        for entry in inputs:
            if entry[0] == '<<' and entry[2]:
                for part in self._doc_parts(entry[1]):
                    self.text(part)
            elif entry[0] != '<<':
                self.expand(entry[1])
        if not words:
            return
        first = _plain(words[0])
        if first == 'for' and len(words) > 2 and _plain(words[2]) == 'in':
            self.vars[_plain(words[1]) or ''] = _few([v for parts in words[3:] for v in self.expand(parts)]) or [None]
            return
        while words and _plain(words[0]) in KEYWORDS:
            words = words[1:]
        while words:
            said = words[0][0] if words[0] else None
            match = ASSIGN.match(said[1]) if said and said[0] == 'text' and not said[2] else None
            if not match:
                break
            rest = [('text', said[1][match.end():], False)] + list(words[0][1:])
            value = [None] if said[1][match.end():].startswith('(') else self.expand(rest)
            self.vars[match.group(1)] = value
            words = words[1:]
        argv = [_option(parts) if value is None else value for parts in words for value in self.expand(parts, later=True)]
        if argv:
            self._wrote(argv, into, inputs)
            self.argv(argv, inputs)

    def _wrote(self, argv, into, inputs):
        """Keep the text that `cat`, `tee`, `echo` or `printf` puts into a file here, in case a later command runs it."""
        if argv[0] == 'tee':
            into = into + [self.path(word) for word in _operands(argv[1:])]
        if argv[0] in ('cat', 'tee'):
            text = '\n'.join(entry[1] if entry[0] == '<<' else _plain(entry[1]) or '' for entry in inputs if entry[0] != '<')
        elif argv[0] in ('echo', 'printf'):
            text = ' '.join(word or '' for word in argv[1:]).replace('\\n', '\n')
        else:
            return
        for path in filter(None, into):
            self.found.written[path] = self.found.written.get(path, '') + text + '\n'

    def _doc_parts(self, body):
        """The commands a heredoc with a plain mark runs while it is read."""
        out, i = [], 0
        while i < len(body):
            try:
                if body[i] == '\\':
                    i += 2
                    continue
                if body[i] in '$`':
                    part, i = _ticks(body, i) if body[i] == '`' else _dollar(body, i, True)
                    if part[0] == 'run':
                        out.append(part[1])
                    continue
            except _Bad:
                self.found.missed('syntax')
                return out
            i += 1
        return out

    def argv(self, argv, inputs=()):
        for _ in range(20):
            if not argv or argv[0] is None:
                if argv:
                    self.found.missed('program')
                return
            prog, args = os.path.basename(argv[0]), argv[1:]
            if prog == 'env':
                while args and args[0] and (ASSIGN.match(args[0]) or args[0] in ('-i', '-', '--ignore-environment')):
                    args = args[1:]
                split = re.match(r'(?:-S|--split-string=)(.*)', args[0] or '', re.S) if args else None
                if split or args[:1] == ['--split-string']:
                    given = args[1:] if not split or not split.group(1) else [split.group(1), *args[1:]]
                    self._text_of(given[:1], ' '.join(filter(None, given)))
                    return
            if prog in LAUNCHERS:
                if '--' not in args or not args or args[0] not in LAUNCHERS[prog]:
                    self._ran(argv[0], args, inputs)
                    return
                if prog == 'heavy-job':
                    self._ran(argv[0], args)        # it takes a slot of the machine, whatever it runs there
                argv = args[args.index('--') + 1:]
                continue
            if prog == 'function' and '{' in args:
                argv = args[args.index('{') + 1:]
                continue
            if prog == 'xargs':
                argv = _xargs(args)
                continue
            if prog not in WRAPPERS:
                break
            takes, operands = WRAPPERS[prog]
            if prog == 'command' and args[:1] in (['-v'], ['-V']):
                return
            i = 0
            while i < len(args) and args[i] and args[i].startswith('-') and args[i] != '--':
                i += 2 if args[i] in takes else 1
            i += args[i:i + 1] == ['--']
            argv = args[i + operands:]
            if prog == 'flock' and argv[:1] in (['-c'], ['--command']):
                self._text_of(argv[1:2], argv[1] if argv[1:] else None)
                return
            while prog in ('env', 'sudo') and argv and argv[0] and ASSIGN.match(argv[0]):
                argv = argv[1:]
        if self.cwd and self.cwd not in self.found.folders:
            self.found.folders.append(self.cwd)
        if prog != 'git':
            self._ran(argv[0], args, inputs)
        if prog in SHELLS:
            self._shell(args, inputs)
        else:
            handler = getattr(self, 'do_' + ('source' if prog == '.' else prog.replace('-', '_')), None)
            if handler:
                handler(args if prog == 'git' else self.matched(args), inputs)

    def _ran(self, path, args, inputs=()):
        """Note a command, with the text it is given here: a heredoc, a `<<<` word or its `-c` or `-e` program."""
        given = [entry[1] if entry[0] == '<<' else _plain(entry[1]) for entry in inputs if entry[0] in ('<<', '<<<')]
        given += [args[i + 1] for i, arg in enumerate(args[:-1]) if arg and INLINE.fullmatch(arg)]
        self.found.runs.append(Run(os.path.basename(path), [None if a is None or '\0' in a else str(a) for a in args], self.cwd,
                                   str(path), '\n'.join(filter(None, given))))

    def _text_of(self, known, text):
        """Read a shell text that is an argument, when its words are known."""
        if None in known or text is None:
            self.found.missed('program')
        else:
            self.text(text)

    def _script(self, word):
        path = self.path(word)
        if path is None or path.startswith(('/dev/', '/proc/')):
            self.found.missed('program')
        elif (path, self.cwd) not in self.found.scripts:
            self.found.scripts.append((path, self.cwd))

    def _shell(self, args, inputs):
        i = 0
        while i < len(args) and args[i] and args[i][0] in '-+':
            if args[i].startswith('-') and not args[i].startswith('--') and 'c' in args[i]:
                script = next((a for a in args[i + 1:] if a is None or not a.startswith('-')), None)
                if script:
                    self.text(script)
                elif script is None:
                    self.found.missed('program')
                return
            if re.fullmatch(r'-[a-z]*n[a-z]*', args[i]):
                return                                          # it only reads the text, to check it
            i += 2 if args[i] in ('-o', '-O', '--rcfile', '--init-file') else 1
        if i < len(args) and '-s' not in args[:i]:
            self._script(args[i])
            return
        for entry in inputs:
            if entry[0] == '<<':
                self.text(entry[1])
            elif entry[0] == '<<<':
                for text in self.expand(entry[1]):
                    self._text_of([text], text)
            elif entry[0] == '<':
                for word in self.expand(entry[1]):
                    self._script(word)
        if not inputs and '--version' not in args:
            self.found.missed('program')        # what comes through the pipe

    # ------------------------------------------------------------------------------------------------- the commands

    def do_eval(self, args, _):
        if None in args:
            self.found.missed('program')
        else:
            saved = self.depth
            self.depth += 1
            if self.depth < MAX_DEPTH:
                self._commands(_tokens(' '.join(args)))      # in this shell: its `cd` stays
            self.depth = saved

    def do_cd(self, args, _):
        where = [a for a in args if a is None or not a.startswith('-') or a == '-']
        self.cwd = os.path.expanduser('~') if not where else None if where[0] in (None, '-') else self.path(where[0])

    do_pushd = do_cd

    def do_source(self, args, _):
        if args:
            self._script(args[0])

    def do_trap(self, args, _):
        if len(args) > 1 and args[0] not in ('-', '', '-p', '-l'):
            self._text_of(args[:1], args[0])

    def do_popd(self, args, _):
        self.cwd = None

    def do_export(self, args, _):
        for word in args:
            match = ASSIGN.match(word) if word else None
            if match:
                self.vars[match.group(1)] = [word[match.end():]]

    do_declare = do_local = do_readonly = do_typeset = do_export

    def do_read(self, args, _):
        """What it reads is not in the text."""
        for word in _operands(args, {'-a', '-d', '-i', '-n', '-N', '-p', '-t', '-u'}):
            if word:
                self.vars[word] = [None]

    def do_tee(self, args, _):
        self.changed(*_operands(args))

    def do_rm(self, args, _):
        self.changed(*_operands(args))

    do_unlink = do_rm

    def do_touch(self, args, _):
        self.changed(*_operands(args, {'-d', '--date', '-r', '--reference', '-t'}))

    def do_truncate(self, args, _):
        self.changed(*_operands(args, {'-s', '--size', '-r', '--reference'}))

    def do_mkdir(self, args, _):
        """An empty folder changes nothing git keeps, but the one of a change says who created it."""
        for path in map(self.path, _operands(args, {'-m', '--mode'})):
            match = _CHANGE.fullmatch(path or '')
            if match and match.group(2) != 'archive' and (match.group(1) or '/', match.group(2)) not in self.found.created:
                self.found.created.append((match.group(1) or '/', match.group(2)))

    def do_dd(self, args, _):
        self.changed(*(a[3:] for a in args if a and a.startswith('of=')))

    def _copy(self, args, takes=()):
        """The targets of a command whose last operand, or `-t`, is where the others go. Returns its sources."""
        takes = {'-S', '--suffix', *takes}
        into = None
        for i, arg in enumerate(args):
            if arg in ('-t', '--target-directory'):
                into = args[i + 1] if i + 1 < len(args) else None
            elif arg and arg.startswith('--target-directory='):
                into = arg.partition('=')[2]
        sources = _operands(args, takes | {'-t', '--target-directory'})
        if into is None:
            if len(sources) < 2:
                return sources
            sources, into = sources[:-1], sources[-1]
            path = self.path(into)
            if path is None:
                self.found.missed('target')
                return sources
            if '-T' in args or not (into.endswith('/') or os.path.isdir(path)):
                self.changed(into)
                return sources
        for source in sources:
            if source is None or into is None:
                self.found.missed('target')
            if source and into:
                self.changed(os.path.join(into, os.path.basename(source.rstrip('/')) or '.'))
        return sources

    def do_cp(self, args, _):
        self._copy(args)

    def do_install(self, args, _):
        if not {'-d', '--directory'} & set(args):
            self._copy(args, {'-m', '--mode', '-o', '--owner', '-g', '--group'})

    def do_mv(self, args, _):
        self.changed(*self._copy(args))

    def do_ln(self, args, _):
        sources = self._copy(args)
        if len(sources) == 1 and len(_operands(args, {'-S', '--suffix', '-t'})) == 1 and '-t' not in args and sources[0]:
            self.changed(os.path.basename(sources[0]))

    def do_sed(self, args, _):
        inplace, script, files, i = False, False, [], 0
        while i < len(args):
            arg = args[i]
            i += 1
            if arg == '--':
                files += args[i:]
                break
            if arg is None or not arg.startswith('-') or arg == '-':
                files.append(arg)
            elif arg.startswith('--'):
                inplace = inplace or arg.split('=')[0] == '--in-place'
                if arg.split('=')[0] in ('--expression', '--file'):
                    script, i = True, i if '=' in arg else i + 1
                elif arg == '--line-length':
                    i += 1
            else:
                for n, letter in enumerate(arg[1:], 2):
                    if letter == 'i':
                        inplace = True
                        break
                    if letter in 'efl':
                        script = script or letter != 'l'
                        i += n == len(arg)
                        break
        if inplace:
            self.changed(*(files if script else files[1:]))

    def do_perl(self, args, _):
        inplace, script, i = False, False, 0
        while i < len(args) and args[i] and args[i].startswith('-') and args[i] != '-':
            arg = args[i]
            i += 1
            if arg == '--':
                break
            for n, letter in enumerate(arg[1:], 2):
                if letter == 'i':
                    inplace = True
                    break
                if letter in 'eE':
                    script = True
                    i += n == len(arg)
                    break
                if letter in 'IMmFCxD':
                    i += n == len(arg) and letter == 'I'
                    break
        if inplace:
            self.changed(*(args[i:] if script else args[i + 1:]))

    def do_find(self, args, _):
        roots = []
        for arg in args:
            if arg is None or arg.startswith(('-', '(', '!')):
                break
            roots.append(arg)
        names = [os.path.join(root, '*') for root in roots or ['.']]
        if '-delete' in args:
            self.changed(*names)
        for opt in ('-fprint', '-fprintf', '-fls'):
            if opt in args[:-1]:
                self.changed(args[args.index(opt) + 1])
        for i, arg in enumerate(args):
            if arg in ('-exec', '-execdir', '-ok', '-okdir'):
                rest = args[i + 1:]
                end = next((n for n, a in enumerate(rest) if a in (';', '+')), len(rest))
                for name in names:
                    self.argv([a and a.replace('{}', name) for a in rest[:end]])

    def do_patch(self, args, inputs):
        if '--dry-run' in args:
            return
        takes = {'-p', '--strip', '-i', '--input', '-d', '--directory', '-o', '--output', '-r', '--reject-file', '-B', '-z',
                 '-F', '-D', '-V', '-Y', '-g'}
        value = {a: args[i + 1] for i, a in enumerate(args[:-1]) if a in takes}
        for arg in args:
            if arg and arg.startswith('--') and '=' in arg:
                value[arg.split('=')[0]] = arg.split('=', 1)[1]
            elif arg and re.fullmatch(r'-[pidorF].+', arg):
                value[arg[:2]] = arg[2:]
        saved = self.cwd
        where = value.get('-d') or value.get('--directory')
        text = self._input(value.get('-i') or value.get('--input'), inputs)
        if where:
            self.cwd = self.path(where)
        files = _operands(args, takes)
        output = value.get('-o') or value.get('--output')
        if output or files:
            self.changed(output or files[0])
        else:
            strip = value.get('-p') or value.get('--strip')
            self.changed(*_patched(text, int(strip) if strip and strip.isdigit() else None, self.cwd))
        self.cwd = saved

    def _input(self, name, inputs):
        """The text a command reads: a file by its name, its heredoc, or the file sent to it."""
        for entry in () if name else inputs:
            if entry[0] in ('<<', '<<<'):
                return entry[1] if entry[0] == '<<' else ''
            name = next(iter(self.expand(entry[1])), None)
        path = self.path(name) if name else None
        try:
            with open(path, encoding='utf-8', errors='replace') as handle:
                return handle.read(MAX_PATCH)
        except (OSError, TypeError, ValueError):
            return ''

    # -------------------------------------------------------------------------------------------------------- others

    def do_openspec(self, args, _):
        words = _operands(args, {'--schema', '--description'})
        if words[:2] == ['new', 'change'] and len(words) > 2 and words[2] and self.cwd:
            self.found.created.append((self.cwd, words[2]))

    def do_npx(self, args, inputs):
        rest = [a for a in args if a is None or not a.startswith('-')]
        if rest and rest[0] and re.fullmatch(r'(?:@fission-ai/)?openspec(?:@.*)?', rest[0]):
            self.do_openspec(rest[1:], inputs)

    def do_supervisor_lock(self, args, _):
        self.found.lock_calls.append([a or '' for a in args])

    def do_python3(self, args, inputs):
        if args and args[0] and os.path.basename(args[0]) == 'supervisor-lock':
            self.do_supervisor_lock(args[1:], inputs)

    do_python = do_python3

    def do_git(self, args, inputs):
        saved, aliases = self.cwd, {}
        try:
            while args and args[0] and args[0].startswith('-'):
                if args[0] == '-C' and len(args) > 1:
                    self.cwd = self.path(args[1])
                elif args[0].startswith('--work-tree='):
                    self.cwd = self.path(args[0].partition('=')[2])
                elif args[0] == '-c' and len(args) > 1 and (args[1] or '').startswith('alias.') and '=' in args[1]:
                    aliases.update([args[1][len('alias.'):].split('=', 1)])
                args = args[2 if args[0] in ('-C', '-c', '--git-dir', '--work-tree', '--namespace') else 1:]
            if self.cwd and self.cwd not in self.found.folders:
                self.found.folders.append(self.cwd)
            if args and args[0] in aliases:
                self.alias(aliases[args[0]], args[1:], inputs)
                return
            self._ran('git', args, inputs)
            handler = getattr(self, 'git_' + (args[0] or '').replace('-', '_'), None) if args else None
            if handler:
                handler(self.matched(args[1:]), inputs)
        finally:
            self.cwd = saved

    def alias(self, value, args, inputs=()):
        """What a git alias runs: a shell text after `!`, else a git command."""
        if value.startswith('!'):
            self.text(value[1:] + ' ' + ' '.join(shlex.quote(a) if a else '"$?"' for a in args))
        else:
            self.do_git([*value.split(), *args], inputs)

    def git_rm(self, args, _):
        if not {'--cached', '-n', '--dry-run'} & set(args):
            self.changed(*_operands(args))

    def git_mv(self, args, _):
        if not {'-n', '--dry-run'} & set(args):
            self.changed(*self._copy(args))

    def git_apply(self, args, inputs):
        if {'--check', '--stat', '--numstat', '--summary', '--cached'} & set(args) and '--apply' not in args:
            return
        takes = {'-p', '-C', '--directory', '--exclude', '--include', '--whitespace', '--build-fake-ancestor'}
        self._apply(_operands(args, takes), args, inputs)

    def git_am(self, args, inputs):
        if not {'--abort', '--skip', '--quit', '--continue', '-r', '--resolved', '--show-current-patch'} & set(args):
            self._apply(_operands(args, {'-p', '-C', '--directory', '--patch-format'}), args, inputs)

    def _apply(self, files, args, inputs):
        top = (_git(self.cwd, 'rev-parse', '--show-toplevel') or '').strip() if self.cwd else ''
        if not top:
            return
        strip = next((a[2:] for a in args if a and re.fullmatch(r'-p\d+', a)), '1')
        under = next((a.partition('=')[2] for a in args if a and a.startswith('--directory=')), '')
        for name in files or [None]:
            for path in _patched(self._input(name, inputs), int(strip), None):
                self.changed(os.path.join(top, under, path))

    def git_cherry_pick(self, args, _):
        if {'--abort', '--skip', '--quit', '--continue'} & set(args) or not self.cwd:
            return
        commits = _operands(args, {'-m', '--mainline', '-s', '--strategy', '-X', '--strategy-option', '--cleanup'})
        if not commits or None in commits:
            return
        single = [] if any('..' in c for c in commits) else ['--no-walk']
        top = (_git(self.cwd, 'rev-parse', '--show-toplevel') or '').strip()
        names = _git(self.cwd, 'log', '-z', '--format=', '--name-only', *single, *commits, '--')
        self.changed(*(os.path.join(top, n.strip('\n')) for n in (names or '').split('\0') if top and n.strip('\n')))

    def git_add(self, args, _):
        """Nothing changes yet, but a commit of the same command will record it: at that time it is not staged."""
        paths, whole, tracked, forced, vague, i = [], False, False, False, False, 0
        while i < len(args):
            arg = args[i]
            i += 1
            if arg == '--':
                paths += args[i:]
                break
            if arg is None or not arg.startswith('-'):
                paths.append(arg)
                continue
            letters = set() if arg.startswith('--') else set(arg[1:])
            if arg in ('--dry-run', '--intent-to-add', '--refresh') or letters & set('nN'):
                return
            whole = whole or arg in ('--all', '--no-ignore-removal') or 'A' in letters
            tracked = tracked or arg in ('--update', '--renormalize', '--patch', '--interactive', '--edit') \
                or bool(letters & set('upie'))
            forced = forced or arg == '--force' or 'f' in letters
            if arg.split('=')[0] == FROM_FILE:
                vague, i = True, i + (arg == FROM_FILE)
        if paths or whole or tracked or vague:
            vague = vague or not self.cwd or None in paths
            self.added.append(Added(self.cwd, () if vague else _pathspecs(paths), tracked, forced and not vague, vague))

    git_stage = git_add

    def git_commit(self, args, _):
        takes = {'-m', '--message', '-F', '--file', '-C', '--reuse-message', '-c', '--reedit-message', '--author', '--date', '-t',
                 '--template', '--fixup', '--squash', '--trailer', '--cleanup', FROM_FILE}
        everything, amend, include, vague, paths, i = False, False, False, False, [], 0
        while i < len(args):
            arg = args[i]
            i += 1
            if arg == '--':
                paths += args[i:]
                break
            if arg is None or not arg.startswith('-'):
                paths.append(arg)
            elif arg.startswith('--'):
                if arg == '--dry-run':
                    return
                everything, amend = everything or arg == '--all', amend or arg == '--amend'
                include = include or arg == '--include'
                vague = vague or arg.split('=')[0] == FROM_FILE
                i += arg in takes
            else:
                for n, letter in enumerate(arg[1:], 2):
                    everything, include = everything or letter == 'a', include or letter == 'i'
                    if letter in 'mFCct':
                        i += n == len(arg)
                        break
                    if letter in 'uS':
                        break
        if vague or None in paths:
            everything, vague, paths = True, True, []
        if self.cwd:
            vague = vague or (include or not paths) and any(one.vague for one in self.added)
            self.found.commits.append(Commit(self.cwd, everything, amend, _pathspecs(paths), include, tuple(self.added), vague))


FROM_FILE = '--pathspec-from-file'


def _few(values):
    """These values, or the first ones and a None that says there were more."""
    return values if len(values) <= MAX_ALTERNATIVES else values[:MAX_ALTERNATIVES - 1] + [None]


def _option(parts):
    """An option whose value is not known (`-m"$(cat text)"`) is still an option, with a value that names nothing. None for
    any other word."""
    head = ''.join(part[1] for part in itertools.takewhile(lambda part: part[0] == 'text', parts))
    return head + '\0' if head.startswith('-') else None


def _xargs(args):
    """The command `xargs` runs, with None where the names it reads go."""
    mark, i = None, 0
    while i < len(args) and args[i] and args[i].startswith('-') and args[i] != '--':
        arg = args[i]
        i += 1
        short = re.fullmatch(r'-[0rtpxo]*([nLPIdEsa])(.*)', arg, re.S)
        value = short.group(2) if short else ''
        if arg in XARGS_TAKES or short and not value:
            value = args[i] if i < len(args) else None
            i += 1
        if short and short.group(1) == 'I':
            mark = value or '{}'
        elif re.match(r'-[0rtpxo]*i', arg):
            mark = arg.partition('i')[2] or '{}'
        elif arg.split('=')[0] == '--replace':
            mark = arg.partition('=')[2] or '{}'
    argv = args[i + (args[i:i + 1] == ['--']):]
    if not mark:
        return argv and [*argv, None]
    if any(word and os.path.basename(word) in SHELLS for word in argv):
        return [word and word.replace(mark, '$?') for word in argv]     # in a script: a value the shell alone knows
    return [None if word and mark in word else word for word in argv]


def _pathspecs(words):
    """The operands git can be given as they are: from the same folder they mean the same."""
    return tuple(word for word in words if word and '\0' not in word)


def _operands(args, takes=()):
    """The arguments that are neither options nor the value of one in `takes`."""
    out, i = [], 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == '--':
            return out + args[i:]
        if arg is not None and arg.startswith('-') and arg != '-':
            i += arg in takes
            continue
        out.append(arg)
    return out


def _patched(text, strip, folder):
    """The files a patch changes, with `strip` leading folders taken away (as `patch` guesses them when None)."""
    out = []
    names = re.findall(r'^(?:---|\+\+\+) ("?)([^\t\n"]+)\1', text or '', re.M)
    names += [('', n) for n in re.findall(r'^rename (?:from|to) (.+)$', text or '', re.M)]
    renamed = len(re.findall(r'^rename (?:from|to) ', text or '', re.M))
    for n, (_quote, name) in enumerate(names):
        name = name.strip()
        if name == '/dev/null':
            continue
        if n >= len(names) - renamed:
            cut = name
        elif strip is None:
            tries = [name, name.partition('/')[2], os.path.basename(name)]
            cut = next((t for t in tries if t and folder and os.path.exists(os.path.join(folder, t))), tries[1] or name)
        else:
            cut = '/'.join(name.split('/')[strip:])
        if cut and cut not in out:
            out.append(cut)
    return out


# ---------------------------------------------------------------------------------------------------------------- git

def _git(folder, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env['GIT_OPTIONAL_LOCKS'] = '0'
    try:
        done = subprocess.run(['git', '-C', folder, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, timeout=5, env=env)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return done.stdout.decode('utf-8', 'surrogateescape') if done.returncode == 0 else None


def committed(commit):
    """The absolute paths a `git commit` would record. One that ends a merge counts only what differs from both sides,
    because the rest was already committed; an amend, only what it adds."""
    top = (_git(commit.folder, 'rev-parse', '--show-toplevel') or '').strip()
    if not top:
        return []

    def names(*args, folder=commit.folder):
        return {n for n in (_git(folder, 'diff', '-z', '--no-renames', '--no-ext-diff', '--name-only', *args)
                            or '').split('\0') if n}

    def untracked(folder, paths, ignored=False):
        listed = _git(folder, 'ls-files', '-o', '-z', '--full-name', *(() if ignored else ('--exclude-standard',)), '--', *paths)
        return {n.rstrip('/') for n in (listed or '').split('\0') if n}      # a repository inside ends in a slash
    head = 'HEAD' if _git(commit.folder, 'rev-parse', '-q', '--verify', 'HEAD') else _EMPTY_TREE
    added, fresh = set(), set()
    for one in commit.added:
        if one.folder not in (None, commit.folder) \
                and (_git(one.folder, 'rev-parse', '--show-toplevel') or '').strip() != top:
            continue
        folder = one.folder if one.paths else top
        added |= names(head, '--', *one.paths, folder=folder)
        fresh |= set() if one.tracked else untracked(folder, one.paths, one.forced)
    if commit.paths and not commit.include:
        return sorted(os.path.join(top, name) for name in names(head, '--', *commit.paths) | (
            fresh and fresh & untracked(commit.folder, commit.paths, True)))
    staged = names(head) if commit.all else names('--cached', head)
    if _git(commit.folder, 'rev-parse', '-q', '--verify', 'MERGE_HEAD'):
        # a conflict that is still open is judged as the file is now: this command has to add it, or git refuses
        staged &= names('MERGE_HEAD') if commit.all else names('--cached', 'MERGE_HEAD') - names('--diff-filter=U')
        added &= names('MERGE_HEAD') if added else added
    if commit.paths:
        added |= names(head, '--', *commit.paths)
    return sorted(os.path.join(top, name) for name in staged | added | fresh)


_EMPTY_TREE = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'


class _ScriptWalk(_Walk):
    """A file with its arguments: of a `case` only the branch they choose, and a function only when it is called. Many scripts
    hold in one file several commands that have nothing to do with each other. What is not known is read whole."""
    DIR = r'dirname\s+(?:--\s+)?"?(?:\$0|\$\{(?:BASH_SOURCE(?:\[0\])?(?::-\$0)?|0)\})"?'
    HERE = re.compile(rf'{DIR}|cd\s+(?:-P\s+|--\s+)?"?\$\({DIR}\)(?P<more>/[\w./-]*)?"?[^&;|]*(?:&&|;)\s*pwd(?:\s+-P)?')

    def __init__(self, cwd, path, args):
        super().__init__(cwd)
        self.file, self.functions, self.calls, self.sourced = path, {}, 0, {path}
        self.place(args)

    def place(self, args):
        """Its positional arguments; None when they are not known."""
        self.args = args
        for n in range(1, 10):
            if args is None:
                self.vars.pop(str(n), None)
            else:
                self.vars[str(n)] = [args[n - 1] if n <= len(args) else '']

    def _commands(self, tokens):
        words, targets, inputs, stack, i = [], [], [], [], 0
        while i < len(tokens):
            token = tokens[i]
            if token[0] == 'word' and all(_plain(word) in KEYWORDS for word in words):
                plain = _plain(token[1])
                if plain in ('while', 'until') and self.args:       # it goes through them: each may be the first
                    for n in range(1, 10):
                        self.vars[str(n)] = _few([*self.args, ''])
                end = self._function(tokens, i, plain) or plain == 'case' and self._case(tokens, i)
                if end:
                    i = end
                    continue
            i += 1
            if token[0] == 'word':
                words.append(token[1])
            elif token[0] == 'to':
                (targets if token[1] in WRITING else inputs).append(token[1:] if token[1] != '<<' else ('<<', *token[2]))
            else:
                self._command(words, targets, inputs)
                words, targets, inputs = [], [], []
                if token[1] == '(':
                    stack.append((self.cwd, dict(self.vars)))
                elif token[1] == ')' and stack:
                    self.cwd, self.vars = stack.pop()
        self._command(words, targets, inputs)

    @staticmethod
    def _skip(tokens, i, *ops):
        while i < len(tokens) and tokens[i][0] == 'op' and tokens[i][1] in ops:
            i += 1
        return i

    @staticmethod
    def _closes(tokens, i, opened, closed, ends=()):
        """Where the block that begins at `i` ends: its closing word, or one of the operators `ends` outside a nested one."""
        depth, start = 0, True
        while i < len(tokens):
            token = tokens[i]
            word = _plain(token[1]) if token[0] == 'word' else None
            if start and word == opened:
                depth += 1
            elif start and word == closed:
                if not depth:
                    return i
                depth -= 1
            elif token[0] == 'op' and token[1] in ends and not depth:
                return i
            start = token[0] == 'op' or token[0] == 'word' and start and word in KEYWORDS
            i += 1
        return None

    def _function(self, tokens, i, plain):
        """Keep the body of the function that begins here, and where it ends; None when none does."""
        ops = [token[1] if token[0] == 'op' else None for token in tokens[i + 1:i + 4]]
        if plain == 'function' and tokens[i + 1:] and tokens[i + 1][0] == 'word':
            name, at = _plain(tokens[i + 1][1]), i + 4 if ops[1:3] == ['(', ')'] else i + 2
        elif plain and ops[:2] == ['(', ')']:
            name, at = plain, i + 3
        else:
            return None
        at = self._skip(tokens, at, '\n')
        if not name or at >= len(tokens) or tokens[at][0] != 'word' or _plain(tokens[at][1]) != '{':
            return None
        end = self._closes(tokens, at + 1, '{', '}')
        if end is None:
            return None
        self.functions[name] = tokens[at + 1:end]
        return end + 1

    def _case(self, tokens, i):
        """Read the branches of a `case` that its word can take, and where it ends; None when it is not one."""
        at = self._skip(tokens, i + 2, '\n')
        if at >= len(tokens) or tokens[i + 1][0] != 'word' or tokens[at][0] != 'word' or _plain(tokens[at][1]) != 'in':
            return None
        values, left = self.expand(tokens[i + 1][1], later=True), {}
        at, through = at + 1, False
        while True:
            at = self._skip(tokens, at, '\n', '(')
            if at >= len(tokens):
                return at
            if tokens[at][0] == 'word' and _plain(tokens[at][1]) == 'esac':
                return at + 1
            patterns = []
            while at < len(tokens) and tokens[at] != ('op', ')'):
                patterns += [_plain(tokens[at][1])] if tokens[at][0] == 'word' else []
                at += 1
            end = self._closes(tokens, at + 1, 'case', 'esac', (';;', ';&', ';;&'))
            end = len(tokens) if end is None else end
            taken = [n for n, value in enumerate(values) if n not in left and (
                value is None or any(one is None or fnmatch.fnmatchcase(value, one) for one in patterns))]
            if taken or through:
                saved = self.cwd, dict(self.vars)
                self._commands(tokens[at + 1:end])
                if len(values) > 1 or values[0] is None:
                    self.cwd, self.vars = saved         # another branch may be the one
            ends = tokens[end][1] if end < len(tokens) and tokens[end][0] == 'op' else ''
            through = ends == ';&' and bool(taken or through)
            # a value takes one branch: not when it is unknown, nor after a pattern that is not
            left.update({n: True for n in taken if values[n] is not None and None not in patterns and ends != ';;&'})
            at = end + 1 if ends else end

    def expand(self, parts, later=False):
        solid = [part for part in parts if part != ('text', '', True)]
        if solid == [('args',)] and self.args is not None:
            return list(self.args)
        if len(solid) == 1 and solid[0][0] == 'var' and solid[0][2] and solid[0][1].isdigit() and self.vars.get(solid[0][1]) == ['']:
            return [None if '$' in solid[0][2] else solid[0][2]]
        return super().expand(parts, later)

    def _folder_of(self, part):
        here = self.HERE.fullmatch(part[1].strip()) if part[0] == 'run' and self.file else None
        return [os.path.normpath(os.path.dirname(self.file) + (here.group('more') or ''))] if here else super()._folder_of(part)

    def argv(self, argv, inputs=()):
        if argv and argv[0] in self.functions:
            self.calls += 1
            if self.depth >= MAX_DEPTH or self.calls > MAX_CALLS:
                self.found.missed('depth')
                return
            kept, self.depth = (self.args, {str(n): self.vars.get(str(n)) for n in range(1, 10)}), self.depth + 1
            try:
                self.place(argv[1:])
                self._commands(self.functions[argv[0]])
            finally:
                self.depth -= 1
                self.args = kept[0]
                self.vars.update(kept[1])
            return
        if argv and argv[0] == 'shift' and self.args is not None:
            count = int(argv[1]) if argv[1:] and (argv[1] or '').isdigit() else 1
            if len(self.vars.get('1') or []) < 2:                   # not inside a loop
                self.place(self.args[count:])
            return
        if argv and argv[0] == 'set' and '--' in argv:
            self.place(argv[argv.index('--') + 1:])
            return
        super().argv(argv, inputs)

    def do_source(self, args, inputs):
        """What it defines is used here, so it is read here."""
        path = self.path(args[0]) if args else None
        text = text_of(path) if path and path not in self.sourced and os.path.dirname(path) != SCRIPTS else None
        if text is None:
            super().do_source(args, inputs)
            return
        self.sourced.add(path)
        file, self.file = self.file, path
        try:
            self.text(text)
        finally:
            self.file = file


def changes(command, cwd):
    """The `Found` of a shell command started in `cwd`."""
    return _read(_Walk(os.path.abspath(cwd) if cwd else None), command)


_LAST = []          # the event read last and its Found: two controls of one hook ask for the same one


def of_event(event):
    """The `Found` of the command of a hook event. Whoever asks reads it and does not change it."""
    if not _LAST or _LAST[0] is not event:
        given = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
        _LAST[:] = event, changes(given.get('command'), given.get('cwd') or event.get('cwd'))
    return _LAST[1]


def _read(walk, command):
    if isinstance(command, str) and len(command) > MAX_TEXT:
        walk.found.missed('long')
    elif isinstance(command, str) and command.strip():
        try:
            walk.text(command)
        except (_Bad, RecursionError):
            walk.found.missed('syntax')     # the shell would refuse it too, or nobody writes it by hand; what was read counts
    return walk.found


def of_script(path, cwd, given=True, text=None, args=None):
    """The `Found` of a shell file run in `cwd`, or None when it cannot be read or is not a shell text. `given`: a shell was
    given it, so it is one; otherwise its first line or its name has to say so. `text`: what it holds, when it is known.
    `args`: what it is given, None when that is not known."""
    if text is None:
        text = text_of(path)
    if text is None:
        return None
    first = text.split('\n', 1)[0]
    if first.startswith('#!'):
        words = [os.path.basename(word) for word in first[2:].split() if not word.startswith('-')]
        shell = bool(SHELLS & set(words[:2]))
    else:
        shell = str(path).endswith(('.sh', '.bash'))
    return _read(_ScriptWalk(os.path.abspath(cwd) if cwd else None, path, args), text) if given or shell else None


def text_of(path):
    """The text of a program, or None when it cannot be read, is too long or is not text."""
    try:
        if not os.path.isfile(path):        # a pipe would be waited for
            return None
        with open(path, 'rb') as fh:
            data = fh.read(MAX_TEXT + 1)
    except (OSError, ValueError, TypeError):
        return None
    return None if len(data) > MAX_TEXT or b'\0' in data else data.decode('utf-8', 'replace')
