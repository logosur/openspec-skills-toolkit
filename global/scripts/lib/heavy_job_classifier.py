"""Classifier of heavy development commands, shared by heavy-job and heavy-job-gate.

Is this command line heavy, of which kind, and which pool does it take? It reads the command and, besides, only
small files the command names: the directory a test runner targets (to count its test files), a shell script the
command executes (at most SCRIPT_MAX_BYTES, to judge its own commands) and the project's cloud recipe
(`.claude/cloud-tests.json`, whose `local_commands` are heavy), plus the package.json and the Makefile a
`npm run X` or `make X` resolves through (kind `app-build`). No state, no /proc, no config.

Compatibility rule (design heavy-job-io-admission D10): the installer writes `lib/` before the scripts, so an old script
may briefly meet new modules. A name this module exports is removed or renamed only one release after the scripts
stopped using it; new names are additive.

Kind `app-build`: a command that produces an app artifact (an APK, an AAB, an IPA, a native build). Apps are built
in the cloud, never on this machine; heavy-job-gate and heavy-job refuse it. It is judged by `find_app_build`,
which also looks inside `heavy-job run|hold` and inside scripts that gate themselves, because a slot does not make
a local build acceptable.
"""
import ast
import fnmatch
import functools
import glob
import os
import re
import shlex
import warnings

MAX_DEPTH = 8
# Two pools (see "Pools" in the heavy-job docstring). The cpu pool keeps the historical files.
CPU_POOL = 'cpu'
LIGHT_POOL = 'light'
STACK = 'stack'     # a container start (`ddev start`, `docker compose up`, `docker run` without --rm): see `find_stack_start`
LIGHT_KINDS = {'install', 'typecheck', 'lint', 'light', STACK}
# Single-process (or very fast) tools only. phpstan and psalm start a worker per core: see STATIC.
TYPECHECK_TOOLS = {'tsc', 'vue-tsc', 'tsgo', 'mypy', 'pyright'}
LIGHT_TOOLS = TYPECHECK_TOOLS | {'eslint', 'prettier', 'stylelint', 'biome', 'oxlint', 'phpcs', 'phpcbf',
                                 'php-cs-fixer', 'ruff', 'flake8', 'pylint', 'black', 'isort', 'shellcheck'}
# The PHP analysers use every core, so a run over the project is heavy (`heavy-job run`, like an install), but it neither
# compiles nor runs tests: it takes the rest group, where the processor rule holds it (`uses_every_core`). Its kind says so.
STATIC = 'lint'
STATIC_TOOLS = ('phpstan', 'psalm')
STATIC_NAME_RE = re.compile(r'^(phpstan|psalm|stan)([:_-].+)?$')     # a composer script, a make target
STATIC_OTHER_WORDS = {'install', 'setup', 'init', 'download', 'clear', 'clean', 'help', 'version'}
STATIC_NO_RUN = {'--version', '-V', '--help', '-h', '--init', '--clear-cache', '--clear-global-cache', 'list', 'help',
                 'clear-result-cache', 'dump-parameters', 'diagnose', 'completion', 'worker', 'fixer:worker'}
STATIC_VALUE_OPTS = {'-b', '--generate-baseline', '-c', '--configuration', '--config', '-l', '--level', '-a', '--autoload-file', '--memory-limit',
                     '--error-format', '--output-format', '--threads', '--report', '-r', '--root', '--set-baseline',
                     '--use-baseline', '--php-version'}
# The calls of a Python program that start another one, from `subprocess`, `os` and `asyncio` (or a helper named like them).
PYTHON_RUNS = {'run', 'call', 'check_call', 'check_output', 'getoutput', 'getstatusoutput', 'Popen', 'system', 'popen',
               'create_subprocess_exec', 'create_subprocess_shell', 'execl', 'execlp', 'execv', 'execvp'}
DOCKER_RUN_VALUE_OPTS = {'-v', '--volume', '-w', '--workdir', '-e', '--env', '--env-file', '-u', '--user', '--name',
                         '--network', '--net', '--entrypoint', '-p', '--publish', '--mount', '--platform', '-m', '--memory',
                         '--memory-swap', '--cpus', '--cpuset-cpus', '-l', '--label', '--add-host', '-h', '--hostname',
                         '--tmpfs', '--pull', '--ulimit', '--cap-add', '--cap-drop', '--security-opt', '--shm-size',
                         '--group-add', '--volumes-from', '--log-driver', '--gpus', '--device', '--dns', '--ipc', '--pid'}
LIGHT_SCRIPT_RE = re.compile(r'^(typecheck|type-check|types|tsc|lint|lint:[a-z0-9:-]+|format|format:check|'
                             r'prettier|eslint|stylelint)$')
LIGHT_MAKE_RE = re.compile(r'^(lint|lint-[a-z0-9-]+|typecheck|type-check|types|format|fmt)$')
# Simple commands that do nothing heavy by themselves: `bash -lc "cd x && npx tsc -b 2>&1 | head -40; echo rc=$?"`
# is still tsc. Text filters count (`tsc ... | head -40` is a light job); programs that
# run other programs (xargs, find -exec, interpreters) do not.
TRIVIAL_PROGS = {'cd', 'echo', 'printf', 'true', 'false', ':', 'test', '[', '[[', 'export', 'set', 'exit',
                 'pwd', 'date', 'tee', 'head', 'tail', 'grep', 'egrep', 'fgrep', 'rg', 'sed', 'awk', 'cat', 'wc',
                 'sort', 'uniq', 'cut', 'tr', 'column'}


# --------------------------------------------------------------------------------------------------------
# Classifier (pure functions, no I/O)
# --------------------------------------------------------------------------------------------------------

PUNCT = set('();<>|&')
ASSIGN_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=')
KEYWORDS = {'then', 'do', 'else', 'elif', 'if', 'while', 'until', '!', '{', '}', 'fi', 'done'}
SHELLS = {'bash', 'sh', 'zsh', 'dash', 'ash'}
SCRIPT_EXTS = ('.js', '.mjs', '.cjs', '.py', '.phar')
KNOWN_TOOLS = {'npm', 'npx', 'yarn', 'pnpm', 'pnpx', 'jest', 'vitest', 'playwright', 'pytest', 'py.test',
               'phpunit', 'gradle', 'gradlew', 'heavy-job'}
TEST_SCRIPT_RE = re.compile(r'^(test|e2e|ci)(:|$)')
NOT_HEAVY_SCRIPTS = {'test:plan', 'test:selector'}
MAKE_HEAVY_RE = re.compile(r'^(ci|ci-checks|check|test|smoke|test-[a-z0-9-]+|[a-z0-9-]*e2e[a-z0-9-]*'
                           r'|app-android-(build|test)|pwa-e2e)$')
MAKE_NOT_HEAVY = {'test-plan', 'test-group', 'test-phpunit-filter', 'test-lock-status'}
# video renders (browser frames piped to ffmpeg) take several cores
MAKE_RENDER_RE = re.compile(r'^(videos?|renders?|videos?-(render|all|build)|render-videos?)$')
FFMPEG_INFO_OPTS = {'-version', '--version', '-h', '-help', '--help', '-formats', '-codecs', '-encoders', '-decoders',
                    '-filters', '-protocols', '-buildconf', '-pix_fmts', '-devices', '-muxers', '-demuxers'}
FFMPEG_VIDEO_OPTS = {'-vcodec', '-vf', '-filter:v', '-filter_complex', '-lavfi', '-r', '-s', '-pix_fmt', '-crf',
                     '-preset', '-b:v', '-framerate'}
FFMPEG_VALUE_OPTS = {'-i', '-f', '-c', '-codec', '-c:a', '-codec:a', '-acodec', '-b:a', '-ar', '-ac', '-t', '-ss',
                     '-to', '-map', '-metadata', '-loglevel', '-v', '-threads', '-movflags', '-af', '-filter:a',
                     '-vcodec', '-vf', '-filter:v', '-filter_complex', '-lavfi', '-r', '-s', '-pix_fmt', '-crf',
                     '-preset', '-b:v', '-framerate', '-c:v', '-codec:v', '-frames:v', '-vframes', '-frames'}
VIDEO_EXTS = ('.mp4', '.webm', '.mov', '.mkv', '.avi', '.gif', '.m4v', '.ts')
MAKE_NOT_HEAVY_SUFFIX = ('-status', '-list', '-selftest')
GRADLE_MAINS = ('org.gradle.wrapper.GradleWrapperMain', 'org.gradle.launcher.GradleMain')
GRADLE_VALUE_OPTS = {'-p', '--project-dir', '-g', '--gradle-user-dir', '-b', '--build-file', '-c',
                     '--settings-file', '-I', '--init-script', '-x', '--exclude-task', '--max-workers',
                     '--include-build', '--console', '--warning-mode'}
NPM_VALUE_OPTS = {'--prefix', '-C', '--workspace', '-w', '--registry', '--cache', '--userconfig', '--loglevel',
                  '--filter', '-F', '--dir', '--cwd'}
PM_EXEC_VALUE_OPTS = {'-p', '--package', '--registry', '--cache', '--userconfig', '-w', '--workspace', '--prefix',
                      '--from', '--with', '--python'}
JEST_VALUE_OPTS = {'--config', '-c', '--rootDir', '--roots', '--project', '--reporters', '--reporter',
                   '--outputFile', '--root', '-r'}
PATH_EXTS = ('.ts', '.tsx', '.js', '.mjs')
# A runner that targets a few test files is light.
# Filters narrow a run to a subset; --collect-only and friends execute nothing.
PYTEST_VALUE_OPTS = {'-p', '-c', '-o', '-m', '-n', '--rootdir', '--maxfail', '--tb', '--junitxml', '--cov',
                     '--cov-report', '--durations', '--basetemp', '--import-mode', '--log-level', '-W', '--ignore',
                     '--ignore-glob', '--deselect', '--confcutdir', '--override-ini', '--color', '--rootdir',
                     '--durations-min', '--cache-dir', '--timeout', '--dist', '--numprocesses', '--reruns'}
PYTEST_NO_RUN_OPTS = {'--version', '--help', '-h', '--collect-only', '--co', '--fixtures', '--markers',
                      '--setup-plan', '--fixtures-per-test'}
PHPUNIT_VALUE_OPTS = {'-c', '--configuration', '--bootstrap', '--exclude-group', '--testsuite', '--log-junit',
                      '--log-teamcity', '--log-testdox', '--coverage-html', '--coverage-clover', '--coverage-text',
                      '--coverage-xml', '--coverage-php', '--coverage-cobertura', '--include-path', '--order-by',
                      '--cache-result-file', '--cache-directory', '--test-suffix', '--covers', '--uses',
                      '--testdox-html', '--testdox-text', '--testdox-xml', '--colors', '--random-order-seed',
                      '--stop-on-defect', '-d', '--process-isolation-bootstrap'}
