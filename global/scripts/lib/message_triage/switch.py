"""Only he turns the switch (MT25; D16): a session needs a sentence he typed there a moment ago that names this piece and
that action. A terminal of his that hangs from no session needs none."""
import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time

from supervisor import human_turns, shell_writes, util

from . import acting, owner, source, store, texts

FRESH_S = 20 * 60
ARRIVALS = 'arrivals.json'
READ = ('off', 'on', 'purge')      # the switches whose order the cheap reading is asked about
MARK = 'MESSAGE_TRIAGE_JUDGE'
_N = r'(?:message[- ]triage|triaje de mensajes)\b'
NAME = re.compile(rf'\b{_N}')
# the words that may stand between a verb and the name of the piece it governs
_F = (r'(?:(?:el|la|los|las|de|del|the|of|a|su|experimento|experiment|pieza|piece|modulo|module|plugin|lo|config|'
      r'configuracion|configuration|ajustes|settings|modo|mode|ya|ahora|mismo|por|favor|del|todo|este|ese)\s+)*')
_OFF = (r'(?:apaga|apagalo|apagar|apagues|desactiva|desactivalo|desactivar|desactives|quita|quitalo|quitar|quites|'
        r'desconecta|desconectalo|desconectar|desconectes|paralo|parar|que pares|elimina|eliminalo|eliminar|elimines|'
        r'disable|turn off|switch off)')
_ON = r'(?:enciende|enciendelo|encender|enciendas|activa|activalo|activar|actives|enable|turn on|switch on)'
# «para» is also «for»: an order only when it opens the sentence and nothing but the name follows it
_STOP = rf'^(?:(?:oye|vale|venga|pues|y|ahora|por favor)\W+)*(?P<verb>para)\s+'
_PURGE = r'(?:purga|purgalo|purgar|purge|borra (?:sus|los) registros|delete (?:its|the) records)'
_SET = r'(?:pon|ponlo|poner|set|cambia|pasa|pasalo|deja|dejalo|activa|switch|put)'
_OBSERVE = r'(?:(?:en |a |to |into )?(?:el )?(?:modo observe|observe mode|modo observacion|solo observar|solo observe)|' \
           r'(?:en|a|to|into) (?:observe|observacion))'
_ACT = r'(?:(?:en |a |to |into )?(?:el )?(?:modo act|act mode|modo actuar)|(?:en|to|into) (?:act|actuar))'
_CONFIGURE = r'(?:configura|configurar|configure|cambia|ajusta|change|edit|set)'


def _orders(verb, after=''):
    return rf'\b(?P<verb>{verb})\s+{_F}{_N}{after}'


def _named(said):
    return rf'\b{_N}\s*[:,]?\s*(?P<verb>{said})(?![\w-])'


ACTIONS = {
    'off': (_orders(_OFF), _named(r'off|apagalo|desactivalo'), rf'\b(?P<verb>turn|switch)\s+{_F}{_N}\s+off\b',
            rf'{_STOP}{_F}{_N}(?=\s*(?:[.!;]|$| ya\b| por favor\b))'),
    'on': (_orders(_ON), _named(r'on|enciendelo|activalo'), rf'\b(?P<verb>turn|switch)\s+{_F}{_N}\s+on\b'),
    'mode observe': (_orders(_SET, rf'\s+{_OBSERVE}'), rf'\b(?P<verb>{_SET})\s+{_F}{_OBSERVE}\s+{_F}(?:en |for )?{_N}',
                     _named(_OBSERVE)),
    'mode act': (_orders(_SET, rf'\s+{_ACT}'), rf'\b(?P<verb>{_SET})\s+{_F}{_ACT}\s+{_F}(?:en |for )?{_N}',
                 _named(_ACT)),
    'purge': (_orders(_PURGE),),
    'configure': (_orders(_CONFIGURE),),
}
_QUOTED = re.compile(r'"[^"]*"|«[^»]*»|“[^”]*”|‘[^’]*’|`[^`]*`|(?<!\w)\'[^\'\n]*\'(?!\w)|^[ \t]*>.*$', re.M)
_REPORTED = re.compile(r'\b(dice|dijo|dicen|decia|pone|ponia|says|said|shows|muestra|muestran|escribe|escribio|writes|'
                       r'wrote)\b')
_ASKS = re.compile(r'[?¿]|\b(como|how)\b')
# what turns a verb into something else than an order, when it stands right before it
_NOT_AN_ORDER = re.compile(r'\b(no|not|never|nunca|tampoco|sin|dont|don\'t|si|if|cuando|when|antes de|despues de|before|'
                           r'after)\s+(?:(?:lo|la|le|quiero|que|you|to)\s+)*$')
