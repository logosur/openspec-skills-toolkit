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
MARK = 'MESSAGE_TRIAGE_JUDGE'
_N = r'(?:message[- ]triage|triaje de mensajes)\b'
NAME = re.compile(rf'\b{_N}')
# the words that may stand between a verb and the name of the piece it governs
_F = (r'(?:(?:el|la|los|las|de|del|the|of|a|su|experimento|experiment|pieza|piece|modulo|module|plugin|lo|config|'
      r'configuracion|configuration|ajustes|settings|modo|mode|ya|ahora|mismo|por|favor|del|todo|este|ese)\s+)*')
_CLITIC = r'(?:me)?(?:lo|la)?'
_OFF = (rf'(?:(?:apaga|desactiva|quita|desconecta|elimina)r?{_CLITIC}|apagues|desactives|quites|desconectes|elimines|'
        r'paralo|parame(?:lo)?|parar|que pares|disable|turn off|switch off)')
_ON = (rf'(?:(?:activar?|encender){_CLITIC}|enciende(?:me)?(?:lo|la)?|enciendas|actives|enable|turn on|switch on)')
# «para» is also «for»: an order only when the whole message is that and the name
_STOP = r'^(?:(?:oye|vale|venga|pues|y|ahora|por favor)\W+)*(?P<verb>para)\s+'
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
    'off': (_orders(_OFF), _named(r'off|(?:apaga|desactiva)(?:lo|melo)'),
            rf'\b(?P<verb>turn|switch)\s+{_F}{_N}\s+off\b'),
    'on': (_orders(_ON), _named(r'on|(?:enciende|activa)(?:lo|melo)'), rf'\b(?P<verb>turn|switch)\s+{_F}{_N}\s+on\b'),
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
# what turns a verb into something else than an order, anywhere before it in its clause
_NEGATION = re.compile(r'\b(no|not|never|nunca|jamas|tampoco|ni|sin|dont|don\'t|evita|evitar|prohibido|deja de|si|if|'
                       r'cuando|when|antes de|despues de|before|after|unless)\b')
_PURPOSE = re.compile(r'\b(para|de|en vez de|en lugar de)\s+$')
_CONDITION = re.compile(r'\s*(si|cuando|if|when|unless|antes de|despues de|before|after)\b')
_CLAUSE = re.compile(r'[,:()—]|\s-\s')
# a clause that begins so leans on what was said before it: the whole sentence is its scope
_LEANS = re.compile(r'(que|a|de|to|apagar|desactivar|quitar|desconectar|parar|eliminar|encender|activar|apagues|'
                    r'desactives|quites|desconectes|pares|elimines|enciendas|actives)\b')
_INFINITIVE = re.compile(r'\w+(ar|er|ir)(me)?(lo|la)?$')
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


def _negated(sentence, found):
    """True when the verb that was found is negated, made a condition or only a purpose."""
    before = sentence[:found.start()]
    clause = _CLAUSE.split(before)[-1]
    scope = before if _LEANS.match((clause + sentence[found.start():]).strip()) else clause
    if _NEGATION.search(scope) or _PURPOSE.search(sentence[:found.start('verb')]):
        return True
    after = sentence[found.end():]
    return bool(_CONDITION.match(after) or (_INFINITIVE.match(found.group('verb').split()[-1])
                                            and _NEGATION.search(_CLAUSE.split(after)[0])))


def names(text, action):
    """True when `text` orders that action on this piece itself: a verb of the action governs its name. What is quoted or
    reported, a question, and a verb negated or made a condition order nothing."""
    folded = util.fold_text(_QUOTED.sub(' ', text))
    if action == 'off' and re.match(rf'{_STOP}{_F}{_N}(?:\s+(?:ya|por favor))*[\s.!]*$', ' '.join(folded.split())):
        return True
    for sentence in _SENTENCE.findall(folded):
        sentence = ' '.join(_REPORTED.split(sentence)[0].split())
        if not NAME.search(sentence):
            continue
        for pattern in ACTIONS[action]:
            found = re.search(pattern, sentence)
            if found and not _ASKS.search(sentence[:found.start('verb')]) and not sentence.endswith('?') \
                    and '¿' not in sentence and not _negated(sentence, found):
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


