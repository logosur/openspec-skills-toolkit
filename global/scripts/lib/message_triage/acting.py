"""Which tool calls wait for the version of an order (MT10), and which never do (MT13)."""
import os
import re
import tempfile

from supervisor import child_skills, shell_writes

from . import texts

FILE_TOOLS = {'Write': 'file_path', 'Edit': 'file_path', 'MultiEdit': 'file_path', 'NotebookEdit': 'notebook_path'}
GIT_STATE = ('MERGE_HEAD', 'rebase-merge', 'rebase-apply', 'CHERRY_PICK_HEAD', 'REVERT_HEAD')
MESSAGES = {'mcp__ccd_session_mgmt__send_message'}         # a message to another session is never held
VOTERS = {'Agent', 'Task'}

# Of a shell command. A command is free only when every part of it is one of these; anything else waits.
_SEPARATORS = {'&&', '||', '|', '|&', '&', ';', ';;', ';&', ';;&', '(', ')', '\n'}
_READS = frozenset('''basename cat cd cmp column comm cut date df diff dirname du echo egrep false fgrep file grep head
    hostname id jq less ls md5sum nl more pgrep printenv printf ps pwd readlink realpath rev rg sha1sum sha256sum sleep
    stat tac tail test tr tree true type uname wc which whoami [ :'''.split())
_GIT_READS = frozenset('''blame cat-file describe diff fetch for-each-ref grep log ls-files ls-remote merge-base rev-list
    rev-parse shortlog show status'''.split())
_GIT_RELEASES = frozenset('merge rebase cherry-pick revert push'.split())
_GIT_WRITING_OPTIONS = ('--output', '-O', '--open-files-in-pager', '--upload-pack', '--exec', '--ext-diff')
_RUNNERS = {'make', 'ddev', 'composer', 'npm', 'yarn', 'pnpm', 'bash', 'sh'}
_OWN = frozenset('hydrate reason brief show answered status report on off mode purge'.split())    # the switch guards the last
_MAKES = {'mkdir', 'touch', 'tee'}                          # what writing the version of an order takes
RELEASE = 'release'                                         # what a command that publishes is, for its own log file
_UNSAFE_NAMES = re.compile(r'^(?:PATH|BASH_ENV|ENV|IFS|(?:LD|GIT)_\w*)=')
_ADDRESS = r'(?:\d+|\$|/(?:[^/\\]|\\.)*/)'
_PRINT = rf'\s*(?:{_ADDRESS}(?:,{_ADDRESS})?)?\s*!?\s*[pdq=]\s*'
_PRINTS = re.compile(rf'{_PRINT}(?:;{_PRINT})*')            # a sed script that only prints or deletes from what it shows
_SUBSTITUTES = re.compile(r's([^\\\w\s])(?:(?!\1)[^\\]|\\.)*\1(?:(?!\1)[^\\]|\\.)*\1[gpiI0-9]*')
# options that make a reading command run or write something
_NOT_WITH = {'rg': ('--pre', '--hostname-bin'), 'less': ('-o', '-O', '--log-file'), 'date': ('-s', '--set'),
             'file': ('-C', '--compile'), 'tree': ('-o',), 'sort': ('-o', '--output', '--compress-program')}


_SED_FLAGS = frozenset('nErsuz')         # short options of sed that only change what it shows
_SED_LONG = frozenset('--quiet --silent --regexp-extended --separate --unbuffered --null-data --posix --debug'.split())


def _writes_with(args, options):
    """True when a word turns one of those options on, however it is written: bundled with others («-uo») or a long one
    cut short («--out=»)."""
    letters = {one[1] for one in options if not one.startswith('--')}
    longs = [one for one in options if one.startswith('--')]
    for one in args:
        if one is None or not one.startswith('-') or one == '-':
            continue
        if one.startswith('--'):
            name = one.split('=')[0]
            if len(name) > 2 and any(long.startswith(name) or name.startswith(long) for long in longs):
                return True
        elif letters.intersection(one[1:]):
            return True
    return False


