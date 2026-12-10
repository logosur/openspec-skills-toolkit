"""The shell structure of a Bash-tool command, as the waits detector and the launch gate need it.

A command is a list of segments (separated by `;`, `&&`, `||`, `&` and newlines), each a pipeline of stages (separated
by `|`). Compound commands (`until/while/for … done`, `if … fi`, `case … esac`, `{ … }`, `( … )`) are one stage, and
quotes, `$( … )`, `${ … }` and back quotes are kept whole, so a `;` inside a loop or a quoted script never splits it.

This module knows nothing about waits: `waits.py` judges each stage. It imports nothing of the package and never runs
anything, so the launch gate can load it on every call.
"""
import functools
import os
import re
import shlex

OPENERS = {'until': 'done', 'while': 'done', 'for': 'done', 'select': 'done', 'if': 'fi', 'case': 'esac'}
CLOSERS = ('done', 'fi', 'esac', '}')
# after these words the next word is a command again (so `do sleep 1; done` and `then break; fi` are read as such)
CONTINUE = ('do', 'then', 'else', 'elif', '!', 'time', '{', 'until', 'while', 'if')
# commands that run the rest of their words as the command: after them the next word is a command too
PREFIXES = ('timeout', 'nice', 'ionice', 'env', 'nohup', 'setsid', 'exec', 'command', 'builtin', 'time', 'stdbuf')
METACHARS = ' \t\n;&|<>()'
ASSIGNMENT = re.compile(r'^[A-Za-z_]\w*\+?=')


# ---------------------------------------------------------------- lexing

def skip_parens(text, i):
    """Index after the `)` that closes the `(` at `text[i]`, quotes and nested parentheses kept whole."""
    depth, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '\\':
            i += 2
            continue
        if c == "'":
            k = text.find("'", i + 1)
            i = n if k < 0 else k + 1
            continue
        if c == '"':
            i = skip_double(text, i)
            continue
        if c == '`':
            i = skip_back(text, i)
            continue
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def skip_double(text, i):
    """Index after the `"` that closes the one at `text[i]`."""
    i, n = i + 1, len(text)
    while i < n:
        c = text[i]
        if c == '\\':
            i += 2
            continue
        if c == '"':
            return i + 1
        if text.startswith('$(', i):
            i = skip_parens(text, i + 1)
            continue
        if c == '`':
            i = skip_back(text, i)
            continue
        i += 1
    return n


def skip_back(text, i):
    i, n = i + 1, len(text)
    while i < n:
        if text[i] == '\\':
            i += 2
            continue
        if text[i] == '`':
            return i + 1
        i += 1
    return n


def read_word(text, i):
    """Index after the shell word that starts at `text[i]`."""
    n = len(text)
    while i < n:
        c = text[i]
        if c in METACHARS:
            break
        if c == '\\':
            i += 2
            continue
        if c == "'":
            k = text.find("'", i + 1)
            i = n if k < 0 else k + 1
            continue
        if c == '"':
            i = skip_double(text, i)
            continue
        if c == '`':
            i = skip_back(text, i)
            continue
        if c == '$' and text.startswith('$(', i):
            i = skip_parens(text, i + 1)
            continue
        if c == '$' and text.startswith('${', i):
            k = text.find('}', i)
            i = n if k < 0 else k + 1
            continue
        i += 1
    return min(i, n)


def unquote_delimiter(word):
    """The text a here-document's closing line has to be: the delimiter word without its quotes or backslashes."""
    return re.sub(r"""['"\\]""", '', word)


def heredoc_body(text, i, end, delimiter, strip_tabs):
    """(start, end, next) of the here-document body that begins at line `i`: it runs to a line that is exactly its
    delimiter (leading tabs ignored for `<<-`); `end` is where that line starts and `next` where the text goes on. A body
    with no closing line runs to the end of the text."""
    start = i
    while i < end:
        nl = text.find('\n', i, end)
        line_end = end if nl < 0 else nl
        line = text[i:line_end].lstrip('\t') if strip_tabs else text[i:line_end]
        following = line_end + 1 if nl >= 0 else end
        if line == delimiter:
            return start, i, following
        i = following
    return start, end, end