PHPUNIT_FILTER_OPTS = ('--filter', '--group')
PHPUNIT_NO_RUN_OPTS = {'--version', '--help', '-h', '--list-tests', '--list-groups', '--list-suites',
                       '--list-test-files', '--list-tests-xml', '--list-test-ids', '--migrate-configuration'}
PLAYWRIGHT_VALUE_OPTS = {'-c', '--config', '--project', '--reporter', '--workers', '-j', '--retries', '--timeout',
                         '--output', '--shard', '--max-failures', '--repeat-each', '--tsconfig', '--trace',
                         '--ui-host', '--ui-port'}
JEST_FILTER_OPTS = ('-t', '--testNamePattern', '--test-name-pattern', '--findRelatedTests', '--changedSince',
                    '--onlyChanged', '-o', '--onlyFailures', '--testPathPattern', '--related')
# A directory with at most this many test files is a small run; more (or one that cannot be inspected) is a suite.
MAX_LIGHT_TEST_FILES = 5
SCRIPT_MAX_BYTES = 256 * 1024
RECIPE = os.path.join('.claude', 'cloud-tests.json')
RECIPE_MAX_UP = 20
TEST_RUNNERS = {'pytest', 'py.test', 'phpunit', 'jest', 'vitest'}
XARGS_VALUE_OPTS = {'-n', '-L', '-P', '-I', '-d', '-E', '-s', '-a', '--max-args', '--max-lines', '--max-procs',
                    '--delimiter', '--eof', '--max-chars', '--arg-file', '--replace'}
PARALLEL_VALUE_OPTS = {'-j', '--jobs', '-S', '--sshlogin', '--joblog', '--results', '-a', '--arg-file', '--delay',
                       '--timeout', '--tmpdir', '-N', '-n', '--max-args', '-L', '--max-lines'}
SHELL_SHEBANG_RE = re.compile(rb'^#!\s*\S*(/|\s)(env\s+)?(bash|sh|zsh|dash|ash)\b')
VAR_RE = re.compile(r'\$(\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))')
TEST_FILE_GLOBS = ('test_*.py', '*_test.py', '*Test.php', '*.test.*', '*.spec.*')
TEST_SCAN_SKIP_DIRS = {'node_modules', 'vendor', '.git', '.venv', 'venv', '__pycache__', '.tox'}
TEST_SCAN_MAX_ENTRIES = 20000
# Shell expansions that stand for explicit targets: `for f in tests/*Test.php; do phpunit $f`,
# `phpunit $(ls tests/X/*Test.php)` (shlex leaves a lone `$`). `$1` (a function or script argument) counts too;
# `$@`, `$*` and `$#` forward whatever the caller gave, so they prove nothing.
EXPANSION_RE = re.compile(r'^(\$|\$[0-9]|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\$\(.*|`.*)$')
MAKE_VALUE_OPTS = {'-C', '--directory', '-f', '--file', '--makefile', '-I', '--include-dir', '-o', '--old-file',
                   '-W', '--what-if', '-l', '--load-average'}
MAKE_DRY_LONG = {'--dry-run', '--just-print', '--recon', '--question'}
PY_RUNNER_VALUE_OPTS = {'--with', '--project', '--python', '-p', '--directory', '--extra', '--group',
                        '--env-file', '--with-requirements', '-C'}
ML_PROGS = {'whisper', 'faster-whisper', 'faster_whisper', 'whisperx', 'whisper-ctranslate2', 'torchrun',
            'torch.distributed.run', 'accelerate.commands.launch'}
APP_BUILD = 'app-build'
# Gradle tasks that produce an app: assemble*, bundle*, install* (`:app:assembleRelease`, `installDebug`). A test
# task (`testDebugUnitTest`) and `build` are not named here: they stay what they were.
GRADLE_APP_TASK_RE = re.compile(r'^(?::?[A-Za-z0-9_.-]+:)*(assemble|bundle|install)([A-Z][A-Za-z0-9_]*)?$')
GRADLE_NOT_APP_TASKS = {'installDist', 'installShadowDist', 'installFrontend'}
XCODEBUILD_INFO_OPTS = {'-version', '-help', '-usage', '-showsdks', '-list', '-showBuildSettings', '-license',
                        '-checkFirstLaunchStatus', '-runFirstLaunch', '-showdestinations', '-showTestPlans',
                        '-downloadPlatform', '-downloadAllPlatforms', '-exportLocalizations',
                        '-importLocalizations', '-resolvePackageDependencies'}
FASTLANE_APP_ACTIONS = {'gym', 'build_app', 'build_ios_app', 'build_mac_app', 'build_android_app', 'gradle'}
# Name fallbacks, used only when the package.json or the Makefile that would say what the script does is not found.
APP_SCRIPT_RE = re.compile(r'^(android|ios|apk|aab|ipa|run:(android|ios)|(build|release|assemble|bundle|archive)'
                           r'[:_-](android|ios|apk|aab|ipa)([:_-][a-z0-9:_-]+)?|(android|ios)[:_-](build|release|'
                           r'debug|apk|aab|run)|(apk|aab|ipa)([:_-][a-z0-9:_-]+)?)$')
APP_MAKE_RE = re.compile(r'^(apk|aab|ipa|android|ios|app-(android|ios)-(build|release|debug|apk|aab)|'
                         r'(build|release)-(android|ios|apk|aab|ipa)|(android|ios)-(build|release|debug|apk|aab))$')
DRY_RUN_FLAGS = {'--dry-run', '--dryrun', '--help', '-h', '--version', '--list', '--check-only'}
RESOLVE_MAX_DEPTH = 4
RECIPE_FILE_MAX_BYTES = 256 * 1024
DOCKER_GLOBAL_OPTS = {'--context', '-c', '-H', '--host', '--config', '-l', '--log-level', '--project-name', '-p',
                      '--file', '-f', '--profile', '--env-file', '--project-directory'}


def _base(path):
    return os.path.basename(path) if path else ''


def _positionals(args, value_opts=()):
    """Arguments that are not options (nor the values of `value_opts`); everything after `--` counts."""
    out = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--':
            out.extend(args[i + 1:])
            break
        if a.startswith('-') and a != '-':
            if a in value_opts:
                i += 1
            i += 1
            continue
        out.append(a)
        i += 1
    return out


