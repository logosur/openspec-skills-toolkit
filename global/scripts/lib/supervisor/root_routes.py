"""Ways of publishing or of launching somebody that are not a command of git or of gh (supervision-hierarchy, H2).

What each one answers is (action, class, sign) or None, and `root_gate` turns it into its Verdict. This is no list of every
route: one that is not here is found afterwards by what it did (`root_effects`).

  api(how, path, text)       a request to the API of a repository, whoever sends it
  request(name, args, text)  the same one, sent by curl, wget or httpie
  launches(name, args, text, folder, key)   another agent started from the shell, without the line that names its mission
  starts(tool, given, key)   the same with a tool: Workflow and a scheduled task; and the automatic merge of the app
  recipe(folder, args)       what a target of a Makefile runs, as shell text, or None
"""
import os
import re

from . import carriers

COUNT, DENY = 'count', 'deny'
AUTO_MERGE, NEW_TASK, WORKFLOW = '__set_auto_merge', '__create_scheduled_task', 'Workflow'
STARTS = ('__move_to_cloud', '__run_scheduled_task')            # they start somebody and carry no brief
SENDERS = ('curl', 'wget', 'http', 'https', 'xh', 'xhs', 'curlie')
# the class of a path that is not only read
API = (('pr-merge', r'pulls/[^/]+/merge|merge_requests/[^/]+/merge'), ('merge', r'merges|merge-upstream'), ('release', r'releases(?:/.*)?'),
       ('workflow', r'actions/workflows/[^/]+/dispatches|actions/(?:runs|jobs)/[^/]+/rerun.*|dispatches'),
       ('push', r'git/refs(?:/(?:heads/(?:main|master)|tags/.*))?|contents/.*'))
MERGES = re.compile(r'mergePullRequest|enablePullRequestAutoMerge|mergeBranch')
MAX_TEXT = 1 << 18


def api(how, path, text=''):
    """The class of a request. `how`: its method."""
    path = path.split('?')[0].strip('/')
    if re.search(r'(?:^|/)graphql$', path):
        return (DENY, 'pr-merge', 'graphql') if MERGES.search(text) else None
    if how.upper() in ('GET', 'HEAD', 'OPTIONS'):
        return None
    return next(((DENY, cls, 'api') for cls, rx in API if re.search(rf'(?:^|/)(?:{rx})$', path)), None)


def request(name, args, text=''):
    """A request that a client of HTTP sends to a repository. Only a URL with the shape of its API is looked at."""
    words = [one or '' for one in args]
    url = next((one for one in words if re.search(r'/repos/[^/]+/[^/]+/|/merge_requests/|/graphql\b', one)
                and re.match(r'(?:https?://)?[\w.-]+(?::\d+)?/', one)), None)
    if url is None:
        return None
    how, sends = None, False
    for i, one in enumerate(words):
        given = re.fullmatch(r'-[a-zA-Z]*X=?(.*)|--(?:request|method)(?:=(.*))?', one)
        if given:
            how = given.group(1) or given.group(2) or (words[i + 1] if i + 1 < len(words) else '')
        elif re.fullmatch(r'-[a-zA-Z]*T|--upload-file.*', one):
            how = how or 'PUT'
        elif name.startswith(('http', 'xh')) and re.fullmatch(r'[A-Z]{3,7}', one):
            how = how or one
        sends = sends or bool(re.match(r'-[a-zA-Z]*[dF]$|-d.|--(?:data|json|form|post-|body-)', one)
                              or name.startswith(('http', 'xh')) and re.match(r'[\w-]+:?=', one))
    return api(how or ('POST' if sends else 'GET'), re.sub(r'^(?:https?://)?[^/]+', '', url), ' '.join([*words, text]))


# --------------------------------------------------------------------------------------------------------- another agent

def _read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read(MAX_TEXT)
    except (OSError, ValueError):
        return None


def unnamed(text, key):
    """True when a brief does not say which open mission it is for, nor that it is for none."""
    from . import missions
    ids = carriers.named(text)
    if len(ids) != 1:
        return True
    if ids[0] == carriers.NO_MISSION:
        return False
    try:
        mission = missions.get(key, ids[0])
    except missions.MissionError:
        missions.damaged(key)               # raises when it is the whole store: that denies nothing (H24)
        return True
    return mission is None or mission.get('state') != missions.OPEN


def fed(command, folder):
    """[the text of each file a command takes with `<`], None for one that cannot be read."""
    return [_read(os.path.join(folder or '/', os.path.expanduser(one.strip('\'"'))))
            for one in re.findall(r'(?<![<\d])<\s*([^\s<>()&|;]+)', command or '')[:5]]