SHELLS = ('bash', 'sh', 'zsh', 'dash')
# commands that hand their standard input on to the next stage of a pipeline: `cat <<EOF | bash` feeds that shell
PASSTHROUGH = ('cat', 'tee', 'envsubst')
SHELL_VALUED = ('-o', '+o', '-O', '+O', '--rcfile', '--init-file')


def feeds_shell(ws):
    """True when the simple command whose words are `ws` ([{v}], after any leading keyword) reads its program from its
    standard input: a shell with no `-c` and no script file (`bash`, `sh -s -- a b`, `bash -`, `zsh -e`), or `source`
    of `/dev/stdin`. A shell that runs `-c` or a file reads that, and the here-document is plain input to it."""
    k, _bounds, _assigns = strip_prefixes(ws)
    if k >= len(ws):
        return False
    name, args = command_name(ws[k]['v']), [w['v'] for w in ws[k + 1:]]
    if name in ('source', '.'):
        return bool(args) and args[0] in ('/dev/stdin', '/dev/fd/0')
    if name not in SHELLS:
        return False
    stdin, i = False, 0
    while i < len(args):
        a = args[i]
        if a == '-':
            stdin, i = True, i + 1
            break
        if a == '--':
            i += 1
            break
        if a in SHELL_VALUED:
            i += 2
        elif a.startswith('--'):
            i += 1
        elif re.fullmatch(r'[-+][A-Za-z]+', a):
            if a[0] == '-' and 'c' in a:
                return False
            stdin = stdin or (a[0] == '-' and 's' in a)
            i += 2 if a[-1] in 'oO' else 1
        else:
            break
    return stdin or i >= len(args)


def heredoc_consumer(text, out, index):
    """Where the first word of the shell stage that reads the here-document opened by `out[index]` starts, or None when
    the body is not shell code: the stage with the `<<` is itself a shell that takes its program from standard input,
    or it is `cat`/`tee` and a later stage of the same pipeline is one (`cat <<EOF | sh -s`)."""
    depth = out[index]['depth']
    before = out[index - 1] if index else None
    if before and before['t'] == 'word' and before['e'] == out[index]['s'] and re.fullmatch(r'\d+', before['w']) \
            and before['w'] != '0':
        return None                         # `3<<EOF` is not the input of the command
    lo = index
    while lo > 0 and out[lo - 1]['depth'] >= depth and not (out[lo - 1]['t'] in ('sep', 'pipe') and out[lo - 1]['depth'] == depth):
        lo -= 1
    chain = []
    while lo <= len(out) - 1:
        hi = lo
        while hi < len(out) and out[hi]['depth'] >= depth and not (out[hi]['t'] in ('sep', 'pipe') and out[hi]['depth'] == depth):
            hi += 1
        if hi > lo and out[lo]['t'] in ('word', 'kw'):
            ws, _redirs = words(text, out[lo]['s'], out[hi - 1]['e'])
            while ws and ws[0]['t'] == 'kw' and ws[0]['w'] in ('then', 'else', 'elif', 'do', '!', 'time'):
                ws = ws[1:]
            if ws and ws[0]['t'] != 'kw':
                chain.append((lo <= index < hi, ws))
        if hi >= len(out) or out[hi]['t'] != 'pipe' or out[hi]['depth'] != depth:
            break
        lo = hi + 1
    for position, (own, ws) in enumerate(chain):
        if own:
            if feeds_shell(ws):
                return ws[0]['s']
            k, _bounds, _assigns = strip_prefixes(ws)
            if k < len(ws) and command_name(ws[k]['v']) in PASSTHROUGH:
                for _own, later in chain[position + 1:]:
                    if feeds_shell(later):
                        return later[0]['s']
            return None
    return None


REDIRECTION = re.compile(r'&>>?|<<<|<<-?|>>|<>|>&|<&|>\||[<>]')