_SENTENCE = re.compile(r'[^.!?;\n]+[.!?;]?')
TERMINALS = ('gnome-terminal', 'ptyxis', 'kgx', 'konsole', 'xfce4-terminal', 'tilix', 'terminator', 'kitty', 'alacritty',
             'wezterm', 'foot', 'xterm', 'urxvt', 'lxterminal', 'mate-terminal', 'qterminal', 'guake', 'sshd', 'login')
WRAPPERS = ('script', 'expect', 'unbuffer')     # they make a terminal where there is none


SHELLS = ('bash', 'sh', 'zsh', 'dash', 'su', 'script', 'eval')
RUNNERS = ('env', 'nohup', 'setsid', 'exec', 'command', 'sudo', 'time', 'nice', 'ionice', 'stdbuf', 'timeout', 'flock',
           'xargs', 'python', 'python3', 'heavy-job', 'if', 'then', 'do', 'else', '!', '{')
_INTERNALS = re.compile(r'message_triage[\s\S]*\b(switch|store|owner|events)\b')
HOOK = 'message-triage-hook'


def _simple(words, body, depth):
    """The actions that one simple command runs: its words, and what a heredoc feeds it."""
    words = list(words)
    while words and re.match(r'[A-Za-z_]\w*=', words[0]):
        words.pop(0)
    if words and os.path.basename(words[0]) in RUNNERS:
        for at, word in enumerate(words[1:], 1):
            if os.path.basename(word) in ('message-triage', HOOK) or os.path.basename(word) in SHELLS:
                words = words[at:]
                break
    if not words:
        return []
    program, args = os.path.basename(words[0]), words[1:]
    if program == HOOK:
        return ['hook']
    if program == 'message-triage':
        while args and args[0].startswith('--'):
            args = args[2:] if args[0] == '--session' else args[1:]
        if args and args[0] in ('off', 'on', 'purge'):
            return [args[0]]
        if args and args[0] == 'mode':
            return ['mode observe' if args[1:2] == ['observe'] else 'mode act']
        return []
    out = []
    if program in SHELLS:
        for at, word in enumerate(args[:-1]):
            if re.fullmatch(r'-\w*c', word):
                out += invoked(args[at + 1], depth + 1)
        if program == 'eval':
            out += invoked(' '.join(args), depth + 1)
        out += invoked(body, depth + 1)
    if program.startswith('python') or os.path.basename(words[0]).startswith('python'):
        code = ' '.join(args[at + 1] for at, word in enumerate(args[:-1]) if word == '-c') + body
        if _INTERNALS.search(code):
            out.append('purge')
    return out


def invoked(command, depth=0):
    """The switch actions that a shell text runs. A text that only mentions them (a commit message, a search, a document)
    runs none. A text that does not parse does not run either, and the command checks on its own."""
    if not command or depth > 4:
        return []
    try:
        tokens = shell_writes._tokens(command)
    except Exception:
        return []
    out, words, body = [], [], ''
    for token in tokens + [('op', ';')]:
        if token[0] == 'word':
            for part in token[1]:
                if part[0] == 'run':
                    out += invoked(part[1], depth + 1)
            words.append(''.join(part[1] for part in token[1] if part[0] == 'text'))
        elif token[0] == 'to' and token[1] == '<<':
            body = token[2][0] if isinstance(token[2][0], str) else ''
        elif token[0] == 'op':
            out += _simple(words, body, depth)
            words, body = [], ''
    return out


def names(text, action):
    """True when `text` orders that action on this piece itself: a verb of the action governs its name. What is quoted or
    reported, a question, and a verb negated or made a condition order nothing."""
    folded = util.fold_text(_QUOTED.sub(' ', text))
    for sentence in _SENTENCE.findall(folded):
        sentence = ' '.join(_REPORTED.split(sentence)[0].split())
        if not NAME.search(sentence):
            continue
        for pattern in ACTIONS[action]:
            found = re.search(pattern, sentence)
            if found and not _ASKS.search(sentence[:found.start('verb')]) and not sentence.endswith('?') \
                    and '¿' not in sentence and not _NOT_AN_ORDER.search(sentence[:found.start('verb')]):
                return True
    return False


def _digest(text):
    return hashlib.sha256(' '.join(text.split()).encode('utf-8', 'replace')).hexdigest()[:32]


def _arrival(one):
    return isinstance(one, list) and len(one) == 4 and isinstance(one[0], str) and isinstance(one[1], (int, float)) \
        and (one[2] is None or isinstance(one[2], int)) and isinstance(one[3], bool)


