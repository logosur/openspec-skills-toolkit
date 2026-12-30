"""Only he turns the switch (MT25; D16): a session needs a sentence he typed there a moment ago that names this piece and
that action. A terminal of his that hangs from no session needs none."""
import json
import os
import re
import shutil
import sys
import tempfile
import time

from supervisor import human_turns, shell_writes, util

from . import source, store

FRESH_S = 20 * 60
NAME = re.compile(r'\bmessage[- ]triage\b')
ACTIONS = {
    'off': r'\b(apaga|apagalo|apagar|desactiva|desactivalo|desactivar|turn off|switch off|disable|turn message[- ]triage '
           r'off)\b|\bturn\b.*\boff\b|\bswitch\b.*\boff\b',
    'on': r'\b(enciende|enciendelo|encender|activa|activalo|activar|enable)\b|\bturn\b.*\bon\b|\bswitch\b.*\bon\b',
    'mode observe': r'\b(modo observe|observe mode|solo observar|solo observe|en observe|to observe|en observacion)\b',
    'mode act': r'\b(modo act|act mode|en act|to act|modo actuar)\b',
    'purge': r'\b(purga|purgalo|purgar|purge|borra (sus|los) registros|delete (its|the) records)\b',
    'configure': r'\b(configura|configuracion|config|configure|configuration|cambia|ajusta|change|edit|set)\b',
}
_NO = re.compile(r"\b(no|not|nunca|never|tampoco|sin|dont|como|how)\b|n't\b|[?¿]")
_SENTENCE = re.compile(r'[^.!?;\n]+[.!?;]?')
TERMINALS = ('gnome-terminal', 'ptyxis', 'kgx', 'konsole', 'xfce4-terminal', 'tilix', 'terminator', 'kitty', 'alacritty',
             'wezterm', 'foot', 'xterm', 'urxvt', 'lxterminal', 'mate-terminal', 'qterminal', 'guake', 'sshd', 'login')
WRAPPERS = ('script', 'expect', 'unbuffer')     # they make a terminal where there is none


SHELLS = ('bash', 'sh', 'zsh', 'dash', 'su', 'script', 'eval')
RUNNERS = ('env', 'nohup', 'setsid', 'exec', 'command', 'sudo', 'time', 'nice', 'ionice', 'stdbuf', 'timeout', 'flock',
           'xargs', 'python', 'python3', 'heavy-job', 'if', 'then', 'do', 'else', '!', '{')
_INTERNALS = re.compile(r'message_triage[\s\S]*\b(switch|store)\b')


def _simple(words, body, depth):
    """The actions that one simple command runs: its words, and what a heredoc feeds it."""
    words = list(words)
    while words and re.match(r'[A-Za-z_]\w*=', words[0]):
        words.pop(0)
    if words and os.path.basename(words[0]) in RUNNERS:
        for at, word in enumerate(words[1:], 1):
            if os.path.basename(word) == 'message-triage' or os.path.basename(word) in SHELLS:
                words = words[at:]
                break
    if not words:
        return []
    program, args = os.path.basename(words[0]), words[1:]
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


def names(sentence, action):
    folded = ' '.join(util.fold_text(sentence).split())
    return bool(NAME.search(folded) and not _NO.search(folded) and re.search(ACTIONS[action], folded))


def typed_order(transcript, action, now=None):
    """His sentence that orders `action`, typed in this transcript in the last 20 minutes, else ''."""
    now = now or time.time()
    for record in reversed(source.tail(transcript)):
        if not source.typed_by_him(record) or source.voice(record):
            continue
        stamp = util.parse_ts(record.get('timestamp') or '') or 0
        if stamp < now - FRESH_S:
            break
        text = source.without_pasted(human_turns.strip_reminders(source.text_of(record)))
        for sentence in _SENTENCE.findall(text):
            if names(sentence, action):
                return sentence.strip()
    return ''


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
    """What a session must not write another way (MT25)."""
    return [store.root(), installed_path(), override_path()]


def put(key, value):
    """Write one key into the private override, so the next install keeps it, and into the installed configuration."""
    for path in (override_path(), installed_path()):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = store.read_json(path, {})
        data = data if isinstance(data, dict) else {}
        data[key] = value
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
    shutil.rmtree(store.root(), ignore_errors=True)
    shutil.rmtree(os.path.join(tempfile.gettempdir(), f'message-triage-{os.getuid()}'), ignore_errors=True)
    for folder in (os.path.dirname(store.root()),):
        try:
            os.rmdir(folder)                        # only when nothing of another piece is there
        except OSError:
            pass