def tokens(text, start=0, end=None, bodies=None):
    """The tokens of `text[start:end]`, each a dict {t, s, e, w, depth}: `t` is `word`, `kw` (a reserved word where a
    command starts), `open`/`close` (a subshell or group parenthesis), `redir`, `sep` (`;`, `&&`, `||`, `&`, a
    newline) or `pipe`; `depth` is the nesting outside the token (an opener and its closer have the same depth).
    The body of a here-document is data and gives no tokens; when `bodies` is a list, each body that a shell reads as
    its program is appended to it as {s, e, consumer} (the span of the body, and where the shell stage starts)."""
    end = len(text) if end is None else end
    text = text[:end]
    out, stack, i, at_cmd, prefix_mode = [], [], start, True, False
    heredocs, expect, expect_at = [], None, 0   # delimiters waiting for their body, and the `<<`/`<<-` that expects one
    while i < end:
        c = text[i]
        if c in ' \t':
            i += 1
            continue
        if c == '\\' and text.startswith('\\\n', i):
            i += 2
            continue
        if c == '#' and (i == start or text[i - 1] in ' \t\n;&|()'):
            k = text.find('\n', i)
            i = end if k < 0 else k
            continue
        depth = len(stack)
        if c == '\n' or c == ';':
            width = 2 if text.startswith(';;', i) else 1
            out.append({'t': 'sep', 's': i, 'e': i + width, 'w': text[i:i + width], 'depth': depth})
            i += width
            at_cmd, prefix_mode = True, False
            if c == '\n' and heredocs:
                for delimiter, strip_tabs, at in heredocs:
                    first, last, i = heredoc_body(text, i, end, delimiter, strip_tabs)
                    consumer = heredoc_consumer(text, out, at) if bodies is not None else None
                    if consumer is not None:
                        bodies.append({'s': first, 'e': last, 'consumer': consumer})
                heredocs = []
            continue
        if text.startswith('&&', i) or text.startswith('||', i):
            out.append({'t': 'sep', 's': i, 'e': i + 2, 'w': text[i:i + 2], 'depth': depth})
            i += 2
            at_cmd, prefix_mode = True, False
            continue
        if c == '&' and not text.startswith('&>', i):
            out.append({'t': 'sep', 's': i, 'e': i + 1, 'w': '&', 'depth': depth})
            i += 1
            at_cmd, prefix_mode = True, False
            continue
        if c == '|':
            width = 2 if text.startswith('|&', i) else 1
            out.append({'t': 'pipe', 's': i, 'e': i + width, 'w': text[i:i + width], 'depth': depth})
            i += width
            at_cmd, prefix_mode = True, False
            continue
        if c == '(' and text.startswith('((', i):
            j = skip_parens(text, i)
            out.append({'t': 'word', 's': i, 'e': j, 'w': text[i:j], 'depth': depth})
            i, at_cmd = j, False
            continue
        if c == '(':
            if stack and stack[-1] == 'esac':
                i += 1
                continue
            out.append({'t': 'open', 's': i, 'e': i + 1, 'w': '(', 'depth': depth})
            stack.append(')')
            i, at_cmd = i + 1, True
            continue
        if c == ')':
            if stack and stack[-1] == ')':
                stack.pop()
                out.append({'t': 'close', 's': i, 'e': i + 1, 'w': ')', 'depth': len(stack)})
                at_cmd = False
            i += 1
            continue
        if c in '<>' and text.startswith('(', i + 1):
            j = skip_parens(text, i + 1)          # a process substitution is one word
            out.append({'t': 'word', 's': i, 'e': j, 'w': text[i:j], 'depth': depth})
            i, at_cmd = j, False
            continue
        if c in '<>' or text.startswith('&>', i):
            m = REDIRECTION.match(text, i)
            j = m.end()
            out.append({'t': 'redir', 's': i, 'e': j, 'w': text[i:j], 'depth': depth})
            expect, expect_at = (text[i:j] if text[i:j] in ('<<', '<<-') else None), len(out) - 1
            i = j
            continue
        j = max(read_word(text, i), i + 1)
        word = text[i:j]
        kind = 'word'
        if expect is not None:
            # the delimiter of a here-document: a plain word; its body, from the next line on, is data
            heredocs.append((unquote_delimiter(word), expect == '<<-', expect_at))
            expect = None
            out.append({'t': 'word', 's': i, 'e': j, 'w': word, 'depth': depth})
            i = j
            continue
        if at_cmd and word in OPENERS:
            kind = 'kw'
            stack.append(OPENERS[word])
            at_cmd = word in CONTINUE
        elif at_cmd and word == '{':
            kind = 'kw'
            stack.append('}')
            at_cmd = True
        elif at_cmd and stack and word == stack[-1] and word in CLOSERS:
            kind = 'kw'
            stack.pop()
            depth = len(stack)
            at_cmd = False
        elif at_cmd and word in CONTINUE + ('in',):
            kind = 'kw'
            at_cmd = word in CONTINUE
        elif at_cmd and (command_name(word) in PREFIXES or ASSIGNMENT.match(word)):
            prefix_mode = prefix_mode or command_name(word) in PREFIXES
        elif at_cmd and prefix_mode and re.match(r'-|\d', word):
            pass                        # an option or a duration of a wrapper: the command comes after it
        else:
            at_cmd = prefix_mode = False
        if kind == 'kw':
            prefix_mode = False
        out.append({'t': kind, 's': i, 'e': j, 'w': word, 'depth': depth})
        i = j
    return out