def launches(name, args, text, folder, key, command=''):
    """A program that starts an agent, whose brief is in its words, in what it is given to read or in a file it names."""
    words = [one for one in args if one]
    first, second = ([one for one in words if not one.startswith('-')] + ['', ''])[:2]
    if {'--help', '-h', '--version'} & set(words) or not (
            name == 'claude' and {'-p', '--print', '--bg', '--background'} & set(words) or name == 'claude-fallback'
            or name == 'codex' and first in ('exec', 'e') or name == 'fallback-mode' and (first, second) == ('run', 'add')):
        return None
    given = fed(command, folder)
    texts, hidden = [*words, text or '', *filter(None, given)], None in args or None in given
    for i, one in enumerate(words):
        if one.startswith('--brief-file'):
            path = one.partition('=')[2] or ''.join(words[i + 1:i + 2])
            brief = _read(os.path.join(folder or '/', os.path.expanduser(path)))
            hidden = hidden or brief is None
            texts.append(brief or '')
    if not unnamed('\n'.join(texts), key):
        return None
    return (COUNT, 'launch', 'unread') if hidden else (DENY, 'launch', name)


def _strings(value):
    if isinstance(value, str):
        yield value
    for one in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from _strings(one)


def starts(tool, given, key):
    """A tool of the app that merges by itself later, or that starts somebody."""
    if tool.endswith(AUTO_MERGE):
        return None if given.get('enabled') is False else (DENY, 'pr-merge', 'auto-merge')
    if tool.endswith(STARTS):
        return COUNT, 'launch', tool.rsplit('__', 1)[-1]
    if tool != WORKFLOW and not tool.endswith(NEW_TASK):
        return None
    texts = list(_strings(given))
    if isinstance(given.get('scriptPath'), str):
        texts.append(_read(os.path.expanduser(given['scriptPath'])) or '')
    text = re.sub(r'^[ \t]*(?://|#|/?\*)+', '', '\n'.join(texts), flags=re.M)         # in a script it is a comment
    return (DENY, 'launch', 'workflow' if tool == WORKFLOW else 'task') if unnamed(text, key) else None


# --------------------------------------------------------------------------------------------------------- a Makefile

_RULE = re.compile(r'([^\s:#=][^:#=]*):(?![:=])([^=]*)$')
_VALUE = re.compile(r'([\w.-]+)[ \t]*[:?]?=[ \t]*(.*)')


def recipe(folder, args):
    """(file, folder, text) of what the targets of a `make` line run, with what they need first."""
    args = [one or '' for one in args]
    for i, one in enumerate(args[:-1]):
        if one in ('-C', '--directory'):
            folder = os.path.join(folder or '/', os.path.expanduser(args[i + 1]))
    names = [args[i + 1] for i, one in enumerate(args[:-1]) if one in ('-f', '--file', '--makefile')] or ['GNUmakefile', 'makefile', 'Makefile']
    path = next((one for one in (os.path.join(folder or '/', name) for name in names) if os.path.isfile(one)), None)
    text = _read(path) if path else None
    if not text:
        return None
    rules, values, now, first = {}, {}, [], None
    for line in text.replace('\\\n', ' ').splitlines():
        if line.startswith('\t'):
            for name in now:
                rules[name][1].append(re.sub(r'^[@+-]+', '', line.strip()))
            continue
        rule, value = _RULE.match(line), _VALUE.match(line)
        if rule:
            now = rule.group(1).split()
            needs, _, inline = rule.group(2).partition(';')
            for name in now:
                found = rules.setdefault(name, ([], []))
                found[0].extend(needs.split())
                found[1].extend([inline.strip()] if inline.strip() else [])
            first = first or next((name for name in now if not name.startswith('.')), None)
        elif value:
            values.setdefault(*value.groups())
    values.update(one.split('=', 1) for one in args if re.match(r'[\w.-]+=', one))
    takes = {'-C', '-f', '-j', '-o', '-W', '-I', '--directory', '--file', '--makefile'}
    todo = [one for i, one in enumerate(args) if one and not one.startswith('-') and '=' not in one and (not i or args[i - 1] not in takes)] \
        or [first]
    out, seen = [], set()
    while todo and len(seen) < 60:
        name = todo.pop(0)
        if name in rules and name not in seen:
            seen.add(name)
            todo = rules[name][0] + todo
            out += rules[name][1]

    def put(found):
        name = found.group(1) or found.group(2)
        return values.get(name, '"$MAKE_UNKNOWN"') if name != 'MAKE' else 'make'
    shell = '\n'.join(out)
    for _ in range(3):
        shell = re.sub(r'(?<!\$)\$(?:\(([\w.-]+)\)|\{([\w.-]+)\})', put, shell)
    return path, folder, shell.replace('$$', '$')