def shell_command(tool, tool_input):
    """The command line of a tool that runs one, else None."""
    if tool in ('Bash', 'Monitor') or (tool.startswith('mcp__') and tool.endswith('__run_in_terminal')):
        command = tool_input.get('command')
        return command if isinstance(command, str) else ''
    return None


def checkout_of(path):
    """(folder of the checkout, its git directory) that `path` is in, or (None, None)."""
    here = os.path.realpath(path)
    while True:
        dot = os.path.join(here, '.git')
        if os.path.isdir(dot):
            return here, dot
        if os.path.isfile(dot):
            try:
                with open(dot, encoding='utf-8') as fh:
                    pointed = fh.read().partition('gitdir:')[2].strip()
            except OSError:
                pointed = ''
            return here, os.path.join(here, pointed) if pointed else None
        if here == os.path.dirname(here):
            return None, None
        here = os.path.dirname(here)


def mid_operation(folder):
    gitdir = checkout_of(folder)[1] if folder else None
    return bool(gitdir) and any(os.path.exists(os.path.join(gitdir, name)) for name in GIT_STATE)


def inside(path, folder):
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def exempt(path, scratch):
    """True for a path whose writing is not an acting call: an OpenSpec change, the scratch folder, a temporary file
    outside every checkout, a device."""
    real = os.path.realpath(path)
    if '/openspec/changes/' in real or real.startswith('/dev/'):
        return True
    if scratch and inside(real, os.path.realpath(scratch)):
        return True
    return inside(real, os.path.realpath(tempfile.gettempdir())) and checkout_of(real)[0] is None