@functools.lru_cache(maxsize=32)
def shell_bodies(text):
    """The here-document bodies of `text` that a shell reads as its program, as ({s, e, consumer}, …): `bash <<EOF`,
    `sh -s -- a <<EOF`, `cat <<EOF | bash`. A body inside another such body is found too. Any other here-document (to a
    file, `tee`, `python3 -`, `git commit -F-`) is plain data and is not listed."""
    found, todo = [], [(0, len(text))]
    while todo:
        start, end = todo.pop()
        new = []
        tokens(text, start, end, new)
        found.extend(new)
        todo.extend((b['s'], b['e']) for b in new)
    return tuple(found)


# ---------------------------------------------------------------- structure

def split(text, start=0, end=None):
    """The segments of `text[start:end]`: [{s, e, sep, stages: [(s, e)]}], `sep` being the separator after it ('' at
    the end). Spans are offsets in `text`, trimmed of blanks."""
    toks = tokens(text, start, end)
    segments, stages, first, last = [], [], None, None

    def close_stage():
        nonlocal first, last
        if first is not None:
            stages.append((first, last))
        first = last = None

    def close_segment(sep):
        nonlocal stages
        close_stage()
        if stages:
            segments.append({'s': stages[0][0], 'e': stages[-1][1], 'sep': sep, 'stages': stages})
        stages = []

    for tok in toks:
        if tok['depth'] == 0 and tok['t'] == 'sep':
            close_segment(tok['w'])
            continue
        if tok['depth'] == 0 and tok['t'] == 'pipe':
            close_stage()
            continue
        if first is None:
            first = tok['s']
        last = tok['e']
    close_segment('')
    return segments


def stage_tokens(text, s, e):
    return tokens(text, s, e)


def block(text, s, e):
    """The parts of the compound command that starts at `text[s]`: {kind, head: (s, e), body: (s, e), after: (s, e)}
    for a loop (`head` is the condition or the `for` header), {kind: 'if'|'group'|'subshell'|'case', inner: (s, e),
    after} for the others, or None when `text[s:e]` is not one."""
    toks = tokens(text, s, e)
    if not toks:
        return None
    first = toks[0]
    if first['t'] == 'open':
        close = next((t for t in toks[1:] if t['t'] == 'close' and t['depth'] == first['depth']), None)
        if close is None:
            return None
        return {'kind': 'subshell', 'inner': (first['e'], close['s']), 'after': (close['e'], e)}
    if first['t'] != 'kw':
        return None
    word = first['w']
    if word == '{':
        close = next((t for t in toks[1:] if t['t'] == 'kw' and t['w'] == '}' and t['depth'] == first['depth']), None)
        return None if close is None else {'kind': 'group', 'inner': (first['e'], close['s']), 'after': (close['e'], e)}
    if word not in OPENERS:
        return None
    closer = OPENERS[word]
    close = next((t for t in toks[1:] if t['t'] == 'kw' and t['w'] == closer and t['depth'] == first['depth']), None)
    if close is None:
        return None
    if closer == 'done':
        do = next((t for t in toks[1:] if t['t'] == 'kw' and t['w'] == 'do' and t['depth'] == first['depth'] + 1), None)
        if do is None:
            return None
        return {'kind': word, 'head': (first['e'], do['s']), 'body': (do['e'], close['s']), 'after': (close['e'], e)}
    return {'kind': word, 'inner': (first['e'], close['s']), 'after': (close['e'], e)}