def _skip_opts(args, value_opts=()):
    """Drop the leading options (and the values of `value_opts`) of a wrapper; stop at the first operand or `--`."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--':
            return args[i + 1:]
        if a.startswith('-') and a != '-':
            i += 2 if a in value_opts else 1
            continue
        break
    return args[i:]


def _strip_heredocs(text):
    """Remove here-document bodies, which are data and not commands (only when the terminator line exists)."""
    if '<<' not in text:
        return text
    lines = text.split('\n')
    out = []
    i = 0
    marker = re.compile(r'(?<!<)<<(?!<)-?\s*(?:\'([^\']+)\'|"([^"]+)"|\\?([A-Za-z_][A-Za-z0-9_]*))')
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        words = [next(g for g in m.groups() if g) for m in marker.finditer(line)]
        for word in words:
            j = i
            while j < len(lines) and lines[j].strip() != word:
                j += 1
            if j < len(lines):
                i = j + 1
    return '\n'.join(out)


def _prepare(text):
    """Quote-aware pre-pass: drop comments and line continuations, turn unquoted newlines into ` ; `, and drop
    the file-descriptor digit of redirections (`2>&1`), so the tokenizer sees clean simple commands."""
    out = []
    i = 0
    n = len(text)
    quote = None
    word_start = True
    while i < n:
        c = text[i]
        if quote == "'":
            out.append(c)
            if c == "'":
                quote = None
        elif quote == '"':
            out.append(c)
            if c == '\\' and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                quote = None
        else:
            if c == '\\' and i + 1 < n:
                if text[i + 1] == '\n':
                    i += 2
                    continue
                out.append(c)
                out.append(text[i + 1])
                i += 2
                word_start = False
                continue
            if c in '\'"':
                quote = c
                out.append(c)
                word_start = False
            elif c == '#' and word_start:
                while i < n and text[i] != '\n':
                    i += 1
                continue
            elif c == '\n':
                out.append(' ; ')
                word_start = True
            else:
                if c in '<>':
                    j = len(out)
                    while j > 0 and out[j - 1].isdigit():
                        j -= 1
                    if j < len(out) and (j == 0 or out[j - 1][-1] in ' \t;&|('):
                        del out[j:]
                out.append(c)
                word_start = c in ' \t;&|()'
        i += 1
    return ''.join(out)


def _split_commands(command):
    """Split a shell line into simple commands (lists of words)."""
    return [list(words) for words in _split_once(command)]


@functools.lru_cache(maxsize=32)
def _split_once(command):
    """`_split_commands`, done once for the two looks at the same text: on a long one it is nearly all the cost."""
    text = _prepare(_strip_heredocs(command))
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ''
        tokens = list(lex)
    except ValueError:
        return [part.split() for part in re.split(r'&&|\|\||[;|&\n()]', command) if part.split()]
    cmds = []
    cur = []
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok and all(ch in PUNCT for ch in tok):
            if '<' in tok or '>' in tok:
                skip_next = True
                continue
            if cur:
                cmds.append(cur)
                cur = []
            continue
        cur.append(tok)
    if cur:
        cmds.append(cur)
    return cmds


def _strip_leading(argv):
    """Drop leading VAR=value assignments and shell keywords (`then`, `do`, `!`...)."""
    i = 0
    while i < len(argv) and (ASSIGN_RE.match(argv[i]) or argv[i] in KEYWORDS):
        i += 1
    return argv[i:]


def _script_alias(path):
    """Map the script an interpreter runs (`node .../npm-cli.js`) to the tool name the rules know."""
    if path.endswith('e2e/run.sh'):
        return path
    stem = _base(path)
    for ext in SCRIPT_EXTS:
        if stem.endswith(ext):
            stem = stem[:-len(ext)]
            break
    if stem == 'npm-cli':
        return 'npm'
    if stem == 'npx-cli':
        return 'npx'
    if stem in KNOWN_TOOLS:
        return stem
    if stem == 'cli' and 'playwright' in path:
        return 'playwright'
    return path


def _interpreter_step(prog, args):
    """Unwrap `bash -c STR`, `python -m MOD`, `node SCRIPT`, `php SCRIPT`, `bash SCRIPT`.

    Returns ('cmd', string) / ('argv', list) / ('light',) or None when it is not an interpreter call."""
    if prog in SHELLS:
        i = 0
        while i < len(args):
            a = args[i]
            if a in ('-o', '+o', '-O', '+O', '--rcfile', '--init-file'):
                i += 2
                continue
            if a.startswith('--'):
                i += 1
                continue
            if a.startswith('-') and len(a) > 1:
                if 'c' in a[1:]:
                    return ('cmd', args[i + 1]) if i + 1 < len(args) else ('light',)
                i += 1
                continue
            return ('argv', [_script_alias(a)] + args[i + 1:])
        return ('light',)
    if re.match(r'^python[0-9.]*$', prog):
        i = 0
        while i < len(args):
            a = args[i]
            if a == '-m':
                return ('argv', args[i + 1:]) if i + 1 < len(args) else ('light',)
            if a in ('-c', '-'):
                return ('light',)
            if a in ('-W', '-X'):
                i += 2
                continue
            if a.startswith('-'):
                i += 1
                continue
            return ('argv', [_script_alias(a)] + args[i + 1:])
        return ('light',)
    if prog in ('node', 'nodejs', 'php'):
        is_php = prog == 'php'
        value_opts = {'-d', '-c', '-f'} if is_php else {'-r', '--require', '--loader', '--import',
                                                         '--experimental-loader'}
        code_opts = {'-r'} if is_php else {'-e', '-p', '--eval', '--print'}
        i = 0
        while i < len(args):
            a = args[i]
            if a in code_opts:
                return ('light',)
            if a in value_opts:
                i += 2
                continue
            if a.startswith('-') and a != '-':
                i += 1
                continue
            return ('argv', [_script_alias(a)] + args[i + 1:])
        return ('light',)
    return None


def _wrapper_step(prog, args):
    """Unwrap a program that just runs another one. Returns ('argv', list) / ('cmd', str) / ('light',) / ('hit', r)
    or None when `prog` is not a wrapper."""
    if prog == 'env':
        return ('argv', _skip_opts(args, {'-u', '--unset', '-C', '--chdir', '-S', '--split-string'}))
    if prog == 'nice':
        return ('argv', _skip_opts(args, {'-n', '--adjustment'}))
    if prog == 'ionice':
        return ('argv', _skip_opts(args, {'-c', '--class', '-n', '--classdata', '-p', '--pid', '-P', '--pgid',
                                          '-u', '--uid'}))
    if prog == 'timeout':
        return ('argv', _skip_opts(args, {'-s', '--signal', '-k', '--kill-after'})[1:])  # [0] is the duration
    if prog in ('nohup', 'setsid'):
        return ('argv', _skip_opts(args))
    if prog == 'stdbuf':
        return ('argv', _skip_opts(args, {'-i', '-o', '-e', '--input', '--output', '--error'}))
    if prog == 'xvfb-run':
        return ('argv', _skip_opts(args, {'-e', '--error-file', '-f', '--auth-file', '-n', '--server-num', '-p',
                                          '--xauth-protocol', '-s', '--server-args', '-w', '--wait'}))
    if prog == 'time':
        return ('argv', _skip_opts(args, {'-f', '--format', '-o', '--output'}))
    if prog == 'command':
        if any(a in ('-v', '-V') for a in args):
            return ('light',)
        return ('argv', _skip_opts(args))
    if prog == 'exec':
        return ('argv', _skip_opts(args, {'-a'}))
    if prog == 'sudo':
        return ('argv', _skip_opts(args, {'-u', '-g', '-h', '-p', '-C', '-D', '-R', '-T', '-U', '--user',
                                          '--group', '--host', '--prompt', '--chdir', '--chroot'}))
    if prog == 'xargs':
        return ('batch', _skip_opts(args, XARGS_VALUE_OPTS))
    if prog == 'parallel':
        rest = _skip_opts(args, PARALLEL_VALUE_OPTS)
        return ('batch', rest[:rest.index(':::')] if ':::' in rest else rest)
    if prog == 'find':
        for opt in ('-exec', '-execdir', '-ok', '-okdir'):
            if opt in args:
                rest = args[args.index(opt) + 1:]
                for end in (';', '\\;', '+'):
                    if end in rest:
                        rest = rest[:rest.index(end)]
                        break
                return ('batch', rest)
        return ('light',)
    if prog == 'heavy-job':
        if args and args[0] in ('run', 'hold') and '--' in args:
            return ('argv', args[args.index('--') + 1:])
        return ('light',)
    if prog in ('npx', 'pnpx', 'bunx', 'uvx'):
        if prog == 'npx' and '-c' in args:
            i = args.index('-c')
            return ('cmd', args[i + 1]) if i + 1 < len(args) else ('light',)
        return ('argv', _skip_opts(args, PM_EXEC_VALUE_OPTS))
    if prog in ('npm', 'pnpm', 'yarn', 'bun'):
        pos = _positionals(args, NPM_VALUE_OPTS)
        if pos and pos[0] in ('exec', 'x', 'dlx'):
            return ('argv', _skip_opts(args[args.index(pos[0]) + 1:], PM_EXEC_VALUE_OPTS))
        return None
    if prog in ('uv', 'poetry', 'pipenv', 'pdm', 'hatch', 'rye'):
        pos = _positionals(args, PY_RUNNER_VALUE_OPTS)
        if pos and pos[0] == 'run':
            return ('argv', _skip_opts(args[args.index('run') + 1:], PY_RUNNER_VALUE_OPTS))
        return None
    if prog == 'bundle' and args[:1] == ['exec']:
        return ('argv', _skip_opts(args[1:]))
    if prog == 'xcrun':
        return ('argv', _skip_opts(args, {'--sdk', '-sdk', '--toolchain', '-toolchain'}))
    if prog == 'worktree-slot.sh':
        if args and args[0] == 'exec':
            rest = args[1:]
            return ('argv', rest[1:] if rest[:1] == ['--'] else rest)
        if args and args[0] == 'make':
            return ('argv', ['make'] + args[1:])
        return ('light',)
    if prog == 'ddev':
        pos = _positionals(args, {'-s', '--service', '-d', '--dir'})
        if pos and pos[0] == 'e2e':
            return ('hit', ('e2e', 'ddev e2e (suite e2e del proyecto)'))
        if pos and pos[0] == 'exec':
            return ('argv', _skip_opts(args[args.index('exec') + 1:], {'-s', '--service', '-d', '--dir'}))
        if _ANALYSES and pos and pos[0] in ('composer', 'php') + STATIC_TOOLS:
            return _static_inside(args[args.index(pos[0]):])
        if _FIND_STACK and pos and pos[0] in ('start', 'restart'):
            return ('hit', (STACK, f'ddev {pos[0]} (arranca los contenedores del proyecto)'))
        return ('light',)
    if _ANALYSES and prog == 'symfony' and args[:1] in (['php'], ['composer']):
        step = _static_inside(args)
        return step if step[0] == 'argv' else None
    if prog in ('docker', 'docker-compose', 'podman'):
        return _docker_step(prog, args)
    return None


def _docker_step(prog, args):
    rest = _skip_opts(args, DOCKER_GLOBAL_OPTS)
    compose = False
    if prog != 'docker-compose' and rest[:1] == ['compose']:
        rest = _skip_opts(rest[1:], DOCKER_GLOBAL_OPTS)
        compose = True
    sub, tail = (rest[0], rest[1:]) if rest else (None, [])
    if sub == 'run':
        if any('playwright' in a.lower() for a in tail):
            return ('hit', ('e2e', 'docker run con Playwright (suite e2e)'))
        if _FIND_STACK and '--rm' not in tail:    # a one-shot container (`--rm`) is short-lived: not a stack
            return ('hit', (STACK, f'{prog} run sin --rm (arranca un contenedor que sigue vivo)'))
        if not _ANALYSES:
            return ('light',)
        operands = _skip_opts(tail, DOCKER_RUN_VALUE_OPTS)
        image = _base(operands[0]).split(':')[0] if operands else ''
        return _static_inside(([image] if image in STATIC_TOOLS else []) + operands[1:])    # its entrypoint, or the command
    if sub == 'up' and _FIND_STACK and (compose or prog == 'docker-compose') and not (set(tail) & {'--dry-run'}):
        return ('hit', (STACK, f'{prog} compose up (arranca los contenedores del proyecto)'
                        if prog != 'docker-compose' else 'docker-compose up (arranca los contenedores del proyecto)'))
    if sub == 'exec':
        operands = _skip_opts(tail, {'-e', '--env', '-u', '--user', '-w', '--workdir', '--index', '--env-file',
                                     '--detach-keys'})
        return ('argv', operands[1:])  # operands[0] is the container or service name
    return ('light',)


def _static_inside(argv):
    """What `docker run` or `ddev composer` runs is judged only when it runs a static analysis, and then with all that goes
    with it; whatever else it does stays light. What a container starts inside it is judged with it, once."""
    global _INSIDE
    if _INSIDE:
        return ('argv', argv)
    _INSIDE = True
    try:
        return ('argv', argv) if ('heavy', STATIC) in argv_leaves(argv) else ('light',)
    finally:
        _INSIDE = False


def _gradle_tasks(args):
    return [a for a in _positionals(args, GRADLE_VALUE_OPTS) if '=' not in a]


# Directory the commands run in, for resolving relative test paths. classify_command tracks `cd X` and the
# hook passes the session cwd; None means os.getcwd().
_CWD = None
_VARS = {}        # variables assigned earlier in the line being classified (`S=/dir; $S/run.sh`)
_LOOP = 0         # depth of the shell loops (`for`/`while`/`until`) around the simple command being classified
_LOOPS = []       # one flag per open loop: True when it counts (see `_loop_counts`)
_COLLECT = None   # list: light test runs (runner, {path: test files}) found by `light_test_files`
_FIND_APP = False  # True while `find_app_build` runs: only an app-build verdict stops the walk
_FIND_STACK = False  # True while `find_stack_start` runs: only a stack verdict stops the walk, and container starts are seen
_FIND_TIMED = False  # True while `find_timed_run` runs: only a `timeout` around `heavy-job run|hold` is looked for
_TIMED = None     # the duration of the `timeout` around the text being walked by `find_timed_run`
_ANALYSES = False  # True in the second look at a command (`_look_for_analyses`), the only one that knows of static analyses
_INSIDE = False    # True while that look decides whether a container runs one
_NAMED = False     # True when a text read in the first look names one: without it there is nothing to look for again
_RESOLVE = 0      # depth of the package.json / Makefile resolutions in progress
_RECIPE_FORMS = {}     # id of a recipe's list -> (the list, its comparable forms)
_RECIPES = {}     # directory -> its cloud recipe's local commands (argv lists), cached for one process


def _is_expansion(arg):
    """True for `$f`, `${f}`, a lone `$` (the head of a split `$(...)`) or a backtick: an explicit target the
    classifier cannot see. `$@`, `$*` and `$#` are not (they forward the caller's arguments)."""
    return bool(EXPANSION_RE.match(arg))


def _resolve_path(arg):
    return os.path.join(_CWD or os.getcwd(), os.path.expanduser(arg))


def _count_test_files(directory):
    """Number of test files (TEST_FILE_GLOBS) below `directory`, skipping node_modules, vendor and .git, or None
    if it cannot be inspected or is too big to look at. Stops as soon as it exceeds MAX_LIGHT_TEST_FILES."""
    count = 0
    seen = 0
    try:
        for root, dirs, files in os.walk(directory, onerror=_raise_walk_error):
            dirs[:] = [d for d in dirs if d not in TEST_SCAN_SKIP_DIRS]
            for name in files:
                seen += 1
                if any(fnmatch.fnmatch(name, g) for g in TEST_FILE_GLOBS):
                    count += 1
                    if count > MAX_LIGHT_TEST_FILES:
                        return count
            seen += len(dirs)
            if seen > TEST_SCAN_MAX_ENTRIES:
                return None
    except OSError:
        return None
    return count


def _raise_walk_error(error):
    raise error


def _small_test_target(operands):
    """True if every operand is a directory (or glob of them) or test file, and all of them together hold at most
    MAX_LIGHT_TEST_FILES test files. Anything missing, empty or uninspectable keeps the run heavy."""
    if not operands:
        return False
    total = 0
    for operand in operands:
        path = _resolve_path(operand)
        matches = glob.glob(path) if glob.has_magic(path) else [path]
        if not matches:
            return False
        for match in matches:
            if os.path.isdir(match):
                n = _count_test_files(match)
                if n is None:
                    return False
                total += n
            elif os.path.isfile(match):
                total += 1
            else:
                return False
            if total > MAX_LIGHT_TEST_FILES:
                return False
    return total > 0


def _target_units(operands):
    """{path: number of test files} of the directories and files a small run targets (for the series of batches)."""
    units = {}
    for operand in operands:
        path = _resolve_path(operand)
        for match in (glob.glob(path) if glob.has_magic(path) else [path]):
            if os.path.isdir(match):
                units[os.path.normpath(match)] = _count_test_files(match) or 0
            elif os.path.isfile(match):
                units[os.path.normpath(match)] = 1
    return units


def _test_runner(argv):
    """Name of the test runner this unwrapped argv runs, else None."""
    prog = _base(argv[0])
    if prog in TEST_RUNNERS:
        return prog
    if prog == 'playwright' and _positionals(argv[1:])[:1] == ['test']:
        return 'playwright'
    return None


def _expand_vars(arg):
    """`arg` with `~`, `$VAR` and `${VAR}` expanded from the line's own assignments and the environment, or None when
    a variable is unknown or another expansion (`$(...)`, a backtick) is left."""
    def value(match):
        name = match.group(2) or match.group(3)
        if name in _VARS:
            return _VARS[name]
        if name in os.environ:
            return os.environ[name]
        raise KeyError(name)
    try:
        out = VAR_RE.sub(value, arg)
    except KeyError:
        return None
    if '$' in out or '`' in out:
        return None
    return os.path.expanduser(out)


def _loop_counts(header):
    """Does a loop header make the test runs in its body a series? `while`, `until` and `for ((...))` always do. A
    `for VAR in WORDS` does not when every word is literal (no expansion, no `$(...)`), names test files or plain
    words (a group, a name; not a file that is not a test, such as a list of batches) and they are at most
    MAX_LIGHT_TEST_FILES in all (`for f in a_test.py b_test.py`, `for g in G1 G2`): that is a
    handful of explicit targets, not a walk over the suite."""
    if header[0] != 'for' or len(header) < 3 or header[2] != 'in':
        return True
    words = header[3:]
    if not words or any(_is_expansion(w) or '$' in w or '`' in w for w in words):
        return True
    def test_file(path):
        return any(fnmatch.fnmatch(os.path.basename(path), g) for g in TEST_FILE_GLOBS)

    total = 0
    for w in words:
        path = _resolve_path(w)
        if glob.has_magic(path):
            matches = glob.glob(path)
            if not matches or not all(test_file(m) for m in matches):
                return True         # unknown, or files that are not tests (lists of batches)
            total += len(matches)
        elif os.path.exists(path) and not test_file(path):
            return True
        else:
            total += 1
        if total > MAX_LIGHT_TEST_FILES:
            return True
    return False


def _memory_wait_in(argv, inside, depth):
    """True if this simple command (unwrapped through the usual wrappers and shells) runs `heavy-job memory … --wait`
    while `inside` a `heavy-job run|hold -- CMD`, or is a `heavy-job run|hold -- CMD` whose CMD does."""
    if depth > MAX_DEPTH:
        return False
    for _ in range(40):
        argv = _strip_leading(argv)
        if not argv:
            return False
        prog = _base(argv[0])
        if prog == 'heavy-job':
            if argv[1:2] == ['memory']:
                return inside and '--wait' in argv[2:]
            if argv[1:2] and argv[1] in ('run', 'hold') and '--' in argv:
                inside = True
                argv = argv[argv.index('--') + 1:]
                continue
            return False
        step = _wrapper_step(prog, argv[1:]) or _interpreter_step(prog, argv[1:])
        if step is None or step[0] in ('light', 'hit'):
            return False
        if step[0] == 'cmd':
            return any(_memory_wait_in(sub, inside, depth + 1) for sub in _split_commands(step[1]))
        argv = step[1]
        if len(argv) == 1 and re.search(r'\s', argv[0]):  # `ddev exec "a && b"`
            return any(_memory_wait_in(sub, inside, depth + 1) for sub in _split_commands(argv[0]))
    return False


def memory_wait_in_slot(command):
    """True when a real `heavy-job run|hold … -- CMD` of this shell line wraps a command that runs
    `heavy-job memory … --wait`: the wait would keep the slot from everybody while nothing runs. heavy-job-gate denies
    it and names `run --need-memory`, which waits in the queue instead. A standalone `heavy-job memory --wait` is fine."""
    return any(_memory_wait_in(argv, False, 0) for argv in _split_commands(command))


def _runs_heavy_job(text, depth=0):
    """True if a simple command of this shell text really runs `heavy-job run|hold`: the script gates itself."""
    if depth > MAX_DEPTH:
        return False
    for argv in _split_commands(text):
        for _ in range(40):
            argv = _strip_leading(argv)
            if not argv:
                break
            prog = _base(argv[0])
            if prog == 'heavy-job':
                if argv[1:2] and argv[1] in ('run', 'hold'):
                    return True
                break
            step = _wrapper_step(prog, argv[1:]) or _interpreter_step(prog, argv[1:])
            if step is None or step[0] in ('light', 'hit'):
                break
            if step[0] == 'cmd':
                if _runs_heavy_job(step[1], depth + 1):
                    return True
                break
            argv = step[1]
    return False


def _read_script(path_arg, via_shell):
    """(path, text) of a shell script the command executes, or None. Read only when it is a regular file of at most
    SCRIPT_MAX_BYTES, text, and a shell runs it (`bash x`, or a shell shebang, or no shebang at all)."""
    if not path_arg:
        return None
    if not via_shell and '/' not in path_arg:
        return None             # a program found in PATH, not a script named by the command
    expanded = _expand_vars(path_arg)
    if not expanded:
        return None
    path = os.path.normpath(_resolve_path(expanded))
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > SCRIPT_MAX_BYTES:
            return None
        with open(path, 'rb') as handle:
            data = handle.read(SCRIPT_MAX_BYTES + 1)
    except OSError:
        return None
    if b'\0' in data[:4096]:
        return None
    if data.startswith(b'#!') and not SHELL_SHEBANG_RE.match(data) and not via_shell:
        return None
    return path, data.decode('utf-8', 'replace')


def _script_check(path_arg, via_shell, depth, outside):
    """The verdict on a shell script the command executes, judged by its own commands, or None (see `_read_script`); a
    script that really runs `heavy-job run|hold` gates itself and is not judged."""
    global _VARS
    script = _read_script(path_arg, via_shell) if depth < MAX_DEPTH else None
    if not script:
        return None
    path, text = script
    if _runs_heavy_job(text) and not _FIND_APP:
        return None
    saved = _VARS
    _VARS = {}
    try:
        hit = classify_command(text, depth + 1, outside)
    finally:
        _VARS = saved
    if hit:
        return (hit[0], f'el script {_base(path)} corre {hit[1]}')
    return None


CASE_ONE_RE = re.compile(r'^[ \t]*case\s+"?\$(?:1|\{1(?::?-[^}]*)?\})"?\s+in\b[ \t]*\n', re.M)
CASE_ARM_RE = re.compile(r'^\s*\(?([^()\s;]+(?:\s*\|\s*[^()\s;]+)*)\)(.*)$', re.S)


def _chosen_arm(text, args):
    """The script text with every `case "$1" in … esac` reduced to the arm its first argument picks, so that a script
    with subcommands is judged by the one being run. An argument that is not literal picks none."""
    first = _expand_vars(args[0]) if args else ''
    out, at = '', 0
    while True:
        m = CASE_ONE_RE.search(text, at)
        if not m:
            return out + text[at:]
        depth, arm, arms, end = 1, '', [], len(text)
        pos = m.end()
        for line in text[m.end():].splitlines(True):
            pos += len(line)
            words = line.split('#')[0]
            depth += len(re.findall(r'(?<![\w-])case\s.*?\sin(?!\w)', words)) - len(re.findall(r'(?<![\w-])esac(?![\w-])', words))
            if depth <= 0:
                end = pos
                break
            if depth == 1 and re.search(r';;&?|;&', words) and not words.strip().startswith('esac'):
                arms.append(arm + words[:re.search(r';;&?|;&', words).start()])
                arm = ''
            else:
                arm += line
        arms.append(arm)
        out += text[at:m.start()]
        for body in arms:
            head = CASE_ARM_RE.match(body)
            if head and first is not None and any(fnmatch.fnmatchcase(first, p.strip().strip('"\''))
                                                  for p in head.group(1).split('|')):
                out += head.group(2) + '\n'
                break
        at = end


def _timed_run(argv, depth):
    """('timeout', reason) when this simple command puts `heavy-job run|hold` under a `timeout`, whose clock then also
    counts the queue; else None. A run that says what it does with the queue (`--max-wait`, `--no-wait`, `--detach`)
    and whatever already runs inside a slot are fine."""
    global _TIMED, _VARS
    saved, via_shell = (_TIMED, _VARS), False
    try:
        for _ in range(40):
            argv = _strip_leading([str(a) for a in argv])
            if not argv or depth > MAX_DEPTH:
                return None
            prog, args = _base(argv[0]), argv[1:]
            if prog == 'heavy-job':
                options = args[:args.index('--')] if '--' in args else args
                if not _TIMED or args[:1] not in (['run'], ['hold']) \
                        or any(o.split('=')[0] in ('--max-wait', '--no-wait', '--detach', '--help', '-h') for o in options):
                    return None
                return 'timeout', f'`timeout {_TIMED}` por fuera de `heavy-job {args[0]}`'
            if prog == 'timeout' and _TIMED is None:
                rest = _skip_opts(args, {'-s', '--signal', '-k', '--kill-after'})
                if rest and not re.fullmatch(r'0+(\.0*)?[smhd]?', rest[0]):
                    _TIMED = rest[0]
            step = _wrapper_step(prog, args)
            if step is None:
                step = _interpreter_step(prog, args)
                via_shell = step is not None and step[0] == 'argv' and prog in SHELLS
                if step is not None and step[0] == 'argv' and not via_shell:
                    return None             # a Python, Node or PHP program: its text is not shell
            if step is None:
                script = _read_script(argv[0], via_shell)
                if not script:
                    return None
                _VARS = {}
                hit = classify_command(_chosen_arm(script[1], args), depth + 1)
                return hit and ('timeout', f'el script {_base(script[0])}: {hit[1]}')
            if step[0] == 'cmd':
                return classify_command(step[1], depth + 1)
            if step[0] not in ('argv', 'batch'):
                return None
            argv = step[1]
            if len(argv) == 1 and re.search(r'\s', argv[0]):
                return classify_command(argv[0], depth + 1)
        return None
    finally:
        _TIMED, _VARS = saved


def find_timed_run(command, cwd=None):
    """('timeout', reason) when a line runs `timeout N … heavy-job run|hold …`, directly or through a script it calls:
    the N seconds include the time in the queue, so the job can be killed before it ever starts. heavy-job-gate denies
    it and names where the limit belongs."""
    global _FIND_TIMED, _TIMED, _VARS
    saved = (_FIND_TIMED, _TIMED, _VARS)
    _FIND_TIMED, _TIMED, _VARS = True, None, {}
    try:
        return classify_command(command, 0, False, cwd)
    finally:
        _FIND_TIMED, _TIMED, _VARS = saved


def _find_recipe(start):
    """Local commands (argv lists, leading assignments dropped) of the cloud recipe of the checkout `start` is in."""
    directory = os.path.realpath(start)
    if directory in _RECIPES:
        return _RECIPES[directory]
    found = []
    cursor = directory
    for _ in range(RECIPE_MAX_UP):
        candidate = os.path.join(cursor, RECIPE)
        if os.path.isfile(candidate):
            try:
                import json
                with open(candidate) as handle:
                    recipe = json.load(handle)
                for suite in (recipe.get('suites') or {}).values():
                    for cmd in (suite.get('local_commands') or []) if isinstance(suite, dict) else []:
                        if isinstance(cmd, str):
                            argv = _strip_leading(shlex.split(cmd))
                            if argv:
                                found.append(argv)
            except (OSError, ValueError, AttributeError):
                found = []
            break
        if os.path.exists(os.path.join(cursor, '.git')):
            break
        parent = os.path.dirname(cursor)
        if parent == cursor:
            break
        cursor = parent
    _RECIPES[directory] = found
    return found


def _stages(argv):
    """Every form `argv` takes while its wrappers and interpreters are peeled off, outermost first
    (`nice bash x.sh` -> [nice bash x.sh], [bash x.sh], [x.sh])."""
    stages = []
    for _ in range(40):
        argv = _strip_leading(argv)
        if not argv:
            break
        stages.append(argv)
        step = _wrapper_step(_base(argv[0]), argv[1:]) or _interpreter_step(_base(argv[0]), argv[1:])
        if not step or step[0] not in ('argv', 'batch'):
            break
        argv = step[1]
    return stages


def _comparable(argv):
    """An argv in the form two spellings of one command share: program by name, `./x.sh` as `x.sh`."""
    return [_base(argv[0])] + [os.path.normpath(a) if '/' in a and not a.startswith('-') else a for a in argv[1:]]


def _recipe_forms(declared):
    """The comparable forms of a recipe's commands, worked out once per recipe: a scan asks for each process."""
    known = _RECIPE_FORMS.get(id(declared))
    if known is None or known[0] is not declared:
        known = _RECIPE_FORMS[id(declared)] = (declared, [_comparable(f) for argv in declared for f in _stages(argv)])
    return known[1]


def _declared_heavy(argv, stages=None):
    """('gate', ...) when this command is one of the local commands the project's cloud recipe declares.

    A declared command is matched as written, interpreter or wrapper included (`bash run-all.sh`, `python3 -m
    unittest discover ...`): any form `argv` takes while it is unwrapped (`stages`) is compared with any form of
    each declared command. A different arguments list (`python3 -m unittest tests/test_one.py`) is another command."""
    argv = _strip_leading(argv)
    if not argv:
        return None
    try:
        declared = _find_recipe(_CWD or os.getcwd())
    except OSError:
        return None
    mine = [_comparable(a) for a in (stages or []) + [argv]]
    for form in _recipe_forms(declared):
        if form in mine:
            return ('gate', f'{" ".join(argv)} (el proyecto lo declara suite en local_commands de {RECIPE})')
    return None


def _gradle_verdict(tasks, via_client=False):
    """Kind of a Gradle run with these tasks: app-build when one assembles, bundles or installs an app."""
    who = 'cliente Gradle' if via_client else 'Gradle'
    for task in tasks:
        name = task.rsplit(':', 1)[-1]
        if GRADLE_APP_TASK_RE.match(task) and name not in GRADLE_NOT_APP_TASKS:
            return (APP_BUILD, f'{who} {task}: compila una app (assemble, bundle o install)')
    return ('build', f'{who} con tareas (compilación)')


def _app_tool_build(prog, args):
    """('app-build', reason) when this program, with these arguments, produces an app artifact, else None."""
    pos = _positionals(args)
    first = pos[0] if pos else None
    second = pos[1] if len(pos) > 1 else None
    if prog == 'expo' and first in ('run:android', 'run:ios'):
        return (APP_BUILD, f'expo {first}: compila la app en esta máquina')
    if prog in ('react-native', 'rn') and first in ('run-android', 'run-ios', 'build-android', 'build-ios'):
        return (APP_BUILD, f'react-native {first}: compila la app en esta máquina')
    if prog == 'eas' and first == 'build' and ('--local' in args or any(a.startswith('--local=') for a in args)):
        return (APP_BUILD, 'eas build --local: compila la app en esta máquina')
    if prog == 'flutter' and first in ('build', 'run'):
        return (APP_BUILD, f'flutter {first}: compila la app en esta máquina')
    if prog == 'xcodebuild' and not (set(args) & XCODEBUILD_INFO_OPTS):
        return (APP_BUILD, 'xcodebuild: compila la app en esta máquina')
    if prog == 'fastlane' and (first in FASTLANE_APP_ACTIONS or (first == 'run' and second in FASTLANE_APP_ACTIONS)):
        return (APP_BUILD, f'fastlane {second if first == "run" else first}: compila la app en esta máquina')
    if prog in ('cap', 'capacitor') and first in ('run', 'build'):
        return (APP_BUILD, f'cap {first}: compila la app nativa en esta máquina')
    if prog in ('cordova', 'phonegap') and first in ('build', 'run', 'compile'):
        return (APP_BUILD, f'cordova {first}: compila la app en esta máquina')
    if prog == 'ionic' and first in ('capacitor', 'cap', 'cordova') and second in ('build', 'run'):
        return (APP_BUILD, f'ionic {first} {second}: compila la app nativa en esta máquina')
    if prog == 'tauri' and first in ('android', 'ios') and second in ('build', 'dev', 'run'):
        return (APP_BUILD, f'tauri {first} {second}: compila la app en esta máquina')
    return None


def _app_build_in_text(text, cwd):
    """The first app-build verdict of a shell text (a package script, a Makefile recipe) run in `cwd`, or None.
    Bounded: resolutions nest at most RESOLVE_MAX_DEPTH deep, so a script that calls itself ends."""
    global _FIND_APP, _RESOLVE, _VARS, _LOOP
    if _RESOLVE >= RESOLVE_MAX_DEPTH:
        return None
    saved = (_FIND_APP, _RESOLVE, _VARS, _LOOP)
    _FIND_APP, _RESOLVE, _VARS, _LOOP = True, _RESOLVE + 1, {}, 0
    try:
        return classify_command(text, 0, False, cwd)
    finally:
        _FIND_APP, _RESOLVE, _VARS, _LOOP = saved


def _read_small(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > RECIPE_FILE_MAX_BYTES:
            return None
        with open(path, 'rb') as handle:
            data = handle.read(RECIPE_FILE_MAX_BYTES + 1)
    except OSError:
        return None
    return None if b'\0' in data[:4096] else data.decode('utf-8', 'replace')


def _find_up(start, names):
    """The first existing `name` of `names` in `start` or a parent (up to the checkout root), as a path, else None."""
    cursor = os.path.realpath(start)
    for _ in range(RECIPE_MAX_UP):
        for name in names:
            candidate = os.path.join(cursor, name)
            if os.path.isfile(candidate):
                return candidate
        if os.path.exists(os.path.join(cursor, '.git')):
            break
        parent = os.path.dirname(cursor)
        if parent == cursor:
            break
        cursor = parent
    return None


def _package_script_build(prog, script, args):
    """app-build when the package.json script `script` ends up building an app (`npm run android` ->
    `expo run:android`). Without a package.json or without that script, the name decides."""
    start = _CWD or os.getcwd()
    for opt in ('--prefix', '-C', '--cwd', '--dir'):
        if opt in args and args.index(opt) + 1 < len(args):
            start = os.path.normpath(_resolve_path(args[args.index(opt) + 1]))
    path = _find_up(start, ('package.json',))
    body = None
    if path:
        text = _read_small(path)
        try:
            import json
            body = ((json.loads(text) or {}).get('scripts') or {}).get(script) if text else None
        except (ValueError, AttributeError):
            body = None
        if isinstance(body, str):
            hit = _app_build_in_text(body, os.path.dirname(path))
            if hit:
                return (APP_BUILD, f'{prog} run {script} (el script del package.json llama a: {hit[1]})')
            return None
    if APP_SCRIPT_RE.match(script) and not isinstance(body, str):
        return (APP_BUILD, f'{prog} run {script} (por su nombre: compila una app)')
    return None


def _make_rules(text):
    """{target: (prerequisites, recipe lines)} of a Makefile text; good enough to follow a target to its commands."""
    rules = {}
    current = []
    lines = text.replace('\\\n', ' ').split('\n')
    for line in lines:
        if line.startswith('\t'):
            for t in current:
                rules[t][1].append(line.strip())
            continue
        m = re.match(r'^([^\s#:=$][^:=#]*?)\s*::?(?!=)\s*([^#]*)$', line)
        if not m or line.lstrip().startswith(('.PHONY', 'ifeq', 'ifdef', 'ifndef', 'else', 'endif', 'include')):
            current = []
            continue
        prereqs_text, _, inline = m.group(2).partition(';')
        prereqs = [p for p in prereqs_text.replace('|', ' ').split() if not p.startswith('$')]
        current = m.group(1).split()
        for t in current:
            rules.setdefault(t, ([], []))[0].extend(prereqs)
            if inline.strip():
                rules[t][1].append(inline.strip())
    return rules


def _make_target_build(target, makefile_args):
    """app-build when `make TARGET` ends up building an app: the recipe (and its prerequisites') commands decide;
    without a Makefile or a rule for the target, the name decides."""
    start = _CWD or os.getcwd()
    names = ('GNUmakefile', 'makefile', 'Makefile')
    explicit = None
    for i, a in enumerate(makefile_args):
        if a in ('-C', '--directory') and i + 1 < len(makefile_args):
            start = os.path.normpath(_resolve_path(makefile_args[i + 1]))
        elif a in ('-f', '--file', '--makefile') and i + 1 < len(makefile_args):
            explicit = os.path.normpath(_resolve_path(makefile_args[i + 1]))
    path = explicit or _find_up(start, names)
    text = _read_small(path) if path else None
    rules = _make_rules(text) if text is not None else {}
    if target in rules:
        seen = set()
        todo = [(target, 0)]
        while todo:
            name, depth = todo.pop()
            if name in seen or name not in rules or depth > RESOLVE_MAX_DEPTH:
                continue
            seen.add(name)
            prereqs, recipe = rules[name]
            for line in recipe:
                line = re.sub(r'^[@+\-]+\s*', '', line)
                line = re.sub(r'\$[({]MAKE[)}]', 'make', line)
                line = re.sub(r'\$\([^)]*\)', 'X', line)   # other make variables: unknown text, no verdict
                hit = _app_build_in_text(line, os.path.dirname(path))
                if hit:
                    return (APP_BUILD, f'make {target} (la receta llama a: {hit[1]})')
            todo.extend((p, depth + 1) for p in prereqs)
        return None
    if APP_MAKE_RE.match(target):
        return (APP_BUILD, f'make {target} (por su nombre: compila una app)')
    return None


def _check(argv):
    """Apply the heavy rules to a fully unwrapped argv. Returns (kind, reason) or None. The static analyses come last, and
    only in the look for them."""
    return _heavy_rules(argv) or (_check_analysis(argv) if _ANALYSES else None)


def _heavy_rules(argv):
    prog = _base(argv[0])
    args = argv[1:]
    joined = ' '.join(argv)

    if prog == 'emulator' and '-avd' in args:
        return ('emulator', 'emulador de Android (emulator -avd)')
    if prog.startswith('qemu-system') and (any('-avd' in a for a in args) or 'Android/Sdk/emulator' in joined):
        return ('emulator', 'proceso qemu del emulador de Android')

    if prog in ('gradlew', 'gradle', 'gradlew.bat'):
        tasks = _gradle_tasks(args)
        return _gradle_verdict(tasks) if tasks else None
    for main in GRADLE_MAINS:
        if main in argv:
            tasks = _gradle_tasks(argv[argv.index(main) + 1:])
            return _gradle_verdict(tasks, True) if tasks else None
    hit = _app_tool_build(prog, args)
    if hit:
        return hit
    if 'maestro.cli.AppKt' in joined and 'test' in args:
        return ('e2e', 'maestro test (flujos e2e en el emulador)')

    if prog in ML_PROGS or (prog == 'accelerate' and _positionals(args)[:1] == ['launch']):
        if any(a in ('--version', '--help', '-h') for a in args):
            return None
        return ('ml', f'{prog} (modelo de ML: RAM y CPU/GPU altas durante minutos)')

    if prog == 'ffmpeg':
        return _check_ffmpeg(args)
    if prog == 'remotion' and _positionals(args)[:1] == ['render']:
        return ('render', 'remotion render (render de vídeo: todos los núcleos durante minutos)')

    if prog in ('npm', 'pnpm', 'yarn', 'bun'):
        return _check_node_pm(prog, args)
    if prog == 'maestro' and _positionals(args)[:1] == ['test']:
        return ('e2e', 'maestro test (flujos e2e en el emulador)')
    if prog == 'playwright' and _positionals(args)[:1] == ['test']:
        return _check_playwright(args)
    if argv[0].endswith('e2e/run.sh'):
        return ('e2e', 'e2e/run.sh (suite e2e en el emulador)')

    if prog in ('jest', 'vitest'):
        return _check_jest(prog, args)
    if prog in ('pytest', 'py.test'):
        return _check_pytest(args)
    if prog == 'phpunit':
        return _check_phpunit(args)

    if prog in ('make', 'gmake'):
        return _check_make(args)
    return None


def _note_names(*texts):
    """Remember that one of these texts names a static analysis (`phpstan`, `stan:ci`, `psalm`)."""
    global _NAMED
    _NAMED = _NAMED or any('stan' in text or 'psalm' in text for text in texts)


def _look_for_analyses(look, *args):
    """`look(*args)` again, now seeing the static analyses. Whoever decides looks first without them, as if they did not exist,
    and keeps whatever it finds: beside an analysis nothing can lose its kind, its group or its places."""
    global _ANALYSES, _COLLECT
    saved = (_ANALYSES, _COLLECT)
    _ANALYSES, _COLLECT = True, None
    try:
        return look(*args)
    finally:
        _ANALYSES, _COLLECT = saved


def _check_analysis(argv):
    """phpstan or psalm, by their name or as a composer script; a make target is told in `_check_make`."""
    prog, args = _base(argv[0]), argv[1:]
    if prog == 'composer':
        pos = _positionals(args, {'-d', '--working-dir'})
        if pos[:1] == ['exec'] and len(pos) > 1:
            return _check_static(_base(pos[1]), args[args.index(pos[1]) + 1:])
        pos = pos[1:] if pos[:1] in (['run'], ['run-script']) else pos
        return _static_hit(f'composer {pos[0]}') if pos and _static_name(pos[0]) and not set(args) & STATIC_NO_RUN else None
    if argv == [prog]:     # the bare word is a `case` pattern of a script; a run names its path or has arguments
        return None
    return _check_static(prog[:-len('.phar')] if prog.endswith('.phar') else prog, args)


def _static_hit(what):
    return (STATIC, f'{what} (análisis estático: un proceso por núcleo)')


def _check_static(prog, args):
    """phpstan or psalm over the project. Light: what analyses nothing, one process (`--debug`, `--threads=1`) and a few
    explicit files, which phpstan does not share out among processes."""
    if prog not in STATIC_TOOLS or set(args) & STATIC_NO_RUN:
        return None
    alone = '--debug' in args if prog == 'phpstan' else \
        '--threads=1' in args or ('--threads', '1') in zip(args, args[1:])
    if alone:
        return None
    files = [a for a in _positionals(args, STATIC_VALUE_OPTS) if a not in ('analyse', 'analyze')]
    if files and len(files) <= MAX_LIGHT_TEST_FILES and all(f.endswith('.php') and not glob.has_magic(f) for f in files):
        return None
    return _static_hit(prog)


def _static_name(name):
    """Is this composer script or make target the analysis (`phpstan`, `stan:ci`), and not its install or its help?"""
    return bool(STATIC_NAME_RE.match(name)) and not set(re.split(r'[:_-]', name)) & STATIC_OTHER_WORDS


def _static_script(argv):
    """A shell script told by name to run the analysis (`checks.sh lint phpstan`), and not to install it; what else it does is
    not known."""
    words = {word for name in [_base(argv[0])] + argv[1:] if name[:1] != '-' for word in re.split(r'[.:_-]', name)}
    if argv[0].endswith('.sh') and set(argv[1:]) & set(STATIC_TOOLS) and not (words | set(argv[1:])) & (
            STATIC_OTHER_WORDS | STATIC_NO_RUN):
        return _static_hit(' '.join([_base(argv[0])] + argv[1:]))
    return None


def _foreign_script(argv, stages):
    """'python' or 'other' when a script is not shell, by the interpreter before it or by its extension, else None."""
    before = _base(stages[-2][0]) if stages and len(stages) > 1 else ''
    if before.startswith('python') or argv[0].endswith('.py'):
        return 'python'
    return 'other' if before in ('node', 'nodejs', 'php') else None


def _static_in_python(text, depth, outside):
    """A static analysis that a Python program runs: the program of a call that starts one (`PYTHON_RUNS`), written there. Its
    name anywhere else is only text. A suite that the same program runs beside it gives its kind first."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    hits = []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or getattr(call.func, 'attr', getattr(call.func, 'id', '')) not in PYTHON_RUNS:
            continue
        listed = call.args and isinstance(call.args[0], (ast.List, ast.Tuple))
        words = [w.value if isinstance(w, ast.Constant) and isinstance(w.value, str) else '?'
                 for w in (call.args[0].elts if listed else call.args)]
        if words and (listed or len(words) > 1):
            hits.append(_classify_one(words, depth + 1, outside))
        elif words:
            hits.append(classify_command(words[0], depth + 1, outside))
    hits = [hit for hit in hits if hit]
    if not any(hit[0] == STATIC for hit in hits):
        return None
    return next((hit for hit in hits if hit[0] != STATIC), hits[0])


def _check_ffmpeg(args):
    """A video encode is heavy (it takes several cores); a single
    frame (a poster), an audio-only conversion or an info flag is not."""
    if not args or any(a in FFMPEG_INFO_OPTS for a in args):
        return None
    for i, a in enumerate(args):
        if a in ('-vframes', '-frames:v', '-frames') and args[i + 1:i + 2] == ['1']:
            return None
    video_opts = any(a in FFMPEG_VIDEO_OPTS or a.startswith(('-c:v', '-codec:v')) for a in args)
    video_out = any(a.lower().endswith(VIDEO_EXTS) for a in _positionals(args, FFMPEG_VALUE_OPTS))
    if '-i' in args and (video_opts or video_out):
        return ('render', 'ffmpeg codificando vídeo (todos los núcleos durante minutos)')
    return None


def _explicit_files(operands, is_file):
    """{resolved path: 1} for the operands that name test files (node ids `f.py::t` and `f.ts:42` count as their
    file; a glob counts each file it matches)."""
    files = {}
    for a in operands:
        if _is_expansion(a):
            continue
        name = a.split('::', 1)[0]
        tail = name.rsplit(':', 1)
        if len(tail) == 2 and tail[1].isdigit():
            name = tail[0]
        if not is_file(name):
            continue
        path = _resolve_path(name)
        for match in (glob.glob(path) if glob.has_magic(path) else [path]):
            files[os.path.normpath(match)] = 1
    return files


def _too_many_files(files, runner):
    if len(files) > MAX_LIGHT_TEST_FILES:
        kind = 'e2e' if runner == 'playwright' else 'tests'
        return (kind, f'{runner} con {len(files)} ficheros de tests (más de {MAX_LIGHT_TEST_FILES}: es un trozo '
                      'de la suite)')
    return None


def _note_light_run(runner, files):
    """Remember a light test run for `light_test_files` (the gate's series of batches)."""
    if _COLLECT is not None and files:
        _COLLECT.append((runner, dict(files)))


def _check_pytest(args):
    if any(a in PYTEST_NO_RUN_OPTS or a.startswith('--list-') for a in args):
        return None
    operands = _positionals(args, PYTEST_VALUE_OPTS)
    files = _explicit_files(operands, lambda a: a.endswith('.py'))
    if any('.py' in a or '::' in a for a in args):
        hit = _too_many_files(files, 'pytest')
        if not hit:
            _note_light_run('pytest', files)
        return hit
    if any(a == '-k' or (a.startswith('-k') and not a.startswith('--')) for a in args):
        return None
    if any(_is_expansion(a) for a in operands):
        return None
    if _small_test_target(operands):
        _note_light_run('pytest', _target_units(operands))
        return None
    return ('tests', 'pytest sin fichero ni filtro (suite completa)')


def _check_phpunit(args):
    if any(a in PHPUNIT_NO_RUN_OPTS or a.startswith('--list-') for a in args):
        return None
    operands = _positionals(args, PHPUNIT_VALUE_OPTS)
    if any(a in PHPUNIT_FILTER_OPTS or a.startswith(tuple(o + '=' for o in PHPUNIT_FILTER_OPTS)) for a in args):
        return None
    if any(a.endswith('.php') for a in operands):
        files = _explicit_files(operands, lambda a: a.endswith('.php'))
        hit = _too_many_files(files, 'phpunit')
        if not hit:
            _note_light_run('phpunit', files)
        return hit
    if any(_is_expansion(a) for a in operands):
        return None
    if _small_test_target(operands):
        _note_light_run('phpunit', _target_units(operands))
        return None
    return ('tests', 'phpunit sin filtro ni fichero (suite completa)')


def _check_playwright(args):
    """Every `playwright test` that runs something starts browsers: one spec file, a filter or a few files are `browser`
    (heavy, but the short lane takes it); without a target, or with too many files, it is the suite (`e2e`)."""
    if any(a in ('--list', '--help', '-h', '--version') for a in args):
        return None
    one = ('browser', 'playwright test con ficheros o filtro (abre navegadores; si dura menos de 5 min: heavy-job run '
                      '--short)')
    if any(a in ('--grep', '-g') or a.startswith('--grep=') for a in args):
        return one
    operands = _positionals(args, PLAYWRIGHT_VALUE_OPTS)[1:]   # drop the `test` subcommand
    files = _explicit_files(operands, lambda a: a.endswith(('.ts', '.js', '.mjs', '.tsx')))
    for a in operands:
        spec = a.rsplit(':', 1)[0] if a.rsplit(':', 1)[-1].isdigit() else a    # file.spec.ts:42
        if spec.endswith(('.ts', '.js', '.mjs', '.tsx')):
            return _too_many_files(files, 'playwright') or one
        if _is_expansion(a):
            return one
    if _small_test_target(operands):
        return one
    return ('e2e', 'playwright test (suite e2e)')


def _check_node_pm(prog, args):
    pos = _positionals(args, NPM_VALUE_OPTS)
    sub = pos[0] if pos else None
    if sub is None:
        return ('install', 'yarn (instalación completa de dependencias)') if prog == 'yarn' else None
    if prog == 'npm' and sub in ('ci', 'clean-install', 'install-clean'):
        return ('install', 'npm ci (instalación limpia de dependencias)')
    if sub in ('install', 'i') and len(pos) == 1:
        return ('install', f'{prog} {sub} sin paquetes (instalación completa de dependencias)')
    if sub in ('test', 't', 'tst'):
        hit = _package_script_build(prog, 'test', args)
        return hit or ('tests', f'{prog} test (suite completa)')
    script = None
    if sub in ('run', 'run-script', 'rum', 'urn') and len(pos) > 1:
        script = pos[1]
    elif prog in ('yarn', 'pnpm') and sub not in ('install', 'i', 'add', 'remove', 'exec', 'dlx'):
        script = sub
    if script:
        hit = _package_script_build(prog, script, args)
        if hit:
            return hit
    if script and TEST_SCRIPT_RE.match(script) and script not in NOT_HEAVY_SCRIPTS:
        return ('tests', f'{prog} run {script} (suite de tests)')
    return None


def _check_jest(prog, args):
    if any(a in ('--version', '--help', '-h', '--listTests', '--showConfig') for a in args):
        return None
    if any(a in JEST_FILTER_OPTS or a.startswith(tuple(o + '=' for o in JEST_FILTER_OPTS if o.startswith('--')))
           for a in args):
        return None
    operands = _positionals(args, JEST_VALUE_OPTS)
    paths = [a for a in operands if ('/' in a or a.endswith(PATH_EXTS)) and not _is_expansion(a)]
    if paths:
        files = _explicit_files(paths, lambda a: True)
        hit = _too_many_files(files, prog)
        if not hit:
            _note_light_run(prog, files)
        return hit
    if any(_is_expansion(a) for a in operands):
        return None
    targets = [a for a in operands if a not in ('run', 'watch', 'dev', 'related')]
    if _small_test_target(targets):
        _note_light_run(prog, _target_units(targets))
        return None
    return ('tests', f'{prog} sin ruta de fichero (suite completa)')


def _check_make(args):
    targets = []
    dry = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--':
            targets.extend(args[i + 1:])
            break
        if a in ('-j', '--jobs'):
            if i + 1 < len(args) and args[i + 1].isdigit():
                i += 1
        elif a in MAKE_VALUE_OPTS:
            i += 1
        elif a.startswith('-'):
            if a in MAKE_DRY_LONG or (not a.startswith('--') and a[1:].isalpha() and ('n' in a[1:] or 'q' in a[1:])):
                dry = True
        elif '=' not in a:
            targets.append(a)
        i += 1
    if dry:
        return None
    for t in targets:
        if t in MAKE_NOT_HEAVY or t.endswith(MAKE_NOT_HEAVY_SUFFIX):
            continue
        hit = _make_target_build(t, args)
        if hit:
            return hit
        if MAKE_RENDER_RE.match(t):
            return ('render', f'make {t} (render de vídeo: todos los núcleos durante minutos)')
        if MAKE_HEAVY_RE.match(t):
            return ('gate', f'make {t} (puerta de calidad o suite)')
    static = [t for t in targets if _static_name(t)] if _ANALYSES else []
    return _static_hit(f'make {static[0]}') if static else None


def classify_argv(argv):
    """Classify ONE simple command given as an argv list. Returns (kind, reason) or None (light)."""
    global _NAMED
    _NAMED = False
    _note_names(*map(str, argv))
    return _classify_one(argv) or (_look_for_analyses(_classify_one, argv) if _NAMED else None)


def _classify_one(argv, _depth=0, _outside=False):
    """One look at a simple command. With `_outside` a `heavy-job run|hold ...` is not looked into: whatever it wraps already
    holds a slot."""
    argv = [str(a) for a in argv]
    if _depth > MAX_DEPTH:
        return None
    batched = False
    via_shell = False
    stages = []
    for _ in range(40):
        argv = _strip_leading(argv)
        if not argv:
            return None
        stages.append(argv)
        prog = _base(argv[0])
        if _outside and prog == 'heavy-job' and argv[1:2] and argv[1] in ('run', 'hold'):
            return None
        step = _wrapper_step(prog, argv[1:])
        if step is None:
            step = _interpreter_step(prog, argv[1:])
            via_shell = step is not None and step[0] == 'argv' and prog in SHELLS
        if step is None:
            return _judge(argv, batched, via_shell, _depth, _outside, stages)
        if step[0] in ('argv', 'batch'):
            batched = batched or step[0] == 'batch'
            argv = step[1]
            if len(argv) == 1 and re.search(r'\s', argv[0]):  # `ddev exec "npm ci && npm test"`
                return classify_command(argv[0], _depth + 1, _outside)
        elif step[0] == 'cmd':
            return classify_command(step[1], _depth + 1, _outside)
        elif step[0] == 'hit':
            return step[1]
        else:
            return None
    return None


def _judge(argv, batched, via_shell, depth, outside, stages=None):
    """The verdict on a fully unwrapped argv: the heavy rules, then a test runner run in a loop or by a batcher,
    then a script judged by its content, then the project's own declared heavy commands."""
    hit = _check(argv)
    if hit:
        return hit
    runner = _test_runner(argv)
    if runner and (batched or _LOOP > 0):
        how = 'por lotes (xargs, parallel o find -exec)' if batched else 'dentro de un bucle'
        if _COLLECT:
            _COLLECT.pop()      # it is not a light run after all
        return ('e2e' if runner == 'playwright' else 'tests',
                f'{runner} {how}: lote tras lote es la suite entera')
    if not runner and not (set(argv[1:]) & DRY_RUN_FLAGS):   # `release.sh --dry-run` builds nothing
        language = _foreign_script(argv, stages)
        python = _read_script(argv[0], True) if language == 'python' and depth < MAX_DEPTH else None
        if python:
            _note_names(python[1])
        hit = None
        if not (_ANALYSES and language):
            hit = _script_check(argv[0], via_shell, depth, outside)
        elif python:
            hit = _static_in_python(python[1], depth, outside)
            hit = hit and (hit[0], f'el script {_base(python[0])} corre {hit[1]}')
        if hit:
            return hit
    return _declared_heavy(argv, stages) or (_static_script(argv) if _ANALYSES else None)


def classify_process(argv, cwd=None):
    """`classify_argv` for a running process (heavy-job's scan): relative paths resolve against its `cwd`. The variables
    its command line assigns end with it, so the verdict of one process never depends on those classified before."""
    global _CWD, _VARS
    saved = (_CWD, _VARS)
    _CWD, _VARS = cwd or _CWD, {}
    try:
        return classify_argv(argv)
    finally:
        _CWD, _VARS = saved


def classify_command(command, _depth=0, _outside=False, cwd=None):
    """Classify a shell command line. Returns (kind, reason) for the first heavy simple command, else None. A static analysis
    is looked for only when nothing else there is heavy (`_look_for_analyses`).

    `cwd` is the directory the line starts in (default: the process cwd); `cd X` inside the line moves it, so
    relative test directories are counted where the command would really run."""
    global _NAMED
    _NAMED = _NAMED and _depth > 0
    _note_names(command)
    found = _classify_line(command, _depth, _outside, cwd)
    if found or _depth or _ANALYSES or not _NAMED or _FIND_APP or _FIND_STACK or _FIND_TIMED:
        return found
    return _look_for_analyses(_classify_line, command, _depth, _outside, cwd)


def _classify_line(command, _depth, _outside, cwd):
    """One look at a line. In the look for analyses, a suite that a container runs beside one of them gives its kind first."""
    global _CWD, _LOOP
    if _depth > MAX_DEPTH:
        return None
    saved = _CWD
    saved_loop = _LOOP
    saved_depth = len(_LOOPS)
    static = None
    if cwd:
        _CWD = cwd
    try:
        for argv in _split_commands(command):
            if argv[:1] == ['cd'] and len(argv) == 2 and not argv[1].startswith('-') and not _is_expansion(argv[1]):
                _CWD = os.path.normpath(_resolve_path(argv[1]))
                continue
            first = argv[0] if argv else ''
            if first in ('for', 'while', 'until', 'select'):
                counts = _loop_counts(argv)
                _LOOPS.append(counts)
                _LOOP += 1 if counts else 0
            elif first == 'done':
                if len(_LOOPS) > saved_depth:
                    _LOOP -= 1 if _LOOPS.pop() else 0
                continue
            words = argv[1:] if first in ('export', 'local', 'declare', 'readonly') else argv
            if words and all(ASSIGN_RE.match(w) for w in words):
                for w in words:
                    name, _, value = w.partition('=')
                    expanded = _expand_vars(value)
                    if expanded is not None and not name.endswith('+') and '[' not in name:
                        _VARS[name] = expanded
                continue
            result = _timed_run(argv, _depth) if _FIND_TIMED else _classify_one(argv, _depth, _outside)
            if result and ((not _FIND_APP and not _FIND_STACK) or (_FIND_APP and result[0] == APP_BUILD)
                           or (_FIND_STACK and result[0] == STACK)):
                if result[0] != STATIC:
                    return result
                static = static or result
        return static
    finally:
        _CWD = saved
        _LOOP = saved_loop
        del _LOOPS[saved_depth:]


def find_app_build(command, cwd=None):
    """('app-build', reason) when any simple command of this line produces an app artifact, else None. Unlike
    `classify_outside_semaphore` it looks inside `heavy-job run|hold` and inside scripts that gate themselves: a
    slot does not make a local app build acceptable. `cd X &&`, `bash -c`, `nohup`, `npx`, package scripts and
    make targets are followed like everywhere else; other heavy kinds are ignored here."""
    global _FIND_APP, _VARS, _RESOLVE
    saved = (_FIND_APP, _VARS, _RESOLVE)
    _FIND_APP, _VARS, _RESOLVE = True, {}, 0
    try:
        return classify_command(command, 0, False, cwd)
    finally:
        _FIND_APP, _VARS, _RESOLVE = saved


def find_stack_start(command, cwd=None):
    """(`stack`, reason) when a simple command of this line starts containers outside `heavy-job run|hold`: `ddev start`
    or `restart`, `docker compose up` (not `--dry-run`) or `docker-compose up`, and `docker run` or `podman run` without
    `--rm` (a one-shot container is short-lived). Everything else, including every other heavy kind, is ignored here:
    this is a separate question from `classify_command`, whose answer for these commands never changes. A simple command
    that really runs `heavy-job run|hold -- CMD` is covered and not judged, like in `classify_outside_semaphore`; a
    script that does not gate itself is judged by its commands. With `stack_admission` on the gate denies the bare call."""
    global _FIND_STACK, _VARS
    saved = (_FIND_STACK, _VARS)
    _FIND_STACK, _VARS = True, {}
    try:
        return classify_command(command, 0, True, cwd)
    finally:
        _FIND_STACK, _VARS = saved


def classify_outside_semaphore(command, cwd=None):
    """Like classify_command, but a simple command that really runs `heavy-job run|hold -- CMD` (after the usual
    wrapper stripping: `cd X &&`, `VAR=v`, `nohup`, `timeout`, `bash -c "..."`...) counts as covered and its CMD is
    not judged. Every other simple command of the line is judged: `heavy-job run -- npm ci && npm test` is heavy
    because of `npm test`. Merely mentioning `heavy-job` (`echo heavy-job; npm ci`) covers nothing. Used by the hook."""
    global _VARS
    saved = _VARS
    _VARS = {}
    try:
        return classify_command(command, 0, True, cwd)
    finally:
        _VARS = saved


def light_test_files(command, cwd=None):
    """The light test runs of a line outside the semaphore, as a list of (runner, {path: test files}); empty when the
    line is heavy or runs no test runner on named files (used by the gate for the series of batches)."""
    global _COLLECT
    saved = _COLLECT
    _COLLECT = []
    try:
        if classify_outside_semaphore(command, cwd):
            return []
        return list(_COLLECT)
    finally:
        _COLLECT = saved


def _light_tool(prog, args):
    """Name of a known light tool (type checker, linter, formatter) run by this unwrapped argv, else None."""
    if prog in LIGHT_TOOLS:
        return prog
    if prog in ('npm', 'pnpm', 'yarn', 'bun'):
        pos = _positionals(args, NPM_VALUE_OPTS)
        script = None
        if pos[:1] and pos[0] in ('run', 'run-script') and len(pos) > 1:
            script = pos[1]
        elif pos and prog != 'npm':
            script = pos[0]
        if script and LIGHT_SCRIPT_RE.match(script):
            return f'{prog} run {script}'
    if prog in ('make', 'gmake'):
        targets = [a for a in _positionals(args, MAKE_VALUE_OPTS) if '=' not in a and not a.isdigit()]
        if targets and all(LIGHT_MAKE_RE.match(t) for t in targets):
            return f'make {" ".join(targets)}'
    return None


def command_leaves(command, depth=0):
    """What every simple command of a shell line really runs, after the same unwrapping as the classifier:
    a list of ('heavy', kind), ('tool', name) for a known light tool, ('trivial',) for `cd`, `echo`... and
    ('opaque',) for anything else (a script, `python -c`, an unknown program)."""
    global _CWD
    if depth > MAX_DEPTH:
        return [('opaque',)]
    saved = _CWD
    out = []
    try:
        for argv in _split_commands(command):
            if argv[:1] == ['cd'] and len(argv) == 2 and not argv[1].startswith('-') and not _is_expansion(argv[1]):
                _CWD = os.path.normpath(_resolve_path(argv[1]))
                out.append(('trivial',))
                continue
            out.extend(argv_leaves(argv, depth))
        return out
    finally:
        _CWD = saved


def argv_leaves(argv, depth=0):
    """`command_leaves` for one argv (see there)."""
    argv = [str(a) for a in argv]
    if depth > MAX_DEPTH:
        return [('opaque',)]
    for _ in range(40):
        argv = _strip_leading(argv)
        if not argv:
            return [('trivial',)]
        prog = _base(argv[0])
        step = _wrapper_step(prog, argv[1:])
        if step is None:
            step = _interpreter_step(prog, argv[1:])
        if step is None:
            hit = _check(argv)
            if hit:
                return [('heavy', hit[0])]
            tool = _light_tool(prog, argv[1:])
            if tool:
                return [('tool', tool)]
            if _ANALYSES and _static_script(argv):
                return [('heavy', STATIC), ('opaque',)]
            return [('trivial',)] if prog in TRIVIAL_PROGS else [('opaque',)]
        if step[0] == 'argv':
            argv = step[1]
            if len(argv) == 1 and re.search(r'\s', argv[0]):
                return command_leaves(argv[0], depth + 1)
        elif step[0] == 'cmd':
            return command_leaves(step[1], depth + 1)
        elif step[0] == 'hit':
            return [('heavy', step[1][0])]
        else:
            return [('opaque',)]
    return [('opaque',)]


def pool_for(argv, declared_kind=None):
    """(pool, reason): which pool a job takes. Only what does not compile apps nor run tests goes to the light
    pool, and the command decides before the declared kind (`--kind gate` labels both `make ci` and `tsc -b`):
      - anything the classifier calls heavy other than an install (tests, e2e, build, gate, emulator, ml) -> cpu,
        whatever --kind says;
      - a command made only of installs, known light tools and trivial commands -> light;
      - a static analysis that uses every core (`uses_every_core`) the same, unless --kind names a kind that is not light;
      - an opaque command (a script) -> light only when --kind is a light kind, else cpu (the safe default)."""
    leaves, seen = argv_leaves(argv), _look_for_analyses(argv_leaves, argv)
    for leaf in leaves + seen:
        if leaf[0] == 'heavy' and leaf[1] not in LIGHT_KINDS:
            return CPU_POOL, f'el comando lleva un trabajo de tipo {leaf[1]}'
    if ('heavy', STATIC) in seen and (declared_kind is None or declared_kind in LIGHT_KINDS):
        leaves = seen
    known = [leaf for leaf in leaves if leaf[0] in ('heavy', 'tool')]
    if known and all(leaf[0] != 'opaque' for leaf in leaves):
        names = [leaf[1] if leaf[0] == 'tool' else 'análisis estático' if leaf[1] == STATIC else 'instalar dependencias'
                 for leaf in known]
        return LIGHT_POOL, f'solo {", ".join(dict.fromkeys(names))}: ni compila apps ni corre tests'
    if declared_kind in LIGHT_KINDS:
        return LIGHT_POOL, f'--kind {declared_kind}'
    return CPU_POOL, 'puede compilar o correr tests (por defecto)'


def uses_every_core(argv):
    """Does this command run a static analysis with a worker per core (phpstan, psalm)? In the rest group it is the only one
    the processor rule holds back."""
    return ('heavy', STATIC) in _look_for_analyses(argv_leaves, argv)


def light_kind_of(argv):
    """The kind a light-only command gets when no --kind is given: typecheck, lint or install."""
    leaves = argv_leaves(argv)
    tools = [leaf[1] for leaf in leaves if leaf[0] == 'tool']
    if any(leaf[0] == 'heavy' for leaf in leaves):
        return 'install'
    if any(t.split()[-1] in TYPECHECK_TOOLS or 'type' in t or t.endswith(' tsc') for t in tools):
        return 'typecheck'
    return 'lint' if tools or uses_every_core(argv) else None


# Worker processes of test runners: (runner, regex over ONE argv element, names that identify a live runner when
# they appear in the parent's command line). jest-worker is also the worker pool of Metro and Expo, hence the
# extra names: a live bundler must never look like an orphaned test run. Playwright's entries were checked in
# the installed node_modules (runner/processHost.js forks lib/common/process.js; older versions use
# lib/worker/workerProcessEntry.js and lib/loader/loaderProcessEntry.js).
ORPHAN_PATTERNS = (
    ('vitest', re.compile(r'vitest/dist/(workers/[A-Za-z0-9_.-]+|worker|child)\.js$'), ('vitest',)),
    ('jest', re.compile(r'jest-worker/build/(workers/)?(processChild|threadChild)\.js$'),
     ('jest', 'metro', 'react-native', 'expo')),
    ('playwright', re.compile(r'playwright/lib/(common/process|worker/workerProcessEntry'
                              r'|loader/loaderProcessEntry)\.js$'), ('playwright',)),
)


def orphan_test_worker(argv, parent_argv):
    """Is `argv` a test-runner worker whose runner is gone? Returns ('tests', reason) or None.

    A worker is orphaned when its parent's command line does not mention the runner (the parent is `systemd
    --user`, init, a shell... or no longer readable): the runner was killed (`pkill vitest`) and nobody will
    ever collect the worker's result, yet it can keep spinning. `parent_argv` is None/[] when unreadable."""
    for arg in argv[1:]:
        for runner, pattern, parent_names in ORPHAN_PATTERNS:
            if not pattern.search(arg):
                continue
            parent_text = ' '.join(parent_argv or []).lower()
            if any(name in parent_text for name in parent_names):
                return None
            return ('tests', f'worker huérfano de {runner} (su runner ya no existe)')
    return None