class _Shell:
    """Whether a command only reads, releases, runs the piece's own command or writes where no order is needed."""

    def __init__(self, cwd, scratch):
        self.cwd, self.scratch, self.depth = cwd, scratch, 0

    def free(self, text):
        if self.depth > 4:
            return False
        self.depth += 1
        try:
            return all(self._segment(words, redirects) for words, redirects in self._segments(shell_writes._tokens(text)))
        except (ValueError, RecursionError):
            return False                                    # a text that cannot be read may do anything
        finally:
            self.depth -= 1

    @staticmethod
    def _segments(tokens):
        words, redirects = [], []
        for token in tokens:
            if token[0] == 'op' and token[1] in _SEPARATORS:
                yield words, redirects
                words, redirects = [], []
            elif token[0] == 'word':
                words.append(token[1])
            elif token[0] == 'to':
                redirects.append(token[1:])
            else:
                raise ValueError(token[1])
        yield words, redirects

    def _value(self, parts):
        """The text of a word, None when it depends on a variable; what it substitutes has to be free too."""
        for part in parts:
            if part[0] == 'run' and not self.free(part[1]):
                raise ValueError('a substitution that acts')
        value = shell_writes._plain(parts)
        return None if value is None else value

    def _writable(self, value):
        if value is None or any(c in value for c in '*?['):
            return False
        value = os.path.expanduser(value)
        if not os.path.isabs(value):
            if not self.cwd:
                return False
            value = os.path.join(self.cwd, value)
        return exempt(value, self.scratch)

    def _segment(self, parts, redirects):
        words = []
        for one in parts:
            value = self._value(one)
            if value is None and one and one[0][0] == 'text' and shell_writes.ASSIGN.match(one[0][1]):
                value = one[0][1]                           # an assignment stays one, whatever it assigns
            words.append(value)
        kind = self._command(words)
        for operator, target in redirects:
            if operator == '<<':
                body, expands = target
                if expands and ('$(' in body or '`' in body):
                    return False
                continue
            value = self._value(target)
            if operator == '>&' and value is not None and (value.isdigit() or value == '-'):
                continue
            if operator in shell_writes.WRITING and not self._writable(value):
                if kind != RELEASE or not str(value).endswith('.log'):
                    return False
        return bool(kind)

    def _command(self, words):
        while words and words[0] in shell_writes.KEYWORDS:
            words = words[1:]
        while words and words[0] is not None and shell_writes.ASSIGN.match(words[0]):
            if _UNSAFE_NAMES.match(words[0]):
                return False
            words = words[1:]
        words = self._unwrapped(words)
        if not words:
            return True
        if words[0] is None:
            return False
        name, args = os.path.basename(words[0]), words[1:]
        if self._own(words):
            return True
        if words[0] != name and not words[0].startswith(('/bin/', '/usr/bin/', '/usr/local/bin/')):
            return self._release_script(words[0])           # a program named by a path is not the tool of that name
        if name == 'git':
            return self._git(args)
        if name == 'gh':
            if args[:2] == ['pr', 'merge']:
                return RELEASE
            return args[:2] in (['pr', 'view'], ['pr', 'list'], ['pr', 'checks'], ['pr', 'diff'], ['pr', 'status'],
                                ['run', 'view'], ['run', 'list'], ['run', 'watch'], ['issue', 'view'], ['issue', 'list'])
        if name in _RUNNERS:
            return self._release_target(name, args)
        if 'deploy' in name:
            return self._release_script(words[0])
        if name == 'find':
            return not any(one is None or one.startswith(('-delete', '-exec', '-ok', '-fprint', '-fls')) for one in args)
        if name == 'sed':
            return self._sed(args)
        if name in _MAKES:
            targets = [one for one in args if one is None or not one.startswith('-')]
            return all(self._writable(one) for one in targets)
        if name in _NOT_WITH and _writes_with(args, _NOT_WITH[name]):
            return False
        if name == 'uniq':
            return len([one for one in args if one is None or not one.startswith('-')]) < 2
        if name == 'sort':
            return True
        if name == 'cd':
            plain = [one for one in args if one is None or not one.startswith('-')]
            target = plain[0] if plain else '~'
            if target is None or target == '-' or not self.cwd:
                self.cwd = None
            else:
                self.cwd = os.path.normpath(os.path.join(self.cwd, os.path.expanduser(target)))
            return True
        return name in _READS

    @staticmethod
    def _unwrapped(words):
        """The words without the wrappers that only run the rest of the line."""
        while words and words[0] is not None:
            name = os.path.basename(words[0])
            if name == 'heavy-job' and words[1:2] == ['run'] and '--' in words:
                words = words[words.index('--') + 1:]
                continue
            if name not in shell_writes.WRAPPERS or name == 'sudo':
                break
            takes, operands = shell_writes.WRAPPERS[name]
            at = 1
            while at < len(words) and words[at] is not None and words[at].startswith('-'):
                if name == 'command' and words[at] in ('-v', '-V'):
                    return []
                if name == 'env' and words[at] in ('-S', '--split-string'):
                    return [None]
                at += 2 if words[at] in takes else 1
            while name == 'env' and at < len(words) and words[at] is not None and shell_writes.ASSIGN.match(words[at]):
                if _UNSAFE_NAMES.match(words[at]):
                    return [None]
                at += 1
            words = words[at + operands:]
        return words

    def _own(self, words):
        """The command of the piece, at its own place, run directly or with python."""
        if os.path.basename(words[0]).startswith('python') and len(words) > 1:
            words = words[1:]
        if words[0] is None or os.path.basename(words[0]) != 'message-triage':
            return False
        mine = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'message-triage')
        known = {os.path.realpath(mine), os.path.realpath(os.path.expanduser(texts.COMMAND))}
        if words[0] != 'message-triage' and os.path.realpath(os.path.expanduser(words[0])) not in known:
            return False
        action = next((one for one in words[1:] if one is None or not one.startswith('-')), None)
        return action in _OWN

    def _release_script(self, path):
        """A deploy script of the project: by its name, and not one the session could write without a version."""
        return RELEASE if 'deploy' in os.path.basename(path) and not self._writable(path) else False

    def _release_target(self, name, args):
        if name in ('bash', 'sh'):
            return bool(args) and args[0] is not None and not args[0].startswith('-') and self._release_script(args[0])
        skip, found = False, None
        for one in args:
            if skip:
                skip = False
            elif one is None:
                return False
            elif one in ('-C', '-f', '--directory', '--file', '--prefix', '--dir'):
                skip = True
            elif not one.startswith('-') and not shell_writes.ASSIGN.match(one) and one != 'run':
                found = one
                break
        return RELEASE if found and 'deploy' in found else False

    def _git(self, args):
        configured = False
        while args and args[0] is not None and args[0].startswith('-'):
            if args[0] in ('-C', '-c'):
                configured = configured or args[0] == '-c'
                args = args[2:]
            else:
                configured = configured or args[0].startswith(('--exec-path=', '--config-env'))
                args = args[1:]
        if not args or args[0] is None:
            return False
        verb, rest = args[0], args[1:]
        if verb in _GIT_RELEASES:
            return RELEASE
        if configured or _writes_with(rest, _GIT_WRITING_OPTIONS):
            return False
        if verb in _GIT_READS:
            return True
        plain = [one for one in rest if one is None or not one.startswith('-')]
        if verb == 'branch':
            return not plain and not any(one in ('-d', '-D', '-m', '-M', '-c', '-C', '-f', '-u', '--delete', '--move',
                                                 '--copy', '--force', '--unset-upstream', '--edit-description')
                                         or one.startswith('--set-upstream') for one in rest)
        if verb == 'tag':
            return not rest or rest[0] in ('-l', '--list')
        if verb == 'remote':
            return not plain or plain[0] in ('show', 'get-url')
        if verb in ('stash', 'worktree'):
            return rest[:1] == ['list']
        if verb == 'config':
            return any(one in ('--get', '--get-all', '--get-regexp', '--list', '-l') for one in rest)
        return False

    def _sed(self, args):
        scripts, explicit, expect = [], False, False
        for one in args:
            if one is None:
                return False
            if expect:
                scripts, expect = scripts + [one], False
            elif one == '--expression' or (one.startswith('-') and one[-1:] == 'e' and not one.startswith('--')
                                           and _SED_FLAGS.issuperset(one[1:-1])):
                explicit = expect = True
            elif one.startswith('--'):
                if one not in _SED_LONG:                    # also one cut short: «--in-pl»
                    return False
            elif one.startswith('-'):
                if not _SED_FLAGS.issuperset(one[1:]):
                    return False
            elif not explicit and not scripts:
                scripts.append(one)
        return bool(scripts) and all(_PRINTS.fullmatch(one) or _SUBSTITUTES.fullmatch(one) for one in scripts)