def words(text, s, e):
    """The plain words of a simple command in `text[s:e]`, as [{s, e, w (as written), v (unquoted)}], with the
    redirections (and their targets) apart: (words, redirections)."""
    out, redirs, pending = [], [], False
    for tok in tokens(text, s, e):
        if tok['t'] == 'redir':
            redirs.append(tok)
            pending = True              # every operator takes the next word: `>&` its `1`, `>` its file
            continue
        if tok['t'] not in ('word', 'kw'):
            continue
        if pending:
            redirs.append(tok)
            pending = False
            continue
        out.append(dict(tok, v=unquote(tok['w'])))
    # `2>&1`: the `2` before the operator is part of the redirection, not a word of the command
    cleaned = []
    for w in out:
        if re.fullmatch(r'\d+', w['w']) and any(r['s'] == w['e'] for r in redirs):
            redirs.append(w)
            continue
        cleaned.append(w)
    return cleaned, redirs


def unquote(word):
    try:
        parts = shlex.split(word)
    except ValueError:
        return word
    return parts[0] if len(parts) == 1 else word


def command_name(word):
    """`heavy-job` for `~/.claude/scripts/heavy-job`, `/usr/bin/heavy-job` or `"heavy-job"`."""
    return os.path.basename(os.path.expanduser(word or '').rstrip('/'))


# ---------------------------------------------------------------- prefixes

def duration_seconds(value):
    m = re.fullmatch(r'(\d+(?:\.\d+)?)([smhd]?)', value or '')
    if not m:
        return None
    return float(m.group(1)) * {'': 1, 's': 1, 'm': 60, 'h': 3600, 'd': 86400}[m.group(2)]


def strip_prefixes(ws):
    """(index of the command word in `ws`, bounds [(seconds, word dict of the duration)], assignments) after the
    assignments and the wrappers that run the rest of the words: `env`, `nice`, `ionice`, `nohup`, `setsid`, `exec`,
    `command`, `builtin`, `time`, `stdbuf` and `timeout` (whose duration is a bound)."""
    i, bounds, assigns = 0, [], {}
    while i < len(ws):
        v = ws[i]['v']
        if ASSIGNMENT.match(v):
            name, _, value = v.partition('=')
            assigns[name.rstrip('+')] = value
            i += 1
            continue
        name = command_name(v)
        if name not in PREFIXES:
            break
        i += 1
        if name == 'timeout':
            while i < len(ws) and ws[i]['v'].startswith('-'):
                opt = ws[i]['v']
                i += 1
                if opt in ('-s', '-k', '--signal', '--kill-after'):
                    i += 1
            if i < len(ws):
                seconds = duration_seconds(ws[i]['v'])
                if seconds is None:
                    return i, bounds, assigns
                if seconds > 0:
                    bounds.append((seconds, ws[i]))
                i += 1
            continue
        takes = {'env': ('-u', '--unset', '-C', '--chdir', '-S'), 'nice': ('-n', '--adjustment'),
                 'ionice': ('-c', '-n', '-p', '-P', '-u', '--class', '--classdata'), 'exec': ('-a',),
                 'stdbuf': ('-i', '-o', '-e')}.get(name, ())
        while i < len(ws) and ws[i]['v'].startswith('-') and ws[i]['v'] != '-':
            opt = ws[i]['v']
            i += 1
            if opt in takes:
                i += 1
        while name == 'env' and i < len(ws) and ASSIGNMENT.match(ws[i]['v']):
            i += 1
    return i, bounds, assigns