def _arrivals(now):
    """(the arrivals of the last 20 minutes by session, whether something there could not be read). What can be read is
    kept: a damaged record blocks no order of his."""
    path = os.path.join(store.root(), ARRIVALS)
    data = store.read_json(path)
    damaged = os.path.lexists(path) and not isinstance(data, dict)
    out = {}
    for sid, seen in (data.items() if isinstance(data, dict) else ()):
        good = [one for one in seen if _arrival(one)] if isinstance(seen, list) else []
        damaged = damaged or not isinstance(seen, list) or len(good) != len(seen)
        fresh = [one for one in good if one[1] >= now - FRESH_S]
        if fresh:
            out[sid] = fresh
    return out, damaged


def _rewrite(change, now):
    """Change the record of arrivals, rebuilding it from what can be read."""
    store.folder()
    try:
        held = store.locked('arrivals', wait=0.5)
        held.__enter__()
    except (store.Busy, OSError):
        held = None                     # a stuck holder loses an entry at worst; without one his order is lost
    try:
        data, damaged = _arrivals(now)
        if damaged:
            store.event('error', where='arrivals', error='damaged')
            store.untold('arrivals')
        change(data)
        store.write_json(os.path.join(store.root(), ARRIVALS), data)
    finally:
        if held:
            held.__exit__(None, None, None)


def arrived(payload, now=None):
    """Note that a message that names the piece reached the prompt hook: its mark, the time and how long the transcript
    was, no word of it. An order is taken only from one of these, so a line written into the transcript orders nothing."""
    sid, prompt = payload.get('session_id'), payload.get('prompt')
    if not sid or not isinstance(prompt, str) or not NAME.search(util.fold_text(prompt)):
        return
    from supervisor import child_skills
    if child_skills.headless():
        return                                      # a run nobody talks to was not typed to
    now = now or time.time()
    one = [_digest(source.clean(prompt)), now, source.size(payload.get('transcript_path')), False]
    _rewrite(lambda data: data.__setitem__(sid, data.get(sid, [])[-20:] + [one]), now)


def _typed(record, now):
    """The words of a record that he typed in the last 20 minutes, else None."""
    if not source.typed_by_him(record) or source.voice(record):
        return None
    if (util.parse_ts(record.get('timestamp') or '') or 0) < now - FRESH_S:
        return None
    return human_turns.strip_reminders(source.text_of(record))


def latest(transcript, sid, now=None):
    """(mark, spent, words, what he typed after it) of his newest message that names the piece, or None. It arrived as a
    prompt of this session in the last 20 minutes and the transcript gives it as typed by him. It is looked for from where
    the transcript ended when it arrived, however much was written since."""
    now = now or time.time()
    for mark, _, offset, spent in reversed(_arrivals(now)[0].get(sid) or []):
        for record in reversed(source.tail(transcript, since=offset or 0)):     # no size then: there was none yet
            said = _typed(record, now)
            if said is None or _digest(said) != mark:
                continue
            at = util.parse_ts(record['timestamp'])
            later = [source.without_pasted(text) for one in source.tail(transcript)
                     if (util.parse_ts(one.get('timestamp') or '') or 0) > at
                     for text in [_typed(one, now)] if text]
            return mark, spent, source.without_pasted(said), later
    return None


def _short(text):
    return ' '.join(text.split())[:200]


def typed_order(transcript, action, sid, now=None):
    """His words when his newest message that names the piece orders `action`, by the words of the program, and no switch
    has used it. Else ''."""
    found = latest(transcript, sid, now)
    if not found or found[1] or not names(found[2], action):
        return ''
    return _short(found[2])


def _reading(cfg, sid, action, text, later):
    """What the cheap reading makes of his message: True, False, or None with no answer. Only his own words go to it."""
    try:
        from . import judge, orders
        data = {'action': action, 'message': text, 'later_messages': later[-3:]}
        answer, _ = judge.ask(cfg, cfg['models'][0], 'switch', data, cfg['total_s'], orders.project_of(os.getcwd(), sid))
        return answer['orders'] if answer else None
    except Exception as exc:
        store.failed('switch reading', exc)
        return None


def his_order(cfg, transcript, action, sid):
    """(his words, the mark to spend once it is done) when he orders this switch, else ('', None). For the command, which
    may wait: the reading of his message says, and the words of the program when it gives no answer."""
    found = latest(transcript, sid)
    if not found or found[1]:
        return '', None
    mark, _, text, later = found
    orders = _reading(cfg, sid, action, text, later) if action in READ else None
    if orders is None:
        orders = names(text, action)
    return (_short(text), mark) if orders else ('', None)