def acting(tool, tool_input, cwd, scratch, briefs=()):
    """{'paths': changed files that count, 'commits': bool} of a call that waits for a version, else None. `briefs` are
    the texts the voters of an order are launched with: launching one with exactly that text is free."""
    cwd = cwd if isinstance(cwd, str) else os.getcwd()
    given = tool_input if isinstance(tool_input, dict) else {}
    paths, commits = [], False
    command = shell_command(tool, given)
    if tool in FILE_TOOLS:
        path = given.get(FILE_TOOLS[tool])
        paths = [os.path.join(cwd, path)] if isinstance(path, str) and path else []
        paths = [one for one in paths if not exempt(one, scratch)]
        if not paths:
            return None
    elif command is not None:
        if not command.strip() or _Shell(cwd, scratch).free(command):
            return None
        found = shell_writes.changes(command, cwd)
        paths, commits = [one for one in found.paths if not exempt(one, scratch)], bool(found.commits)
    elif tool in MESSAGES or not child_skills.holds(tool):
        return None
    elif tool in VOTERS and str(given.get('prompt', '')).strip() in {one.strip() for one in briefs}:
        return None
    if any(mid_operation(folder) for folder in [cwd] + [os.path.dirname(one) for one in paths]):
        return None
    return {'paths': paths, 'commits': commits}