def _at(record):
    return util.parse_ts(record.get('timestamp') or '') or 0


def _named_after(records, at):
    """True when the transcript has a message of his after `at` that names the piece, whether its arrival was noted
    or not."""
    return any(_at(one) > at and source.typed_by_him(one) and NAME.search(util.fold_text(source.said(one) or ''))
               for one in records)


def latest(transcript, sid, now=None):
    """(mark, spent, words) of his newest message that names the piece, typed or spoken, when an order can be taken from
    it, else None: it arrived as a prompt of this session in the last 20 minutes and the transcript gives it as typed by
    him. A spoken one orders nothing and cancels what came before it, and so does one that cannot be read: an older one
    never decides for a newer one."""
    now = now or time.time()
    for mark, _, offset, spent in reversed(_arrivals(now)[0].get(sid) or []):
        # looked for from where the transcript ended when it arrived, however much was written since
        same = [one for one in reversed(source.tail(transcript, since=offset or 0))
                if source.said(one) is not None and _digest(source.said(one)) == mark]
        if not same:
            return None
        record = next((one for one in same if source.typed_by_him(one)), None)
        if record is None:
            continue                                    # a notice or a message of another session
        at = _at(record)
        if source.voice(record) or at < now - FRESH_S or _named_after(source.tail(transcript), at):
            return None
        return mark, spent, source.without_pasted(source.said(record))
    return None


def _short(text):
    return ' '.join(text.split())[:200]


def order(transcript, action, sid, now=None):
    """(his words, the mark to spend once it is done) when his newest message that names the piece orders `action` and no
    switch has used it, else ('', None). The program reads it alone, by fixed rules: no model is asked."""
    found = latest(transcript, sid, now)
    if not found or found[1] or not names(found[2], action):
        return '', None
    return _short(found[2]), found[0]


def typed_order(transcript, action, sid):
    """His words when he orders `action`, else ''."""
    return order(transcript, action, sid)[0]


# the sentence each action is sure to take, printed by every refusal
SAY = {'off': 'apaga message-triage', 'on': 'enciende message-triage',
       'mode observe': 'pon message-triage en modo observe', 'mode act': 'pon message-triage en modo act',
       'purge': 'borra los registros de message-triage', 'configure': 'cambia la configuración de message-triage'}


def way_out(action):
    """What a refusal says: the wording that works, and what always does."""
    own = 'él lo cambia en su editor' if action == 'configure' else \
        f'él, en una terminal suya (gnome-terminal, konsole, ssh…), puede siempre: `{texts.COMMAND} {action}`'
    return (f'Vale cuando su último mensaje que nombra message-triage, escrito en esta sesión en los últimos 20 minutos, '
            f'es «{SAY[action]}» (cada frase vale para un cambio); y {own}.')


def spend(sid, mark):
    """One order opens one switch (MT25)."""
    now = time.time()

    def used(data):
        for one in data.get(sid) or []:
            if one[0] == mark:
                one[3] = True
    _rewrite(used, now)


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
            if not typed_order(transcript, action, sid):
                store.event('refused switch', action=action)
                return f'{texts.HEAD} `{action}` solo lo ordena él. {way_out(action)}'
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
            why = ('ese cambio deja message-triage fuera de la instalación: es apagarlo, y solo él lo ordena. '
                   f'{way_out("off")} O se edita el fichero dejando su línea en `modules`.')
        elif any(acting.inside(real, two) or (os.path.exists(two) and acting.inside(two, real)) for two in kept):
            if real == override and typed_order(transcript, 'configure', sid):
                owner.reopen()
                continue
            why = ('los registros y el interruptor de message-triage no se escriben de otra forma. El interruptor, con '
                   f'`{texts.COMMAND} off|on|mode|purge`; {way_out("off")} Sus ajustes: {way_out("configure")}')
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