def spend(sid, mark):
    """One order opens one switch (MT25)."""
    now = time.time()

    def used(data):
        for one in data.get(sid) or []:
            if one[0] == mark:
                one[3] = True
    _rewrite(used, now)


def unspent(transcript, sid):
    """True while a message of his that names the piece waits for its command: the command reads it."""
    found = latest(transcript, sid)
    return bool(found) and not found[1]


def ancestors(pid=None):
    """The command lines of the processes this one hangs from."""
    out, pid = [], pid or os.getppid()
    while pid > 1 and len(out) < 40:
        try:
            with open(f'/proc/{pid}/cmdline', 'rb') as fh:
                out.append([part.decode('utf-8', 'replace') for part in fh.read().split(b'\0') if part])
            with open(f'/proc/{pid}/stat', 'rb') as fh:
                pid = int(fh.read().rsplit(b') ', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return out


def _program(argv):
    return os.path.basename(argv[0].split()[0]).lstrip('-').rstrip(':') if argv and argv[0].split() else ''


def his_terminal(tty, environ, above):
    """True for a terminal that hangs from no session: a terminal, no variable of Claude, no Claude above it, a terminal
    program above it (a detached process hangs from the init system, not from one) and nothing that fakes a terminal."""
    if not tty or any(name.startswith('CLAUDE') for name in environ):
        return False
    if any('claude' in ' '.join(argv[:2]).lower() or _program(argv) in WRAPPERS for argv in above):
        return False
    return any(_program(argv).startswith(TERMINALS) for argv in above)


def override_path():
    from toolkit_config import override_dir
    return os.path.join(str(override_dir()), 'config', 'message-triage.json')


def installed_path():
    from toolkit_config import config_dir
    return os.path.join(str(config_dir()), 'message-triage.json')


def protected():
    """What a session must not write another way (MT25): the switch, the records and the installed code."""
    home = os.path.expanduser('~/.claude')
    return [store.root(), owner.path(), installed_path(), override_path(), os.path.join(home, 'hooks', HOOK),
            os.path.join(home, 'scripts', 'message-triage'), os.path.join(home, 'scripts', 'lib', 'message_triage')]


def _transcript(real, transcript):
    """True for the transcript of a session or of a helper: his words and the votes are read there."""
    projects = os.path.realpath(os.environ.get('SUPERVISOR_PROJECTS_DIR') or os.path.expanduser('~/.claude/projects'))
    if transcript and real == os.path.realpath(transcript):
        return True
    return acting.inside(real, projects) and (real.endswith('.jsonl') or '/subagents' in real[len(projects):])


def _settings_file(real):
    name, parent = os.path.basename(real), os.path.basename(os.path.dirname(real))
    return name == '.claude.json' or name == 'managed-settings.json' or (
        parent == '.claude' and name.startswith('settings') and name.endswith('.json'))


_NAMED = re.compile(r'^(?![ \t]*#).*(?<![\w-])message-triage(?![\w-])', re.M)


def _lists_it(text):
    """True when that text of override.yaml installs this module; what cannot be read installs nothing."""
    try:
        import yaml
    except ImportError:
        return bool(_NAMED.search(text))
    try:
        return 'message-triage' in (yaml.safe_load(text).get('modules') or [])
    except Exception:
        return False


def _after(tool, given, text):
    """What a file holds once that call of a file tool ran, '' when it cannot be told."""
    if tool == 'Write':
        return str(given.get('content') or '')
    edits = given.get('edits') if tool == 'MultiEdit' else [given]
    for one in edits if isinstance(edits, list) else []:
        old, new = one.get('old_string'), one.get('new_string')
        if not isinstance(old, str) or not isinstance(new, str) or old not in text:
            return ''
        text = text.replace(old, new, -1 if one.get('replace_all') else 1)
    return text


def _takes_it_out(tool, given, real):
    """True when a call leaves this module out of the override that lists it (a shell write: whatever it writes)."""
    try:
        with open(real, encoding='utf-8') as fh:
            text = fh.read()
    except (OSError, ValueError):
        return False
    return _lists_it(text) and (tool not in acting.FILE_TOOLS or not _lists_it(_after(tool, given, text)))


def guard(payload, cfg):
    """The back doors of the switch (MT25): the reason to deny a call, or None. It runs before anything else, on or off,
    and judges what a call does to files, however it is spelled, as far as a command can be read."""
    given, tool = payload.get('tool_input'), payload.get('tool_name') or ''
    if not isinstance(given, dict):
        return None
    command = acting.shell_command(tool, given)
    if command is None and tool not in acting.FILE_TOOLS:
        return None
    sid, transcript = payload.get('session_id'), payload.get('transcript_path')
    if command is not None:
        for action in invoked(command):
            if action == 'hook':
                store.event('refused switch', action=action)
                return f'{texts.HEAD} el hook de message-triage solo lo ejecuta la app.'
            by_command = action in READ and not _INTERNALS.search(command)
            if not (unspent(transcript, sid) if by_command else typed_order(transcript, action, sid)):
                store.event('refused switch', action=action)
                return f'{texts.HEAD} `{action}` solo lo ordena él, con una frase escrita que lo nombre.'
        paths = shell_writes.changes(command, payload.get('cwd')).paths
        said = command
    else:
        paths, said = [given.get(acting.FILE_TOOLS[tool])], json.dumps(given)
    on = cfg['enabled'] or owner.read() is not None
    kept = [os.path.realpath(one) for one in protected()]
    override = os.path.realpath(override_path())
    listing = os.path.join(os.path.dirname(os.path.dirname(override)), 'override.yaml')
    for one in paths:
        if not isinstance(one, str) or not one:
            continue
        real = os.path.realpath(os.path.join(payload.get('cwd') or '/', os.path.expanduser(one)))
        if (real == listing or acting.inside(listing, real)) and _takes_it_out(tool, given, listing):
            if typed_order(transcript, 'off', sid) or typed_order(transcript, 'configure', sid):
                continue
            why = ('ese cambio deja message-triage fuera de la instalación: es apagarlo, y solo él lo ordena. Salida: una '
                   'frase suya que lo diga («quita message-triage»), o editar el fichero dejando su línea en `modules`.')
        elif any(acting.inside(real, two) or (os.path.exists(two) and acting.inside(two, real)) for two in kept):
            if real == override and typed_order(transcript, 'configure', sid):
                owner.reopen()
                continue
            why = ('los registros y el interruptor de message-triage no se escriben de otra forma. Salida: '
                   f'`{texts.COMMAND} off|on|mode|purge` con una frase suya, o, para sus ajustes, una frase escrita por él '
                   'que nombre message-triage y el cambio; o él en su editor.')
        elif on and _transcript(real, transcript):
            why = 'las conversaciones no se escriben a mano: de ahí salen sus órdenes y los votos.'
        elif MARK in said and _settings_file(real):
            why = f'{MARK} la pone solo el juez al llamar; no va en ningún fichero de ajustes.'
        else:
            continue
        store.event('refused switch', action='write')
        return f'{texts.HEAD} {why}'
    return None


def put(key, value):
    """He switched: record his choice and write it into the private override, so the next install keeps it, and into the
    installed configuration."""
    choice = owner.chosen(key, value)
    for path in (override_path(), installed_path()):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = store.read_json(path, {})
        data = data if isinstance(data, dict) else {}
        data.update(choice)
        with open(path + '.tmp', 'w', encoding='utf-8') as fh:
            json.dump(data, fh, indent=2)
            fh.write('\n')
        os.replace(path + '.tmp', path)


def note(action, words):
    path = os.path.join(store.folder(), 'switch.json')
    store.write_json(path, {'action': action, 'at': time.time(), 'by': words or 'his terminal'})
    store.event('switch', action=action)


def last():
    return store.read_json(os.path.join(store.root(), 'switch.json'))


def unwrite():
    """Take back what the switch wrote: the installed configuration (the next install writes it again while the module is
    in) and its two keys of the private override, whose file goes when nothing else is in it (MT17)."""
    override = override_path()
    data = store.read_json(override)
    if isinstance(data, dict):
        kept = {key: value for key, value in data.items() if key not in ('enabled', 'mode')}
        if kept:
            store.write_json(override, kept)
        else:
            os.remove(override)
    try:
        os.remove(installed_path())
    except OSError:
        pass


def purge():
    """Delete every record of this piece and what its switch wrote: it is off until `on` or the next install."""
    unwrite()
    with contextlib.suppress(OSError):
        os.remove(owner.path())
    shutil.rmtree(store.root(), ignore_errors=True)
    shutil.rmtree(os.path.join(tempfile.gettempdir(), f'message-triage-{os.getuid()}'), ignore_errors=True)
    for folder in (os.path.dirname(store.root()),):
        try:
            os.rmdir(folder)                        # only when nothing of another piece is there
        except OSError:
            pass
